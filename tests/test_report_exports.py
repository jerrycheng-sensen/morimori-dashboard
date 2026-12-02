from datetime import date
from decimal import Decimal
from io import BytesIO
import csv,io,json
import pandas as pd
from openpyxl import load_workbook
from mori.report_exports import overview_bundle,csv_bytes,json_bytes,xlsx_bytes,budget_bundle
from mori.category_reports import collect_category,category_summary,category_bundle
from mori.interaction_metrics import META_INTERACTION_BASIS
from mori.core import AppError


def settings():
    return {'accounts':[{'key':'m','platform':'meta'},{'key':'g','platform':'google'}],
      'project_groups':[{'id':i,'name':i,'category':c,'start':'2026-06-01','end':'2026-06-10'} for i,c in [('f','檔期'),('f2','檔期'),('o','新店開幕'),('s','特殊專案')]],
      'projects':[{'id':i+p,'name':i+p,'group_id':i,'account_key':p,'start':'2026-06-01' if p=='m' else '2026-06-03','end':'2026-06-10','keyword':i+'廣告','match_field':'campaign_name','budget':1000} for i in ['f','f2','o','s'] for p in ['m','g']],
      'overview_economics':{'f':{'margin_source':'monthly','monthly_margins':{'2026-06':'.06','2026-07':'.10'}}},
      'META_ACCESS_TOKEN':'SECRET_META','GOOGLE_REFRESH_TOKEN':'SECRET_REFRESH','LINE_TOKEN':'SECRET_LINE'}


def fetch(account,start,end,gid):
    p=account['platform'];more=9 if gid=='o' else 1
    return {'rows':[{'account_key':account['key'],'platform':p,'date':str(start),'campaign_name':gid+'廣告','campaign_id':gid,'ad_id':gid+p,
        'currency':'TWD','spend':100.123456789*more,'spend_raw':'100.123456789123456789' if gid=='f' else '900',
        'conversions':2.3456789,'conversion_raw':'2.3456789123456789','clicks':100,'impressions':10000,
        'meta_interactions':20,'meta_interaction_basis':META_INTERACTION_BASIS,'campaign_objective':'OUTCOME_TRAFFIC',
        'landing_views':None,'api_token':'DO_NOT_EXPORT','refresh_token':'HIDDEN','customer_name':'王小明','booking_phone':'0912345678'}],
      'timezone':'Asia/Taipei','currency':'TWD'}


def snapshot():return collect_category(settings(),'檔期',['m','g'],date(2026,6,10),fetch)


def test_category_excludes_openings_and_specials_uses_actual_platform_dates():
    s=snapshot()
    assert not s['issues']
    assert set(r['project_id'] for r in s['rows'])=={'f','f2'}
    assert {w['query_start'] for w in s['windows']}=={'2026-06-01','2026-06-03'}
    both=category_summary(s)[0];meta=category_summary(s,'meta')[0]
    assert both['project_calendar_days']==20 and meta['project_calendar_days']==20
    assert both['engagement']==40 and both['cpe']==meta['cpe']
    assert both['cpa']==both['spend']/both['bookings']
    assert category_summary(s,'google')[0]['engagement'] is None
    o=collect_category(settings(),'新店開幕',['m','g'],date(2026,6,5),fetch)
    assert set(r['project_id'] for r in o['rows'])=={'o'}
    assert max(w['query_end'] for w in o['windows'])=='2026-06-05'


def test_failed_platform_is_not_counted_as_complete_average():
    def fail(a,start,end,gid):
        if gid=='f2':raise AppError('secret-sensitive failure')
        return fetch(a,start,end,gid)
    s=collect_category(settings(),'檔期',['m','g'],date(2026,6,10),fail)
    assert s['issues'] and not category_summary(s)[0]['complete']
    assert all(r['project_id']=='f' for r in s['rows'])
    assert 'secret-sensitive' not in json_bytes(category_bundle(s,settings())).decode()


def test_cross_category_overlap_is_blocked():
    cfg=settings();cfg['projects'][4]['keyword']='f廣告'
    s=collect_category(cfg,'檔期',['m','g'],date(2026,6,10),fetch)
    assert any(r['code']=='overlapping_project_attribution' for r in s['issues'])


