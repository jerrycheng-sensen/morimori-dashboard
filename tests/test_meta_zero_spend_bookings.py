"""Synthetic regression: preheat ads keep action-only rows in the formal window."""
from copy import deepcopy
from decimal import Decimal as D

import pandas as pd
import pytest

from mori.meta_spend_audit import reconcile
from mori.overview_data import metrics
from mori.report_exports import overview_bundle

PERIOD = ('2026-10-01', '2026-11-30')


def source():
    rows = [dict(account_key='m',platform='meta',currency='TWD',ad_id=ad,
                 ad_name='Synthetic preheat' if ad == '1' else 'Synthetic formal',
                 campaign_id='1',campaign_name='Synthetic',adset_name='Synthetic',channel='META',
                 date=day,spend_raw=cost,spend=float(cost),conversions=bookings,
                 conversion_raw=str(bookings),impressions=0,clicks=0)
            for ad,day,cost,bookings in [('1','2026-10-01','0',2),
                                       ('1','2026-10-02','0',3),
                                       ('2','2026-10-01','100',10)]]
    report = {'account_key':'m','currency':'TWD','timezone':'Asia/Taipei','rows':rows,
              'meta_spend_audits':[{'since':'2026-10-01','until':'2026-11-18',
                'status':'ready','currency':'TWD','timezone':'Asia/Taipei',
                'rows':[{'ad_id':'2','ad_name':'Synthetic formal','date':'2026-10-01',
                         'date_stop':'2026-11-18','spend_raw':'99'}]}]}
    return pd.DataFrame(rows), report


def test_complete_cost_response_can_omit_zero_spend_action_ads_without_losing_bookings():
    frame, report = source(); before = deepcopy(report)
    summary, detail = reconcile(frame,[report],PERIOD)
    assert summary[0]['period_spend'] == '99'
    assert summary[0]['zero_cost_action_ads'] == 1
    omitted = next(r for r in detail if r['ad_id'] == '1')
    assert omitted['period_spend'] == '0'
    assert omitted['period_spend_basis'] != 'period_api_row'
    total = metrics(frame,reports=[report],period=PERIOD)
    assert total['bookings'] == 15 and total['spend'] == 99 and total['cpa'] == D(99)/15
    view = {'reports':[report],'at':'synthetic','keys':['m']}
    tables = overview_bundle(frame,{},'all',PERIOD,view)['tables']
    assert tables['combined_summary'][0]['spend'] == '99'
    assert tables['combined_summary'][0]['bookings'] == '15'
    assert sum(D(r['conversions']) for r in tables['daily_ads']) == 15
    assert report == before


@pytest.mark.parametrize('raw', ['1', None, 'NaN'])
def test_positive_or_unknown_cost_of_an_omitted_ad_still_blocks_period_total(raw):
    frame, report = source()
    frame['spend'] = frame['spend'].astype(object)
    frame.loc[frame.ad_id == '1','spend_raw'] = raw
    frame.loc[frame.ad_id == '1','spend'] = raw
    report['rows'] = frame.to_dict('records')
    try:
        summary, detail = reconcile(frame,[report],PERIOD)
    except (ValueError, TypeError):
        pytest.fail('Malformed costs must produce an unverified result, not an uncaught exception')
    assert summary[0]['period_spend'] is None and not detail


def test_failed_audit_or_missing_paid_ad_cannot_be_treated_as_zero():
    frame, report = source()
    report['meta_spend_audits'][0]['status'] = 'unavailable'
    assert reconcile(frame,[report],PERIOD)[0][0]['period_spend'] is None


def test_unknown_raw_cost_is_not_certified_by_a_numeric_default_zero():
    frame, report = source()
    frame.loc[frame.ad_id == '1','spend_raw'] = None
    frame.loc[frame.ad_id == '1','spend'] = 0
    report['rows'] = frame.to_dict('records')
    assert reconcile(frame,[report],PERIOD)[0][0]['period_spend'] is None
    frame, report = source()
    report['meta_spend_audits'][0]['rows'] = []
    assert reconcile(frame,[report],PERIOD)[0][0]['period_spend'] is None


def test_ui_uses_cost_evidence_and_does_not_repeat_a_futile_refresh_warning():
    from streamlit.testing.v1 import AppTest
    frame, report = source()
    app = AppTest.from_string('''
import streamlit as st
from mori.meta_spend_audit import render
render(st.session_state.frame, st.session_state.reports, ('2026-10-01','2026-11-30'))
''')
    app.session_state.frame = frame
    app.session_state.reports = [report]
    app.run()
    assert not app.exception and not app.warning
    assert any('訂位仍保留' in c.value for c in app.caption)
