from copy import deepcopy
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from mori.core import AppError, TAIPEI
from mori.regional_search import classify, scope, collect_account, refresh, selected_rows, matrix, export_report


def settings():
    return {'accounts': [{'key': 'g', 'account_id': '123', 'platform': 'google'}],
            'project_groups': [{'id': 'festival', 'name': '合成檔期', 'start': '2026-09-29', 'end': '2026-11-30',
                                'reporting': {'flight_end': '2026-11-30', 'mode': 'rolling'}}],
            'projects': [{'id': 'p', 'group_id': 'festival', 'account_key': 'g', 'start': '2026-10-01', 'end': '2026-11-18'}]}


class Provider:
    def __init__(self): self.calls = []; self.mode = None
    def query(self, account, sql):
        self.calls.append(sql)
        if self.mode == 'error': raise AppError('Google Ads API 錯誤：RESOURCE_EXHAUSTED')
        if 'FROM customer' in sql:
            return [{'customer': {'currencyCode': 'TWD', 'timeZone': 'Asia/Taipei'}}]
        if 'FROM keyword_view' in sql:
            return [{'campaign': {'id': '1'}, 'segments': {'adNetworkType': 'SEARCH'},
                     'adGroupCriterion': {'keyword': {'text': '燒肉推薦' if self.mode == 'generic' else '森森燒肉'}},
                     'metrics': {'impressions': '900' if self.mode == 'keyword_partial' else '1000'}}]
        if 'segments.date,' in sql:
            # All results belong to the source window, with a deliberate off-air gap.
            out = [{'campaign': {'id': '1'}, 'segments': {'adNetworkType': 'SEARCH', 'date': '2026-10-01'},
                    'metrics': {'costMicros': '100000001', 'impressions': '1000', 'clicks': '100'}}]
            if self.mode == 'duplicate': out.append(out[0])
            if self.mode == 'mismatch': out[0]['metrics']['clicks'] = '99'
            return out
        if 'metrics.search_impression_share' in sql:
            network = "segments.ad_network_type = 'SEARCH'" in sql
            m = {'costMicros': '100000001' if network else '110000001', 'impressions': '1000' if network else '1100',
                 'clicks': '100' if network else '110', 'searchImpressionShare': '.5',
                 'searchBudgetLostImpressionShare': '.3', 'searchRankLostImpressionShare': '.2'}
            if self.mode == 'sentinel': m['searchImpressionShare'] = '.0999'
            return [{'campaign': {'id': '1', 'name': '台中｜品牌核心字'},
                     'segments': {'adNetworkType': 'SEARCH'} if network else {}, 'metrics': m}]
        return [{'campaign': {'id': '1', 'name': '台中｜品牌核心字'}},
                {'campaign': {'id': '2', 'name': '台南｜品牌核心字'}},
                {'campaign': {'id': '3', 'name': '台中｜高意圖字'}}]


class Store:
    def __init__(self): self.saved = {}; self.writes = 0
    def read(self, path, default=None): return deepcopy(self.saved.get(path, default)), None
    def write(self, path, data, sha, **kwargs): self.saved[path] = deepcopy(data); self.writes += 1


@pytest.mark.parametrize('name,expected', [
    ('台中｜品牌核心字', ('台中', '品牌核心字')),
    ('臺南 | 品牌＋門店／地區字', ('台南', '品牌＋門店／地區字')),
    ('新北｜品牌+高意圖字', ('新北', '品牌＋高意圖字')),
    ('桃園｜高意圖字', None), ('台中｜品牌核心字｜PMAX', None),
    ('桃園新竹｜品牌核心字', None), ('全台｜品牌核心字', None)])
def test_explicit_region_and_brand_types_only(name, expected):
    assert classify(name) == expected


def test_project_window_keeps_preheat_and_formal_end_after_early_delivery_stop():
    s = scope(settings(), 'festival', date(2026, 12, 30))
    assert (s['since'], s['until']) == ('2026-09-29', '2026-11-30')
    assert scope(settings(), 'festival', date(2026, 11, 10))['signature'] == s['signature']
    changed = settings(); changed['project_groups'][0]['reporting']['flight_end'] = '2026-12-01'
    assert scope(changed, 'festival')['path'] != s['path']
    assert '123' not in s['path'] and 'accounts' in s