def test_all_formats_preserve_exact_values_metadata_and_na_missing():
    s=snapshot();report=category_bundle(s,settings())
    js=json.loads(json_bytes(report));txt=json_bytes(report).decode()
    assert '100.123456789123456789' in txt and '2.3456789123456789' in txt
    assert not any(secret in txt for secret in ['SECRET_META','SECRET_REFRESH','SECRET_LINE','DO_NOT_EXPORT','HIDDEN','王小明','0912345678'])
    g=next(r for r in js['tables']['daily_ads'] if r['platform']=='google')
    m=next(r for r in js['tables']['daily_ads'] if r['platform']=='meta')
    assert g['meta_interactions']=='N/A' and m['landing_views'] is None
    cfg=next(r for r in js['tables']['project_settings'] if r['project_id']=='f')
    assert cfg['simple_monthly_average'] and Decimal(cfg['margin'])==Decimal('.08')
    assert cfg['meta_tax_rate']==cfg['google_tax_rate']=='0.05'
    data=csv_bytes(report);assert data.startswith(b'\xef\xbb\xbf')
    rows=list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
    assert {'missing','not_applicable','value'}<=set(r['value_status'] for r in rows)
    wb=load_workbook(BytesIO(xlsx_bytes(report)))
    assert 'daily_ads' in wb.sheetnames and 'project_settings' in wb.sheetnames
    assert any(c.value=='100.123456789123456789' and c.data_type=='s' for row in wb['daily_ads'] for c in row)


def test_overview_matches_current_finance_settings_and_formula_cells_are_literal():
    cfg=settings();raw=fetch({'key':'m','platform':'meta'},date(2026,6,1),None,'f')['rows']
    raw[0]['ad_name']='=HYPERLINK("https://evil","x")'
    frame=pd.DataFrame(raw)
    view={'keys':['m'],'at':'2026-12-02T10:00:00+08:00','errors':[]}
    report=overview_bundle(frame,cfg,'f',('2026-06-01','2026-06-10'),view)
    assert report['metadata']['project_name']=='f'
    first=json_bytes(report)
    cfg['overview_economics']['f']['ticket']='1500'
    assert first!=json_bytes(overview_bundle(frame,cfg,'f',('2026-06-01','2026-06-10'),view))
    wb=load_workbook(BytesIO(xlsx_bytes(report)))
    assert all(c.data_type!='f' for sh in wb for row in sh for c in row)
    assert "'=HYPERLINK" in csv_bytes(report).decode('utf-8-sig')
    assert report['tables']['platform_windows'][0]['paid_first_date']=='2026-06-01'


def test_budget_export_missing_not_zero_and_no_raw_settings():
    cfg=settings();v={'at':'now','results':{'fm':{'spend':100.1,'spend_raw':'100.123456789123456789','currency':'TWD','since':'2026-06-01','until':'2026-06-10'}}}
    report=budget_bundle(cfg,v,date(2026,6,10))
    rows=report['tables']['project_budgets']
    assert next(r for r in rows if r['plan_id']=='fm')['spend']=='100.123456789123456789'
    assert next(r for r in rows if r['plan_id']=='fg')['spend'] is None
    assert 'SECRET_' not in json_bytes(report).decode()


def test_empty_or_future_category_can_export_without_error():
    s=collect_category(settings(),'檔期',['m','g'],date(2026,5,1),fetch)
    assert not s['rows'];assert not category_bundle(s,settings())['tables']['daily_ads']


def test_sensitive_text_inside_allowed_business_labels_is_scrubbed():
    from mori.report_exports import bundle
    r=bundle({'project_name':'mail test@example.com 0912345678 access_token=hidden'}, {'x':[{'name':'EAA'+'x'*40}]})
    assert 'hidden' not in json_bytes(r).decode() and 'test@example' not in json_bytes(r).decode()


def test_category_ui_platform_and_exports_reuse_loaded_snapshot():
    from streamlit.testing.v1 import AppTest
    code='''
import streamlit as st
from mori.category_reports import render_category
def counted(*args):
 st.session_state.calls=st.session_state.get('calls',0)+1
 return st.session_state.fetch(*args)
render_category(st.session_state.settings,counted)
'''
    app=AppTest.from_string(code,default_timeout=20)
    app.session_state['settings']=settings();app.session_state['fetch']=fetch
    app.run();assert not app.exception
    app.button(key='category_read').click().run();assert not app.exception
    calls=app.session_state.calls
    app.radio(key='category_platform').set_value('google').run();assert not app.exception
    app.radio(key='category_export_format').set_value('JSON').run();assert not app.exception
    assert app.session_state.calls==calls==4
    report=json.loads(app.session_state['category_export_cache'][1])
    assert {r['platform'] for r in report['tables']['daily_ads']}=={'google'}
    app.radio(key='category_choice').set_value('新店開幕').run();assert not app.exception
    assert app.session_state.calls==calls
