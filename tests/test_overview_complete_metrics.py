from decimal import Decimal
from period_fixtures import with_period_audit

import pandas as pd

from mori.overview_data import metrics, reach_for
from mori.overview_tables import (performance_rows, campaign_shares, budget_settings,
                                  basic_demand_rows, result_metric)
from mori.providers import GoogleProvider, MetaProvider


def sample():
    return pd.DataFrame([
        dict(account_key='m', platform='meta', campaign_id='1', campaign_name='轉換｜再行銷',
             campaign_objective='OUTCOME_SALES', adset_id='2', adset_name='再行銷', ad_id='3',
             date=day, spend=spend, impressions=imps, clicks=clicks, all_clicks=clicks * 2,
             outbound_clicks=clicks / 2, conversions=bookings, landing_views=clicks / 2,
             currency='TWD', channel='META')
        for day, spend, imps, clicks, bookings in [('2026-10-01', 100, 1000, 10, 2), ('2026-10-02', 300, 2000, 20, 3)]])


def test_click_bases_are_separate_and_costs_use_weighted_totals():
    m = metrics(sample())
    assert m['cpa'] == 80 and m['cpc'] == Decimal(400) / 30
    assert m['all_cpc'] == Decimal(400) / 60 and m['outbound_cpc'] == Decimal(400) / 15
    period=('2026-10-01','2026-10-02')
    report=with_period_audit({'account_key':'m','rows':sample().to_dict('records')},period)
    row = performance_rows(sample(), [report], period)[0]
    assert row['購買次數'] == 5 and row['每次成果成本'] == 80
    assert row['CPC（全部點擊）'] != row['CPC（連結點擊）']


def test_reach_is_exact_scope_not_daily_sum_or_borrowed_after_project_date_clipping():
    frame = sample()
    report = {'account_key': 'm', 'rows': frame.to_dict('records'), 'reach_metrics': [
        {'scope': 'ad', 'ad_id': '3', 'since': '2026-10-01', 'until': '2026-10-02', 'reach': 1200}]}
    assert reach_for(frame, [report], ('2026-10-01', '2026-10-02')) == 1200
    assert reach_for(frame.iloc[:1], [report], ('2026-10-01', '2026-10-02')) is None
    row = performance_rows(frame, [report], ('2026-10-01', '2026-10-02'), level='ad')[0]
    assert row['頻率'] == Decimal('2.5')


def test_base_demand_is_observed_cost_per_calendar_day_not_a_claimed_cap():
    rows = basic_demand_rows(sample(), ('2026-10-01', '2026-10-04'))
    assert rows[0]['平均每日花費'] == 100 and rows[0]['實際有花費日數'] == 2
    assert rows[1]['花費'] is None


def test_pmax_shares_do_not_show_budget_loss_or_average_daily_percentages():
    frame = sample().assign(account_key='g', platform='google', channel='PERFORMANCE_MAX')
    report = {'account_key': 'g', 'rows': frame.to_dict('records'), 'share_period_metrics': [
        {'campaign_id': '1', 'since': '2026-10-01', 'until': '2026-10-02',
         'searchImpressionShare': '.0999', 'searchRankLostImpressionShare': '.9001'}]}
    rows = campaign_shares(frame, [report], ('2026-10-01', '2026-10-02'))
    assert rows[0]['搜尋聯播網曝光比重'] == '<10%'
    assert rows[0]['搜尋錯失曝光比重（預算）'] == '不適用'
    assert rows[0]['搜尋錯失曝光比重（排名）'] == '>90%'
    assert not campaign_shares(frame.iloc[:1], [report], ('2026-10-01', '2026-10-02'))


def test_search_share_matching_survives_nan_from_mixed_pmax_dataframe():
    search = sample().assign(account_key='g', platform='google', channel='SEARCH')
    pmax = search.assign(campaign_id='9', asset_group_id='8', channel='PERFORMANCE_MAX')
    combined = pd.concat([search, pmax])
    report = {'account_key': 'g', 'rows': search.to_dict('records') + pmax.to_dict('records'),
              'search_metrics': [{'campaign_id': '1', 'date': '2026-10-01', 'searchImpressionShare': '.5'}]}
    assert len(campaign_shares(combined, [report])) == 1


def test_shared_budget_appears_once_and_not_multiplied_by_children():
    frame = sample().assign(account_key='g', platform='google')
    extra = frame.copy().assign(campaign_id='9', campaign_name='另一活動')
    frame = pd.concat([frame, extra])
    report = {'account_key': 'g', 'budget_metrics': [dict(scope='campaign', id=cid, budget_id='b',
              amount='600', period='每日', shared=True) for cid in ('1', '9')]}
    rows = budget_settings(frame, [report])
    assert len(rows) == 1 and rows[0]['目前預算'] == 600
    assert '另一活動' in rows[0]['活動']


