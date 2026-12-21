from copy import deepcopy
from decimal import Decimal
from unittest.mock import Mock

import pandas as pd
import pytest

from mori.core import AppError
from mori.meta_spend_audit import collect, reconcile

PERIOD = ('2026-09-29', '2026-11-18')


def fixture():
    # Explicitly synthetic regression: the reported two-dollar discrepancy.
    rows = [dict(account_key='m', platform='meta', currency='TWD', ad_id=ad,
                 ad_name='人工測試廣告', date=day, spend_raw=cost, spend=float(cost),
                 campaign_id='1', conversions=0, impressions=0, clicks=0)
            for ad, day, cost in [('1', '2026-10-01', '46669'), ('2', '2026-10-01', '3000'),
                                  ('2', '2026-10-02', '2521'), ('3', '2026-10-01', '39978')]]
    whole = [dict(ad_id=ad, ad_name='人工測試曝光' if ad == '2' else '人工測試廣告',
                  date=PERIOD[0], date_stop=PERIOD[1], spend_raw=cost)
             for ad, cost in [('1', '46669'), ('2', '5519'), ('3', '39978')]]
    report = {'account_key': 'm', 'currency': 'TWD', 'timezone': 'Asia/Taipei', 'rows': rows,
              'read_started_at': '2026-12-21T13:35:00+08:00', 'meta_spend_audits': [
              {'since': PERIOD[0], 'until': PERIOD[1], 'status': 'ready', 'rows': whole,
               'currency': 'TWD', 'timezone': 'Asia/Taipei', 'read_at': '2026-12-21T13:35:10+08:00'}]}
    return pd.DataFrame(rows), report


def test_two_dollar_difference_is_exact_and_does_not_change_source_rows():
    frame, report = fixture(); before = deepcopy(report)
    summary, rows = reconcile(frame, [report], PERIOD)
    assert summary[0]['daily_spend'] == '92168'
    assert summary[0]['period_spend'] == '92166'
    assert summary[0]['difference'] == '2' and summary[0]['differing_ads'] == 1
    assert [(r['ad_id'], r['difference']) for r in rows if Decimal(r['difference'])] == [('2', '2')]
    assert report == before and frame.spend_raw.tolist() == ['46669', '3000', '2521', '39978']
    assert sum(Decimal(r['difference']) for r in rows) == Decimal(summary[0]['difference'])


@pytest.mark.parametrize('mutation', ['missing', 'duplicate_daily', 'duplicate_whole', 'clipped', 'currency', 'orphan', 'missing_ad', 'wrong_window', 'wrong_timezone'])
def test_incomplete_or_different_scope_is_not_used_as_a_matched_comparison(mutation):
    frame, report = fixture(); audit = report['meta_spend_audits'][0]
    if mutation == 'missing': report.pop('meta_spend_audits')
    elif mutation == 'duplicate_daily': frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    elif mutation == 'duplicate_whole': audit['rows'].append(deepcopy(audit['rows'][0]))
    elif mutation == 'clipped': frame = frame[frame.date != '2026-10-02']
    elif mutation == 'currency': audit['currency'] = 'USD'
    elif mutation == 'orphan': audit['rows'].append({**audit['rows'][0], 'ad_id': '99', 'spend_raw': '1'})
    elif mutation == 'missing_ad': audit['rows'].pop()
    elif mutation == 'wrong_window': audit['rows'][0]['date_stop'] = '2026-11-19'
    elif mutation == 'wrong_timezone': audit['timezone'] = 'America/Los_Angeles'
    summary, rows = reconcile(frame, [report], PERIOD)
    assert summary[0]['status'] == '未核對' and summary[0]['period_spend'] is None and not rows


def test_ad_subset_is_permitted_but_not_a_partial_date_selection_of_an_ad():
    frame, report = fixture()
    selected = frame[frame.ad_id == '2']
    result, rows = reconcile(selected, [report], PERIOD)
    assert result[0]['daily_spend'] == '5521' and result[0]['period_spend'] == '5519'
    assert len(rows) == 1
    assert reconcile(selected.iloc[[0]], [report], PERIOD)[0][0]['period_spend'] is None


