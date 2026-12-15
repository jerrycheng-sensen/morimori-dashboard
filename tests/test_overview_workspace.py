from decimal import Decimal

import pandas as pd
from streamlit.testing.v1 import AppTest

from mori.overview_data import metrics, project_slice, ownership_audit, reach_for, strategy


def frame():
    return pd.DataFrame([
        dict(account_key='m', platform='meta', date='2026-05-29', campaign_id='1', campaign_name='轉換｜足球',
             campaign_objective='OUTCOME_SALES', adset_name='再行銷', ad_id='11', ad_name='足球',
             channel='META', currency='TWD', spend=100, spend_raw='100', conversions=2,
             impressions=1000, clicks=10, attribution_detail=True),
        dict(account_key='g', platform='google', date='2026-05-29', campaign_id='2', campaign_name='品牌核心字',
             adset_name='搜尋', ad_id='22', ad_name='搜尋廣告', headlines=['足球'],
             channel='SEARCH', currency='TWD', spend=200, spend_raw='200', conversions=4,
             impressions=2000, clicks=20, attribution_detail=True)])


def plan(account='g'):
    return {'id': account, 'name': '足球', 'account_key': account, 'start': '2026-05-29',
            'end': '2026-07-19', 'budget': 10000,
            'match_conditions': [{'field': 'headlines' if account == 'g' else 'ad_name', 'text': '足球'}]}


def test_google_copy_rules_work_on_detailed_rows_without_campaign_cost_substitution():
    rows = frame()
    part, issue = project_slice(rows, [plan()], ('2026-05-29', '2026-07-19'))
    assert not issue and metrics(part)['spend'] == 200 and metrics(part)['bookings'] == 4
    rows.loc[1, 'attribution_detail'] = False
    part, issue = project_slice(rows, [plan()], ('2026-05-29', '2026-07-19'))
    assert part.empty and '明細' in issue


def test_union_ownership_and_cash_basis_never_double_count():
    rows = frame()
    group = {'name': '足球', 'plans': [plan(), plan('m')]}
    audit = ownership_audit(rows, {'a': group, 'b': group}, ('2026-05-29', '2026-07-19'))
    assert audit['conflicts'] == {0, 1} and not audit['unassigned']
    part, issue = project_slice(rows, group['plans'] * 2, ('2026-05-29', '2026-07-19'))
    assert not issue and len(part) == 2
    assert metrics(part)['spend'] == 300
    assert metrics(part, True)['spend'] == Decimal('318.1500')


def test_historical_event_override_is_date_scoped_and_does_not_mutate_input():
    rows = frame()
    rows['event_counts'] = [{}, {'7': '9.5', '8': '4'}]
    rows['event_catalog_ids'] = [[], ['7', '8']]
    rows['events_audited'] = [False, True]
    settings = {'festival_model': {'booking_timelines': {'g': [
        {'since': '2026-05-29', 'until': '2026-07-19', 'google_action_ids': ['7']}]}}}
    part, issue = project_slice(rows, [plan()], ('2026-05-29', '2026-07-19'), settings)
    assert not issue and metrics(part)['bookings'] == Decimal('9.5')
    assert rows.loc[1, 'conversions'] == 4
    rows.loc[1, 'events_audited'] = False
    assert project_slice(rows, [plan()], ('2026-05-29', '2026-07-19'), settings)[0].empty


def test_partial_campaign_never_borrows_whole_campaign_reach():
    rows = frame().iloc[[0]]
    report = {'account_key': 'm', 'rows': rows.to_dict('records') * 2,
              'reach_metrics': [{'scope': 'campaign', 'campaign_id': '1', 'since': '2026-05-29',
                                 'until': '2026-07-19', 'reach': 900}]}
    assert reach_for(rows, [report], ('2026-05-29', '2026-07-19')) is None
    report['reach_metrics'].append({'scope': 'selection', 'ad_ids': ['11'], 'since': '2026-05-29',
                                    'until': '2026-07-19', 'reach': 300})
    assert reach_for(rows, [report], ('2026-05-29', '2026-07-19')) == 300


def test_nonbrand_is_not_misclassified_as_brand_and_unknown_is_not_new_customer():
    assert strategy({'platform': 'google', 'channel': 'SEARCH', 'campaign_name': '非品牌搜尋'}) == '非品牌'
    assert strategy({'platform': 'meta', 'campaign_objective': 'OUTCOME_SALES', 'campaign_name': '轉換'}) == '未分類'


def test_snapshot_navigation_and_fee_toggle_render_without_provider_calls():
    app = AppTest.from_string('''
import streamlit as st
from mori.overview_workspace import render_workspace
render_workspace(st.session_state.view,['m','g'],('2026-05-29','2026-07-19'),st.session_state.settings,{'m':'Meta','g':'Google'},st.session_state.accounts)
''', default_timeout=20)
    app.session_state['accounts'] = {'m': {'platform': 'meta', 'meta_action_type': 'purchase'},
                                     'g': {'platform': 'google', 'google_conversion_mode': 'selected', 'google_action_ids': ['8']}}
    app.session_state['settings'] = {'projects': [plan(), plan('m')]}
    data = frame()
    app.session_state['view'] = {'reports': [{'account_key': key, 'rows': data[data.account_key == key].to_dict('records'),
                                             'currency': 'TWD', 'timezone': 'Asia/Taipei'} for key in ('m', 'g')],
                                 'keys': ['m', 'g'], 'loaded_keys': ['m', 'g'], 'period': ('2026-05-29', '2026-07-19'),
                                 'at': '2026-11-29T17:00:00+08:00'}
    app.run()
    assert not app.exception
    app.toggle(key='overview_cash').set_value(True).run()
    assert not app.exception
    app.session_state['overview_details_google_TWD']=True
    app.run()
    app.radio(key='overview_type_google').set_value('全部').run()
    assert not app.exception
    assert any('Google' in m.value for m in app.markdown)