def test_interaction_result_uses_one_definition_even_for_mixed_video_optimization_goals():
    frame = sample().assign(campaign_objective='OUTCOME_ENGAGEMENT', optimization_goal=['THRUPLAY', 'POST_ENGAGEMENT'])
    frame['meta_interactions']=[12,8]
    frame['meta_interaction_basis']='meta_reactions_comments_shares_saves_v1'
    label, value, cost = result_metric(frame, metrics(frame), None)
    assert value==20 and cost==20 and label=='互動次數'


def test_google_queries_keep_pmax_budget_loss_out_and_parse_current_budget_micros():
    p = GoogleProvider({'GOOGLE_CLIENT_ID': 'x', 'GOOGLE_CLIENT_SECRET': 'x', 'GOOGLE_REFRESH_TOKEN': 'x'})
    p.fetch_booking_model = lambda *a: {'rows': []}
    queries = []
    def query(account, sql):
        queries.append(sql)
        if 'campaign_budget.amount_micros' in sql:
            return [{'campaign': {'id': '1', 'status': 'PAUSED'},
                     'campaignBudget': {'id': '2', 'amountMicros': '600000000', 'period': 'DAILY'}}]
        return []
    p.query = query
    report = p.fetch_overview({}, '2026-10-01', '2026-10-02')
    assert report['budget_metrics'][0]['amount'] == '600'
    assert all('search_budget_lost_impression_share' not in q for q in queries if "= 'PERFORMANCE_MAX'" in q)
    assert not report['overview_warnings']


def test_meta_budget_parent_settings_and_all_clicks_are_optional():
    p = MetaProvider({'META_ACCESS_TOKEN': 'x'})
    def get(path, params):
        if not path:
            return {key: {'id': key, 'account_id': '99', 'daily_budget': '60000',
                    'optimization_goal': 'OFFSITE_CONVERSIONS'} for key in params['ids'].split(',')}
        if path == 'act_99' and 'insights' not in path:
            return {'currency': 'TWD', 'timezone_name': 'Asia/Taipei'}
        if params.get('level') == 'ad' and 'spend' in params['fields']:
            return {'data': [{'date_start': '2026-10-01', 'campaign_id': '1', 'adset_id': '2', 'ad_id': '3',
                              'spend': '100', 'inline_link_clicks': '10', 'clicks': '20', 'actions': []}]}
        return {'data': []}
    p._get = get
    report = p.fetch_overview({'key': 'm', 'platform': 'meta', 'account_id': '99', 'name': 'm', 'meta_action_type': 'purchase'},
                              '2026-10-01', '2026-10-02')
    assert report['rows'][0]['all_clicks'] == 20
    assert all(r['amount'] == '600' for r in report['budget_metrics'])


def test_complete_tables_navigation_and_excel_use_the_same_loaded_snapshot():
    import io
    from openpyxl import load_workbook
    from streamlit.testing.v1 import AppTest
    frame = sample()
    google = frame.assign(account_key='g', platform='google', channel='PERFORMANCE_MAX', campaign_id='9', asset_group_id='8')
    reports = [{'account_key': key, 'rows': part.to_dict('records'), 'timezone': 'Asia/Taipei', 'currency': 'TWD'}
               for key, part in [('m', frame), ('g', google)]]
    app = AppTest.from_string('''
import streamlit as st
from mori.overview_workspace import render_workspace
render_workspace(st.session_state.view,['m','g'],('2026-10-01','2026-10-02'),{}, {}, {'m':{'platform':'meta'},'g':{'platform':'google'}})
''', default_timeout=20)
    view = {'reports': reports, 'keys': ['m', 'g'], 'loaded_keys': ['m', 'g'],
            'period': ('2026-10-01', '2026-10-02'), 'at': '2026-11-29T22:00:00+08:00'}
    app.session_state['view'] = view
    app.session_state['overview_details_meta_TWD']=True
    app.session_state['overview_details_google_TWD']=True
    app.run()
    assert not app.exception
    app.radio(key='overview_detail_level_meta').set_value('ad').run()
    app.radio(key='overview_detail_columns_meta').set_value('全部指標').run()
    app.selectbox(key='overview_trend_metric').set_value('ctr').run()
    assert not app.exception and app.session_state['view'] == view
    assert 'overview_export_cache' not in app.session_state
    assert len(app.get('download_button')) >= 3
    holder = app.session_state['overview_export_deferred'][1]
    assert holder.report is None
    workbook = load_workbook(io.BytesIO(holder.data('Excel')))
    assert {'activity_summary', 'basic_demand', 'current_budget_settings', 'google_search_shares', 'effective_economics'} <= set(workbook.sheetnames)
    app.radio(key='overview_type_google').set_value('全部').run()
    assert not app.exception and app.session_state['view'] == view