def test_offsetting_ad_differences_are_still_reported():
    frame, report = fixture()
    report['meta_spend_audits'][0]['rows'][0]['spend_raw'] = '46671'
    summary, _ = reconcile(frame, [report], PERIOD)
    assert summary[0]['difference'] == '0' and summary[0]['differing_ads'] == 2
    assert summary[0]['status'] == '逐日與整段不同'


def test_collection_fetches_each_window_once_and_keeps_only_safe_fields():
    frame, report = fixture(); whole = report.pop('meta_spend_audits')[0]['rows']
    provider = Mock()
    provider.fetch_budget.return_value = {'rows': [{**r, 'access_token': 'must-not-persist'} for r in whole],
        'spend_basis': 'meta_ad_whole_period', 'currency': 'TWD', 'timezone': 'Asia/Taipei'}
    collect(report, {'key': 'm'}, provider, [PERIOD, PERIOD])
    assert provider.fetch_budget.call_count == 1
    assert 'must-not-persist' not in str(report)
    assert reconcile(frame, [report], PERIOD)[0][0]['difference'] == '2'
    provider.fetch_budget.side_effect = AppError('測試連線失敗')
    failed = {'currency': 'TWD', 'timezone': 'Asia/Taipei'}
    collect(failed, {'key': 'm'}, provider, [PERIOD])
    assert failed['meta_spend_audits'][0]['status'] == 'unavailable' and failed['overview_warnings']


def test_ui_and_export_keep_daily_values_and_expose_comparison_without_provider_calls():
    from streamlit.testing.v1 import AppTest
    from mori.report_exports import overview_bundle
    frame, report = fixture()
    view = {'reports': [report], 'keys': ['m'], 'at': '2026-12-21T13:35:20+08:00'}
    bundle = overview_bundle(frame, {}, 'all', PERIOD, view)
    assert bundle['tables']['meta_spend_audit'][0]['difference'] == '2'
    assert bundle['tables']['platform_summary'][0]['spend'] == '92166'
    assert sum(Decimal(r['spend']) for r in bundle['tables']['daily_ads']) == Decimal('92168')
    app = AppTest.from_string('''
import streamlit as st
from mori.meta_spend_audit import render
render(st.session_state.frame, st.session_state.reports, ('2026-09-29','2026-11-18'))
''')
    app.session_state.frame = frame; app.session_state.reports = [report]
    app.run()
    assert not app.exception and not app.warning
    assert any('$92,168' in m.value and '$92,166' in m.value for m in app.markdown)
    assert app.dataframe and not app.expander[0].proto.expanded


def test_explicit_loader_collects_period_cost_once_and_repeated_render_does_not_fetch():
    from mori.overview_loading import fetch_overview_account
    frame, base = fixture(); whole = base['meta_spend_audits'][0]['rows']
    class Provider:
        calls = []
        def fetch_overview(self, account, start, end):
            self.calls.append(('daily', str(start), str(end)))
            return {k: deepcopy(base[k]) for k in ('rows', 'currency', 'timezone')}
        def fetch_budget(self, account, start, end):
            self.calls.append(('period', start, end))
            return {'rows': deepcopy(whole), 'spend_basis': 'meta_ad_whole_period',
                    'currency': 'TWD', 'timezone': 'Asia/Taipei'}
        def fetch_selection_reach(self, *args): return None
    provider = Provider()
    account = {'key': 'm', 'platform': 'meta'}
    settings = {'projects': [{'id': 'p', 'name': 'p', 'account_key': 'm', 'start': PERIOD[0],
                             'end': PERIOD[1], 'keyword': '人工', 'match_field': 'ad_name'}]}
    report = fetch_overview_account(account, provider, *PERIOD, settings, 'plan:p')
    assert provider.calls == [('daily', *PERIOD), ('period', *PERIOD)]
    for _ in range(3):
        summary, rows = reconcile(pd.DataFrame(report['rows']), [report], PERIOD)
        assert summary[0]['difference'] == '2'
    assert len(provider.calls) == 2
