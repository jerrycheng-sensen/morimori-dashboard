"""Synthetic end-to-end regression for period totals, raw daily series and exports."""
from copy import deepcopy
from decimal import Decimal as D

import pandas as pd

from test_meta_spend_audit import fixture, PERIOD
from mori.overview_data import metrics
from mori.overview_finance import financial_summary
from mori.report_exports import overview_bundle


def data():
    frame, meta = fixture()
    for i, row in enumerate(meta['rows']):
        row.update(campaign_name='人工測試轉換', adset_name='新北再行銷', channel='META',
                   conversions=2173 if i == 0 else 0, clicks=10, impressions=100,
                   campaign_objective='OUTCOME_AWARENESS' if row['ad_id']=='2' else 'OUTCOME_SALES')
    google = {'account_key':'g', 'platform':'google', 'currency':'TWD', 'date':'2026-10-01',
              'campaign_id':'g', 'campaign_name':'台中品牌核心', 'ad_id':'g', 'ad_name':'人工Google',
              'adset_name':'台中', 'channel':'SEARCH', 'spend_raw':'143479.532064',
              'spend':143479.532064, 'conversions':D('5375.65'), 'clicks':20, 'impressions':200}
    reports = [meta, {'account_key':'g','rows':[google],'currency':'TWD','timezone':'Asia/Taipei'}]
    frame = pd.DataFrame([*meta['rows'],google])
    view = {'reports':reports, 'keys':['m','g'], 'loaded_keys':['m','g'], 'project_id':'all',
            'period':PERIOD, 'at':'2026-12-21T13:35:39+08:00'}
    return frame, reports, view


def test_period_total_cpa_and_google_precision_change_without_daily_reallocation():
    frame, reports, _ = data(); original=deepcopy(reports)
    result=metrics(frame,reports=reports,period=PERIOD)
    assert result['spend']==D('235645.532064')
    assert result['cpa']==D('235645.532064')/D('7548.65')
    meta=metrics(frame[frame.platform=='meta'],reports=reports,period=PERIOD)
    assert meta['spend']==92166 and meta['cpa']==D(92166)/D(2173)
    assert metrics(frame)['spend']==D('235647.532064')
    assert reports==original
    assert metrics(frame[frame.ad_id=='2'],reports=reports,period=PERIOD)['spend']==5519
    assert metrics(frame[(frame.ad_id=='2')&(frame.date=='2026-10-01')])['spend']==3000


def test_finance_period_fee_tax_and_profit_are_consistent_while_daily_rows_stay_raw():
    frame, reports, _ = data()
    after=financial_summary(frame,{},'all',PERIOD,reports=reports)
    assert after['total']['spend']==D('235645.532064')
    assert after['platforms']['meta']['full_cost']==D(92166)*D('1.03')*D('1.05')
    assert sum(r['spend'] for r in after['rows'])==D('235647.532064')
    assert after['total']['profit']==D('7548.65')*D(201)
    before=financial_summary(frame,{'overview_economics':{'all':{'margin_basis':'before_ads'}}},'all',PERIOD,reports=reports)
    assert before['total']['profit']==after['total']['profit']-before['total']['full_cost']


def test_regions_platform_switch_and_export_summaries_share_the_period_total():
    from mori.region_reports import summaries, region_bundle
    from mori.region_board import scope_rows
    frame,reports,view=data()
    combined,platforms=summaries(frame,reports=reports,period=PERIOD)
    assert sum(r['spend'] or 0 for r in combined)==D('235645.532064')
    north=next(r for r in combined if r['region']=='新北')
    assert north['spend']==92166 and north['spend_share']==D(92166)/D('235645.532064')
    only_meta=scope_rows(frame,'Meta',prepared=(combined,platforms),reports=reports,period=PERIOD)
    assert next(r for r in only_meta if r['region']=='新北')['spend_share']==1
    exported=region_bundle(frame,{},'all',PERIOD,view)['tables']
    assert exported['combined_summary'][0]['spend']=='235645.532064'
    assert sum(D(r['spend']) for r in exported['daily_platform'])==D('235647.532064')
    assert sum(D(r['spend']) for r in exported['finance_period'])==D('235645.532064')
    assert sum(D(r['spend']) for r in exported['activity_summary'])==D('235645.532064')
    assert sum(D(r['spend']) for r in exported['regional_summary'] if r['spend'] is not None)==D('235645.532064')


def test_snapshot_without_audit_stays_explicitly_unverified_not_fabricated():
    frame,reports,_=data(); reports[0].pop('meta_spend_audits')
    result=metrics(frame,reports=reports,period=PERIOD)
    assert result['spend_basis']=='period_cost_unavailable'
    assert result['spend'] is None
    assert result['cpa'] is None and result['cpm'] is None
    assert result['bookings']==D('7548.65')


def test_actual_main_hero_uses_period_spend_and_keeps_session_snapshot_unchanged():
    from streamlit.testing.v1 import AppTest
    _,_,view=data(); original=deepcopy(view)
    app=AppTest.from_string('''
import streamlit as st
from mori.overview_home import render_workspace
render_workspace(st.session_state.view,['m','g'],('2026-09-29','2026-11-18'),{}, {},
    {'m':{'platform':'meta'},'g':{'platform':'google'}})
''')
    app.session_state.view=view
    app.run()
    assert not app.exception
    hero=''.join(e.proto.body for e in app.get('html') if 'mori-stat-grid' in e.proto.body)
    assert '$92,166' in hero and '$92,168' not in hero
    assert '$235,645' in hero and '$235,647' not in hero
    assert 'Meta 整段 API 已核對' in hero
    assert app.session_state.view==original


def test_failed_period_read_hides_costs_in_ui_exports_and_before_ad_profit():
    from streamlit.testing.v1 import AppTest
    frame,reports,view=data()
    reports[0].pop('meta_spend_audits')
    after=financial_summary(frame,{},'all',PERIOD,reports=reports)
    assert after['total']['spend'] is None and after['total']['full_cost'] is None
    assert after['total']['bookings']==D('7548.65')
    before=financial_summary(frame,{'overview_economics':{'all':{'margin_basis':'before_ads'}}},'all',PERIOD,reports=reports)
    assert before['total']['profit'] is None
    bundle=overview_bundle(frame,{},'all',PERIOD,view)
    assert bundle['tables']['combined_summary'][0]['spend'] is None
    meta=next(r for r in bundle['tables']['platform_summary'] if r['platform']=='meta')
    google=next(r for r in bundle['tables']['platform_summary'] if r['platform']=='google')
    assert meta['spend'] is None and meta['cpa'] is None
    assert google['spend']=='143479.532064'
    app=AppTest.from_string('''
import streamlit as st
from mori.overview_home import render_workspace
render_workspace(st.session_state.view,['m','g'],('2026-09-29','2026-11-18'),{}, {},
    {'m':{'platform':'meta'},'g':{'platform':'google'}})
''')
    app.session_state.view=view
    app.run()
    assert not app.exception and app.warning
    hero=''.join(e.proto.body for e in app.get('html') if 'mori-stat-grid' in e.proto.body)
    assert '$92,168' not in hero and '$92,166' not in hero
    assert '$143,479' in hero and '2,173' in hero
