from decimal import Decimal
from period_fixtures import with_period_audit

import pandas as pd
import pytest

from mori.overview_data import divide, metrics
from mori.overview_tables import performance_rows
from mori.overview_presenter import allocation, kpi, effect_card


@pytest.mark.parametrize('denominator', [1200, 1200.0, Decimal('1200')])
def test_real_api_reach_can_divide_decimal_cash(denominator):
    assert divide(Decimal('400'), denominator) == Decimal(1) / 3


@pytest.mark.parametrize('denominator', [None, 0, float('nan'), float('inf'), pd.NA])
def test_missing_and_nonfinite_reach_does_not_crash_or_claim_zero_cpa(denominator):
    assert divide(Decimal('400'), denominator) is None


def test_awareness_table_and_excel_basis_accept_float_reach_from_provider():
    rows = [dict(account_key='m', platform='meta', date='2026-10-01', campaign_id='1', campaign_name='曝光',
             campaign_objective='OUTCOME_AWARENESS', optimization_goal='REACH', currency='TWD', channel='META',
             ad_id='3', adset_id='2', spend=400.0, impressions=3000.0, clicks=30.0, conversions=4.0)]
    frame = pd.DataFrame(rows)
    reports = [{'account_key':'m','rows':rows,'reach_metrics':[dict(scope='campaign',campaign_id='1',
                since='2026-10-01',until='2026-10-01',reach=1200.0)]}]
    reports=[with_period_audit(r,('2026-10-01','2026-10-01')) for r in reports]
    output = performance_rows(frame,reports,('2026-10-01','2026-10-01'))
    assert output[0]['成果'] == 1200.0 and output[0]['每次成果成本'] == Decimal(1)/3


def test_visual_values_are_escaped_and_budget_percent_has_a_unit():
    card = kpi('<unsafe>',Decimal('100.65'),'note',suffix='%')
    assert '&lt;unsafe&gt;' in card and '100.65%' in card
    panel = allocation(Decimal('100'),Decimal('200'),budget=Decimal('250'),spend=Decimal('300'),period_complete=True)
    assert '120%' in panel and 'width:100%' in panel and '超出' in panel
    missing = kpi('訂位',None,'未取得')
    assert 'None' not in missing and 'NaN' not in missing and '—' in missing


def test_optional_metric_omission_is_zero_only_on_successful_meta_overview_query():
    from mori.providers import MetaProvider
    p=MetaProvider({'META_ACCESS_TOKEN':'x'})
    def get(path, params):
        if path=='act_99': return {'currency':'TWD','name':'fixture'}
        return {'data':[{'date_start':'2026-10-01','campaign_id':'1','ad_id':'3','spend':'100',
            'inline_link_clicks':'10','outbound_clicks':[{'action_type':'outbound_click','value':'8'}]}]}
    p._get=get
    report=p._fetch({'account_id':'99','key':'m','name':'m','platform':'meta','meta_action_type':'purchase'},
                    '2026-10-01','2026-10-01',budget=False,overview=True)
    row=report['rows'][0]
    assert row['outbound_clicks']==8 and row['landing_views']==0 and row['video_thruplays']==0
    assert metrics(pd.DataFrame([row]))['outbound_clicks']==8
