from copy import deepcopy
from decimal import Decimal
import json
import pandas as pd
import pytest
from mori.giveaway_metrics import giveaway_status,giveaway_summary,project_giveaway_rows
from mori.interaction_metrics import META_INTERACTION_BASIS


def row(name,spend,interactions,platform='meta',**kwargs):
    return dict(account_key=platform,platform=platform,currency='TWD',project_id='f',ad_id=name,date='2026-06-01',campaign_id='c',campaign_name='轉換',
                ad_name=name,spend=spend,conversions=2,impressions=1000,clicks=10,meta_interactions=interactions,meta_interaction_basis=META_INTERACTION_BASIS,**kwargs)


def sample():return pd.DataFrame([row('抽獎｜貼文',100,100),row('BN',900,10),row('Google 抽獎',99999,99999,'google')])


def test_only_ad_name_controls_giveaway_and_google_is_inapplicable():
    assert giveaway_status({'platform':'meta','ad_name':'感謝祭抽獎文'})=='only'
    assert giveaway_status({'platform':'meta','ad_name':'BN','campaign_name':'抽獎','adset_name':'抽獎'})=='without'
    assert giveaway_status({'platform':'google','ad_name':'抽獎'})=='N/A'
    assert giveaway_status({'platform':'meta','ad_name':'','campaign_name':'抽獎'})=='unknown'
    assert giveaway_status({'platform':'meta','ad_name':'抽獎','names_verified':False,'verified_name_fields':['campaign_name']})=='unknown'
    assert giveaway_status({'platform':'meta','ad_name':'抽獎','names_verified':False,'verified_name_fields':['ad_name']})=='only'
    assert giveaway_status({'platform':'meta','ad_name':'BN','names_verified':False,'verified_name_fields':float('nan')})=='unknown'


def test_matched_spend_divided_by_matched_interactions_not_mean_cpe_or_google_cost():
    frame=sample();before=frame.copy(deep=True)
    d={r['group']:r for r in giveaway_summary(frame)}
    assert d['all']['spend']==1000 and d['all']['interactions']==110
    assert d['all']['cpe']==Decimal(1000)/110
    assert d['without']['cpe']==90 and d['only']['cpe']==1
    assert d['without']['spend']+d['only']['spend']==d['all']['spend']
    assert d['without']['interactions']+d['only']['interactions']==d['all']['interactions']
    pd.testing.assert_frame_equal(frame,before)


def test_absent_giveaways_is_not_missing_and_unknown_names_are_not_non_giveaways():
    f=pd.DataFrame([row('BN',100,10)])
    d={r['group']:r for r in giveaway_summary(f)}
    assert d['only']['status']=='no_ads' and d['only']['interactions']==0 and d['only']['cpe'] is None
    assert d['all']['cpe']==d['without']['cpe']==10
    f=pd.concat([f,pd.DataFrame([row(None,200,20)])],ignore_index=True)
    d={r['group']:r for r in giveaway_summary(f)}
    assert d['all']['cpe']==10
    assert d['without']['status']=='name_unconfirmed' and d['without']['cpe'] is None
    assert d['unknown']['spend']==200 and d['unknown']['interactions']==20


def test_zero_and_missing_interactions_are_not_fabricated_and_currencies_stay_separate():
    f=pd.DataFrame([row('抽獎',100,0),row('BN',100,None)])
    d={r['group']:r for r in giveaway_summary(f)}
    assert d['all']['cpe'] is None and d['only']['status']=='zero_interactions' and d['without']['status']=='metric_missing'
    f=sample();f.loc[0,'currency']='USD'
    assert {r['currency'] for r in giveaway_summary(f)}=={'USD','TWD'}
    assert giveaway_summary(f[f.platform=='google'])==[]


def test_per_project_and_exports_keep_precision_and_all_three_scopes():
    from mori.report_exports import overview_bundle,json_bytes
    from mori.category_reports import category_bundle
    f=sample();f.loc[1,'spend_raw']='900.123456789'
    rows=project_giveaway_rows(f,{'f':'感謝祭'})
    assert all(r['project_name']=='感謝祭' for r in rows)
    assert next(r for r in rows if r['group']=='without')['spend']==Decimal('900.123456789')
    report=overview_bundle(f,{},'all',('2026-06-01','2026-06-01'),{'keys':['meta','google'],'at':'now'})
    data=json.loads(json_bytes(report))
    assert data['metadata']['giveaway_rule']=='meta_ad_name_contains_抽獎_v1'
    assert {r['group'] for r in data['tables']['giveaway_cpe']}=={'all','without','only','unknown'}
    assert next(r for r in data['tables']['daily_ads'] if r['platform']=='google')['giveaway_group']=='N/A'


def test_current_category_ui_switches_scope_without_new_api_reads():
    from streamlit.testing.v1 import AppTest
    f=sample()[lambda x:x.platform=='meta'].copy();f['campaign_name']='檔期'
    cfg={'accounts':[{'key':'meta','platform':'meta'}],'projects':[{'id':'p','name':'P','group_id':'f','account_key':'meta','keyword':'檔期','start':'2026-06-01','end':'2026-06-02','budget':100}],
         'project_groups':[{'id':'f','name':'感謝祭','category':'檔期'}]}
    app=AppTest.from_string('''
import streamlit as st
from mori.category_reports import render_category
def fetch(*args):
 st.session_state.calls=st.session_state.get('calls',0)+1
 return {'rows':st.session_state.rows,'currency':'TWD'}
render_category(st.session_state.cfg,fetch)
''',default_timeout=20)
    app.session_state.cfg=cfg;app.session_state.rows=f.to_dict('records')
    app.run();app.button(key='category_read').click().run();assert not app.exception
    calls=app.session_state.calls
    app.radio(key='category_cpe_scope').set_value('without').run();assert not app.exception
    html=''.join(x.proto.body for x in app.get('html'))
    assert '排除抽獎' in html and '$90' in html and 'mori-bench-benefits' in html and '感謝祭' in html
    app.radio(key='category_export_format').set_value('JSON').run();assert not app.exception
    report=json.loads(app.session_state['category_export_cache'][1])
    assert report['metadata']['selected_cpe_scope']=='without' and report['tables']['project_giveaway_cpe']
    assert app.session_state.calls==calls