def test_api_all_network_actuals_and_search_only_forecast_have_distinct_denominators():
    p = Provider(); r = collect_account(p, settings()['accounts'][0], '2026-09-29', '2026-11-30')
    assert len(r['rows']) == 2 and len(r['excluded']) == 1
    a = r['rows'][0]
    assert a['historical']['cost'] == '110.000001'
    assert a['google_search']['cost'] == '100.000001'
    assert Decimal(a['scenario']['budget_recovery_cost']) == Decimal('160.0000016')
    assert Decimal(a['scenario']['full_eligibility_cost']) == Decimal('200.000002')
    assert a['scenario']['projection_ready'] is False
    assert a['scenario']['unique_people'] is None
    assert a['brand_scope'] == 'historical_keywords_verified'
    assert r['rows'][1]['status'] == 'unreported' and 'historical' not in r['rows'][1]
    for sql in p.calls:
        assert not any(s in sql for s in ('metrics.conversions', 'all_conversions', 'interactions'))
        if 'segments.ad_network_type' in sql.split(' WHERE ')[-1]:
            assert 'segments.ad_network_type' in sql.split(' FROM ')[0]
        if 'segments.date BETWEEN' in sql:
            assert "'2026-09-29' AND '2026-11-30'" in sql


@pytest.mark.parametrize('mode', ['generic', 'keyword_partial', 'sentinel'])
def test_bad_keyword_scope_or_censored_share_keeps_actuals_without_fabricating_forecast(mode):
    p = Provider(); p.mode = mode
    r = collect_account(p, settings()['accounts'][0], '2026-09-29', '2026-11-30')['rows'][0]
    assert r['historical']['cost'] == '110.000001'
    assert r['scenario'] is None and r['scenario_reason']


@pytest.mark.parametrize('mode', ['duplicate', 'mismatch'])
def test_bad_daily_reconciliation_never_replaces_saved_good_data(mode):
    p = Provider(); store = Store(); s = settings()
    good = refresh(store, s, 'festival', lambda a: p, datetime(2026, 12, 30, tzinfo=TAIPEI))
    p.mode = mode
    with pytest.raises(AppError): refresh(store, s, 'festival', lambda a: p)
    assert list(store.saved.values()) == [good] and store.writes == 1


def test_cache_lease_and_six_regions_matrix_preserve_missing_as_missing():
    store = Store(); p = Provider()
    snapshot = refresh(store, settings(), 'festival', lambda a: p)
    calls = len(p.calls)
    assert store.writes == 1
    assert len(matrix(snapshot)) == 18
    missing = [r for r in matrix(snapshot) if r['地區'] == '桃園']
    assert all(r['花費'] is None and r['實績狀態'] == '未找到此類活動' for r in missing)
    assert len(selected_rows(snapshot, '台中')) == 1 and selected_rows(snapshot, '高雄') == []
    assert len(p.calls) == calls
    snapshot['accounts'][0]['rows'][0]['historical']['access_token'] = 'SHOULD_NEVER_EXPORT'
    report = export_report(snapshot, selected_rows(snapshot))
    assert report['tables']['regional_brand_search'][0]['historical_cost'] == '110.000001'
    assert not any(k in str(report) for k in ('refresh_token', 'access_token', 'account_id', '森森燒肉'))
    from mori.report_exports import csv_bytes
    snapshot['name'] = '=SENSITIVE()'
    text = csv_bytes(export_report(snapshot, selected_rows(snapshot))).decode('utf-8-sig')
    assert "'=SENSITIVE()" in text


def test_native_page_never_queries_api_on_filter_or_export_rerun():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_string('''
import streamlit as st
from tests.test_regional_search import settings, Provider, Store
from mori.regional_search_ui import render_regional_search
if 'store' not in st.session_state:
    st.session_state.store=Store()
    st.session_state.provider=Provider()
render_regional_search(settings(),st.session_state.store,lambda a:st.session_state.provider)
''').run()
    assert not app.exception
    assert not app.session_state.provider.calls
    app.button(key='regional_search_refresh').click().run()
    assert not app.exception
    calls = len(app.session_state.provider.calls)
    assert calls > 0
    app.selectbox(key='search_region').set_value('台中').run()
    app.radio(key='search_kind').set_value('品牌核心字').run()
    app.run()
    assert not app.exception
    assert len(app.session_state.provider.calls) == calls
    assert app.session_state.store.writes == 1
