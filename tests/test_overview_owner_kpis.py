from datetime import date
from decimal import Decimal
from period_fixtures import with_period_audit
from copy import deepcopy
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from mori.core import AppError
from mori.overview_dates import preset_range,validate_range
from mori.overview_finance import scenario,financial_summary,finance_config
from mori.overview_presenter import allocation


def test_costs_and_both_margin_definitions_never_double_deduct():
    base={'margin_basis':'before_ads'}
    meta=scenario(1000,10,'meta',base)
    assert meta['revenue']==Decimal('25125.00')
    assert meta['fee']==30 and meta['tax']==Decimal('51.5')
    assert meta['full_cost']==Decimal('1081.5')
    assert meta['profit']==Decimal('928.5')
    after=scenario(1000,10,'meta',{'margin_basis':'after_ads'})
    assert after['profit']==2010
    assert scenario(1000,10,'google',base)['full_cost']==1050
    assert scenario(1000,10,'meta',{})['profit']==2010
    assert scenario(1000,10,'meta',{'margin_basis':'unconfirmed'})['profit'] is None
    assert scenario(1000,None,'meta',base)['revenue'] is None


@pytest.mark.parametrize('bad',[{'ticket':'NaN'},{'margin':'Infinity'},{'cancel_rate':'1.5'},{'party_size':0}])
def test_invalid_financial_inputs_rejected(bad):
    with pytest.raises(AppError):finance_config(bad)


def rows():
    return pd.DataFrame([dict(account_key=p,platform=p,date='2026-10-01',campaign_id=p,campaign_name='檔期',
       adset_name='再行銷',ad_id=p,ad_name='檔期',channel='META' if p=='meta' else 'SEARCH',
       currency='TWD',spend=100,conversions=2,impressions=1000,clicks=10) for p in ['meta','google']])


def settings():
    return {'projects':[dict(id=p,group_id='festival',name='測試檔期',account_key=p,start='2026-10-01',end='2026-10-31',keyword='檔期',budget=10000) for p in ['meta','google']],
        'project_groups':[{'id':'festival','name':'測試檔期'}],
        'overview_economics':{'festival':{'margin_basis':'before_ads','margin':'0.15'}}}


def test_project_specific_inputs_and_overlapping_ownership():
    data=rows();cfg=settings()
    summary=financial_summary(data,cfg,'festival',('2026-10-01','2026-10-31'))
    assert summary['total']['revenue']==10050
    assert summary['total']['profit']==Decimal('1294.35')
    assert financial_summary(data,cfg,'all',('2026-10-01','2026-10-31'))['total']==summary['total']
    cfg['projects'].append({**cfg['projects'][0],'id':'other','group_id':'second'})
    result=financial_summary(data,cfg,'all',('2026-10-01','2026-10-31'))
    assert result['total']['spend']==200 and result['total']['revenue'] is None
    assert any('多個專案' in w for w in result['issues'])


def test_partial_month_and_project_actual_flight_calendar_ranges():
    today=date(2026,11,30)
    assert preset_range('專案完整走期',today,('2026-09-29','2026-11-18'))==(date(2026,9,29),date(2026,11,18))
    assert preset_range('上個月',date(2024,3,5))==(date(2024,2,1),date(2024,2,29))
    assert preset_range('過去 7 天',today)==(date(2026,11,23),date(2026,11,29))
    assert preset_range('專案完整走期',today,('2026-11-01','2026-12-31'))[1]==today
    with pytest.raises(AppError):validate_range({'start':'2026-12-01','end':'2026-11-18'},today)
    with pytest.raises(AppError):validate_range({'start':'2026-11-01','end':'2026-12-01'},today)


def test_selected_project_survives_widget_cleanup_and_fee_toggle():
    app=AppTest.from_string('''
import streamlit as st
from mori.overview_home import render_workspace
render_workspace(st.session_state.view,['meta','google'],('2026-10-01','2026-10-31'),st.session_state.settings,{}, {'meta':{'platform':'meta'},'google':{'platform':'google'}})
''',default_timeout=20)
    data=rows()
    unrelated={**data.iloc[0].to_dict(),'campaign_name':'別案','ad_name':'別案','ad_id':'unrelated','spend':9000,'conversions':100}
    data=pd.concat([data,pd.DataFrame([unrelated])],ignore_index=True)
    app.session_state['settings']=settings()
    app.session_state['overview_query_has_cash']=True
    app.session_state['view']={'reports':[{'account_key':p,'currency':'TWD','rows':data[data.platform==p].to_dict('records')} for p in ['meta','google']],
      'project_id':'festival','keys':['meta','google'],'loaded_keys':['meta','google'],'at':'2026-11-30T10:00:00+08:00',
      'period':('2026-10-01','2026-10-31')}
    app.session_state['view']['reports']=[with_period_audit(r,app.session_state['view']['period']) for r in app.session_state['view']['reports']]
    app.run();assert not app.exception
    del app.session_state['overview_local_project']
    app.selectbox(key='overview_trend_metric').set_value('bookings').run()
    assert not app.exception
    cards=''.join(x.proto.body for x in app.get('html') if 'mori-stat-grid' in x.proto.body)
    assert '$200' in cards and '$9,200' not in cards
    assert cards.count('<strong>2</strong>')==2 and 'mori-kpi-platform-row google' in cards


def test_allocation_includes_reconciled_percentages_and_escapes_kpi_notes():
    text=allocation(Decimal('125591'),Decimal('157946.91'))
    assert '44.3%' in text and '55.7%' in text
    from mori.overview_presenter import kpi
    assert '&lt;script&gt;<br>下一行' in kpi('x',1,'<script>\n下一行')


def test_finance_save_keeps_loaded_snapshot_and_applies_new_project_assumptions(monkeypatch):
    from pathlib import Path
    monkeypatch.setenv('DEMO_MODE','true')
    app=AppTest.from_file(str(Path(__file__).parents[1]/'app.py'),default_timeout=20).run()
    app.button(key='overview_read').click().run()
    snapshot=deepcopy(app.session_state['report_view'])
    next(x for x in app.number_input if x.label=='本檔利潤率（%）').set_value(12.0)
    next(x for x in app.selectbox if x.label=='利潤率口徑').set_value('before_ads')
    next(x for x in app.button if x.label=='儲存本檔設定').click().run()
    assert not app.exception
    assert app.session_state['report_view']==snapshot
    assert app.session_state['demo_settings']['overview_economics']['all']['margin']=='0.12'
    cards=''.join(x.proto.body for x in app.get('html') if 'mori-stat-grid' in x.proto.body)
    assert '廣告前利潤率 12%' in cards
    assert '請先確認本檔利潤率口徑' not in cards
