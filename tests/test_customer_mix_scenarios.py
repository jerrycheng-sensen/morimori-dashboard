"""Result ratios must change costs, preserve unknowns and never forge a ceiling."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import pytest
from mori.core import AppError
from mori.customer_mix_scenarios import parse_export, summarize, cost_cases, compare, display_totals
from mori.festival_decision import planning_config
from mori.festival_plans import make_record, reconcile


def fixture():
    text = ('分析報告開始,分析報告結束,廣告組合名稱,受眾族群,購買次數,花費金額 (TWD),成果\n'
            '2026-11-01,2026-12-29,matched,existing,20,400,999\n'
            '2026-11-01,2026-12-29,matched,prospecting,10,500,9\n'
            '2026-11-01,2026-12-29,matched,unknown,,5,\n'
            '2026-11-01,2026-12-29,opening,existing,500,1,500\n')
    evidence = parse_export(text, {'matched':{'cohort':'thanksgiving','region':'桃園','adset_id':'123'}}, 'file', 'imported')
    inputs = {'growth':{'status':'observed','since':'2026-11-03','until':'2026-12-27','rows':[
        {'stage':'awareness','spend':'300','purchases':'0'},
        {'stage':'traffic','spend':'200','purchases':'5'},
        {'stage':'direct_conversion','spend':'500','purchases':'10'},
        {'stage':'mixed_retargeting','spend':'99999','purchases':'99999'}]}}
    return evidence, inputs


def test_export_purchase_column_exact_cohort_mapping_and_unknown_preservation():
    e, _ = fixture()
    rows = summarize(e, planning_config())
    old, new, unknown = rows
    assert old['known_purchases'] == 20
    assert new['known_purchases'] == 10  # Results=9 is not purchases
    assert old['cash_cpa'] == Decimal('21.6300')
    assert new['cash_cpa'] == Decimal('54.0750')
    assert unknown['missing_purchase_rows'] == 1 and unknown['cash_cpa'] is None
    assert e['excluded_rows'] == 1 and e['since'] == '2026-11-01'
    assert 'scope' in e and e['mapping_basis'] == 'unique_catalog_name_match'


def test_sources_remain_distinct_and_full_funnel_includes_upper_cost_not_remarketing():
    e, inputs = fixture(); original = deepcopy(inputs)
    cases = cost_cases(e, inputs, planning_config())
    assert [c['id'] for c in cases] == ['segmented_proxy','funnel_burden']
    assert Decimal(cases[1]['new_cpa']) == Decimal('108.1500')
    assert cases[1]['source_since'] == '2026-11-03'
    assert cases[1]['returning_since'] == '2026-11-01'
    assert all(c['google_calibrated'] is False and c['measured_new_cac'] is False for c in cases)
    assert inputs == original
    assert cost_cases({}, inputs, planning_config()) == []
    inputs['growth']['status'] = 'unavailable'
    assert len(cost_cases(e, inputs, planning_config())) == 1


def test_three_result_ratios_fixed_goals_change_budget_and_cost_weighting():
    e, inputs = fixture(); cfg = planning_config()
    case = cost_cases(e, inputs, cfg)[0]
    out = compare(case, 'bookings', '1000', cfg, '0.4')
    assert [r['target_new_share'] for r in out['rows']] == ['0.3','0.4','0.5']
    assert [r['selected'] for r in out['rows']] == [False,True,False]
    amounts = []
    for r in out['rows']:
        n,o = Decimal(r['new_bookings']),Decimal(r['returning_bookings'])
        assert n+o == Decimal(r['bookings']) == 1000
        assert Decimal(r['budget']) == Decimal(r['new_cash'])+Decimal(r['returning_cash'])
        assert Decimal(r['budget']) == n*Decimal(case['new_cpa'])+o*Decimal(case['returning_cpa'])
        assert Decimal(r['new_budget_share']) != Decimal(r['target_new_share'])
        assert Decimal(r['profit_estimate']) == 201000  # after-ad margin, no second ad deduction
        assert r['mix_validated'] is False and r['marginal_cpa'] is None
        amounts.append(Decimal(r['budget']))
    assert amounts == sorted(amounts) and len(set(amounts)) == 3


def test_fixed_budget_reduces_volume_as_new_share_increases_and_preserves_money():
    e, inputs = fixture(); cfg = planning_config()
    out = compare(cost_cases(e, inputs, cfg)[1], 'budget', '200000.1234', cfg)
    volumes = [Decimal(r['bookings']) for r in out['rows']]
    assert volumes == sorted(volumes, reverse=True)
    for r in out['rows']:
        assert abs(Decimal(r['budget'])-Decimal('200000.1234')) < Decimal('.000000001')
        assert abs(Decimal(r['new_bookings'])/Decimal(r['bookings'])-Decimal(r['target_new_share'])) < Decimal('1e-20')
    for bad in ('0','-1','NaN','Infinity'):
        with pytest.raises(AppError): compare(out['cost_case'], 'budget', bad, cfg)


def test_saved_scenario_keeps_original_assumptions_and_cannot_match_global_actuals():
    e, inputs = fixture(); cfg = planning_config()
    out = compare(cost_cases(e, inputs, cfg)[0], 'bookings', 1000, cfg)
    selected = out['rows'][0]
    point = {**selected,'planning_basis':'fixed_cost_sensitivity','scenario_details':out,'revenue':'2512500'}
    record = make_record(point, 'scenario', cfg, date(2027,1,1),date(2027,3,1),['x'],'old','x')
    assert record['scenario_details']['cost_case']['basis'] == out['cost_case']['basis']
    assert record['forecast']['mix_validated'] is False
    assert '同範圍分群' in reconcile(record, [], '2027-04-01')['對帳狀態']


def test_duplicate_export_cells_fail_and_missing_existing_never_make_zero_cpa():
    e, inputs = fixture()
    e['rows'][0]['purchases'] = None
    assert cost_cases(e, inputs, planning_config()) == []
    text = '分析報告開始,分析報告結束,廣告組合名稱,受眾族群,購買次數,花費金額 (TWD)\n'
    text += '2026-11-01,2026-11-30,a,existing,1,2\n'*2
    with pytest.raises(AppError, match='重複'):
        parse_export(text, {'a':{'cohort':'x','region':'x','adset_id':'1'}}, 'f','now')


def test_integer_display_conserves_totals_and_finance_scope_is_not_extended():
    e, inputs = fixture();cfg = planning_config()
    case = cost_cases(e,inputs,cfg)[1]
    for row in compare(case,'bookings','1000.4',cfg)['rows']:
        d = display_totals(row)
        assert d['new_cash']+d['returning_cash'] == d['budget']
        assert d['new_bookings']+d['returning_bookings'] == d['bookings']
    for row in compare(case,'budget','2000001',cfg)['rows']:
        assert row['finance_in_scope'] is False and row['profit_estimate'] is None


def test_page_switches_cost_cases_and_modes_without_any_network():
    from streamlit.testing.v1 import AppTest
    e, inputs = fixture();inputs['customer_segments'] = e
    app = '''
import streamlit as st
from datetime import date
from mori.customer_mix_scenarios_ui import render_scenarios
from mori.festival_decision import planning_config
answer={'customer_mix':{'target_new_share':'0.4'},'decision_brief':{'historical_anchor':200000}}
out=render_scenarios(answer,planning_config(),st.session_state.inputs,{},lambda *a,**kw:None,None,date(2027,1,1),date(2027,3,1),{})
st.session_state.result=out
'''
    at = AppTest.from_string(app,default_timeout=20)
    at.session_state.inputs = inputs
    at.run()
    assert not at.exception and at.session_state.result['cost_case']['id'] == 'funnel_burden'
    at.selectbox[0].set_value('segmented_proxy').run()
    assert at.session_state.result['cost_case']['id'] == 'segmented_proxy'
    at.radio[0].set_value('bookings').run()
    assert not at.exception and at.session_state.result['mode'] == 'bookings'
    budgets = [Decimal(r['budget']) for r in at.session_state.result['rows']]
    assert len(set(budgets)) == 3


def test_missing_historical_anchor_never_becomes_a_1000_dollar_budget():
    from streamlit.testing.v1 import AppTest
    e,inputs=fixture();inputs['customer_segments']=e
    app='''
import streamlit as st
from datetime import date
from mori.customer_mix_scenarios_ui import render_scenarios
from mori.festival_decision import planning_config
out=render_scenarios({'customer_mix':{'target_new_share':'0.3'}},planning_config(),st.session_state.inputs,{},lambda *a,**kw:None,None,date(2027,1,1),date(2027,3,1),{})
st.session_state.result=out
'''
    at=AppTest.from_string(app,default_timeout=20);at.session_state.inputs=inputs;at.run()
    assert not at.exception and at.session_state.result is None
    assert at.number_input[0].value is None
    at.radio[0].set_value('bookings').run()
    assert at.number_input[0].value==1000 and at.session_state.result['mode']=='bookings'
    at.radio[0].set_value('budget').run()
    assert at.number_input[0].value is None and at.session_state.result is None
