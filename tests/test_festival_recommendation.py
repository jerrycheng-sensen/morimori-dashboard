"""A budget policy may use failed-fit history as a benchmark, never a valid fit."""
from copy import deepcopy
from decimal import Decimal
import pytest
from mori.festival_recommendation import brief
from mori.festival_decision import planning_config


def project(identifier, end, cash):
    return {'id':identifier,'name':identifier,'ad_start':'2026-11-01','ad_end':end,
        'read_through':end,'observed_through':'2026-12-30','currency':'TWD','bookings_valid':True,
        'components':[{'platform':'meta','spend':cash,'bookings_valid':True,
            'rows':[{'date':'2026-11-01','spend':cash,'bookings':'100'}]}]}


def answer():
    return {'fit':{'status':'estimated','k':100,'slope':1,'amplitudes':{'all':100},'ranges':{'all':[10,300]}},
        'validation_start':{'budget':10000},'ceiling':{'budget':50000},'training_ids':['a'],
        'diagnostics':[{'id':'a','status':'estimated'},{'id':'b','status':'unreliable'}]}


def test_both_flights_support_anchor_without_promoting_failed_curve():
    ps=[project('a','2026-11-10','1000.123456'),project('b','2026-11-30','3000.654321')]
    original=deepcopy(ps)
    out=brief(answer(),ps,'2026-12-26',60,planning_config())
    expected=(Decimal('1000.123456')+Decimal('3000.654321'))*Decimal('1.0815')/40*60
    assert out['historical_anchor']==pytest.approx(float(expected))
    assert out['priority_budget_band']==[pytest.approx(float(expected)),10000]
    assert out['anchor_project_ids']==['a','b'] and out['mix_validated'] is False
    assert out['historical_rows'][1]['curve_included'] is False
    assert out['historical_rows'][1]['curve_status']=='unreliable'
    assert Decimal(out['historical_rows'][0]['cash'])==Decimal('1000.123456')*Decimal('1.0815')
    assert out['historical_intensity_limit']['budget']==18000
    assert ps==original


def test_unmatured_and_post_flight_paid_ads_do_not_enter_complete_anchor():
    a=project('a','2026-11-30','1000')
    a['components'][0]['rows'].append({'date':'2026-12-01','spend':'10','bookings':'1'})
    b=project('b','2026-12-31','3000')
    out=brief(answer(),[a,b],'2026-12-26',60,planning_config())
    assert out['historical_anchor'] is None and out['priority_budget_band'] is None
    assert all(not r['eligible_for_anchor'] for r in out['historical_rows'])


def test_historical_anchor_above_guardrail_is_not_silently_sorted_into_sweet_band():
    a=project('a','2026-11-01','100000')
    out=brief(answer(),[a],'2026-12-26',60,planning_config())
    assert out['priority_budget_band'] is None and out['status']=='no_supported_band'


def test_no_fit_or_missing_costs_never_invent_an_optimum():
    out=brief({'training_ids':[]},[], '2026-12-26',60,planning_config())
    assert out['priority_budget_band'] is None and out['initial_budget'] is None
