"""Financial invariants and evidence boundaries, using explicitly synthetic data."""
import copy
import json
import unittest
from datetime import date,timedelta
from decimal import Decimal
from unittest.mock import patch

from mori.core import AppError
from mori.investment_model import (unit_economics,factor,config,two_month_window,baseline_kind,
    baseline_reference,learned_mix,predict,observed_support,decision_curve,scenario_table,
    active_pace,policy_frontiers,investment_snapshot,json_safe,history_record,fit_portfolios)


def fitted(high=5000):
    return {'meta':{'status':'estimated','k':100.,'slope':1.,'amplitudes':{'all':100.},
                    'ranges':{'all':[10.,float(high)]},'checks':[{'normalized_rmse':.2}]},
            'google':{'status':'estimated','k':100.,'slope':1.,'amplitudes':{'all':100.},
                      'ranges':{'all':[10.,float(high)]},'checks':[{'normalized_rmse':.2}]}}


class InvestmentTests(unittest.TestCase):
    def test_fees_compound_and_current_financial_net_margin_is_not_subtracted_twice(self):
        e=unit_economics()
        self.assertEqual(e['expected_revenue'],Decimal('2512.50'))
        self.assertEqual(e['contribution_per_booking'],Decimal('201.0000'))
        self.assertEqual(e['cash_factors']['meta'],Decimal('1.0815'))
        self.assertEqual(e['cash_factors']['google'],Decimal('1.05'))
        self.assertFalse(e['valid_for_profit'])
        self.assertAlmostEqual(float(Decimal('201')/factor('meta',e['config'])),185.8529819694868)
        self.assertEqual(e['config']['margin_basis'],'after_ads')

    def test_taxes_can_be_separated_only_by_explicit_scenario_choice(self):
        c=config({'economic_cost_basis':'ex_vat'})
        self.assertEqual(factor('meta',c),Decimal('1.0815'))
        self.assertEqual(factor('meta',c,cash=False),Decimal('1.03'))

    def test_two_months_are_calendar_months_not_always_sixty_days(self):
        self.assertEqual(two_month_window('2026-11-29'),(date(2026,11,29),date(2027,1,28),61))
        self.assertEqual(two_month_window('2026-01-01')[2],59)
        self.assertEqual(two_month_window('2028-01-01')[2],60)

    def test_named_demand_capture_excludes_nonbrand_and_nonconversion(self):
        self.assertEqual(baseline_kind('meta',{'campaign_name':'轉換｜再行銷'}),'meta_retention')
        self.assertIsNone(baseline_kind('meta',{'campaign_name':'流量｜再行銷','campaign_objective':'OUTCOME_TRAFFIC'}))
        for name in ('品牌核心字','品牌＋高意圖字','品牌＋門店／地區字'):
            self.assertEqual(baseline_kind('google',{'campaign_name':name,'channel':'SEARCH'}),'google_brand')
        self.assertIsNone(baseline_kind('google',{'campaign_name':'品牌','channel':'PERFORMANCE_MAX'}))
        self.assertIsNone(baseline_kind('google',{'campaign_name':'燒肉推薦','channel':'SEARCH'}))

    def test_capture_reference_includes_zero_calendar_days_and_is_not_floor(self):
        p={'id':'a','name':'人工示例','ad_start':'2026-10-01','ad_end':'2026-10-14','read_through':'2026-10-14',
           'baseline_components':[{'kind':'meta_retention','rows':[{'date':'2026-10-01','spend':'1400'}]}]}
        r=baseline_reference([p],60,'2026-10-14')
        self.assertEqual(Decimal(r['meta']['media']),Decimal('6000'))
        self.assertEqual(r['google']['status'],'missing')
        self.assertIn('不是必投下限',r['meta']['basis'])

    def test_mix_is_weighted_by_actual_cost_not_average_of_campaign_percentages(self):
        projects=[{'currency':'TWD','components':[{'platform':'meta','kind':'曝光','spend':'90'},{'platform':'google','kind':'搜尋','spend':'10'}]},
                  {'currency':'TWD','components':[{'platform':'meta','kind':'曝光','spend':'100'},{'platform':'google','kind':'搜尋','spend':'900'}]}]
        r=learned_mix(projects)
        self.assertEqual(r['meta_share'],Decimal(190)/1100)
        self.assertNotEqual(r['meta_share'],Decimal('.5'))

    def test_after_ads_margin_never_generates_a_second_ad_cost_deduction(self):
        r=predict(20000,60,1,fitted())
        self.assertEqual(r['status'],'estimated')
        self.assertIsNone(r['scenario_profit'])
        self.assertIsNone(r['scenario_incremental_bookings'])
        self.assertIsNone(r['marginal_cpa'])

    def test_explicit_incrementality_and_overlap_scenarios_are_multiplicative(self):
        cfg={'margin_basis':'before_ads','incremental_fraction':'.5','dedup_fraction':'.8'}
        r=predict(20000,60,1,fitted(),cfg)
        self.assertAlmostEqual(r['scenario_incremental_bookings'],r['attributed_sum']*.4)
        self.assertAlmostEqual(r['scenario_profit'],r['attributed_sum']*.4*201-20000)
        self.assertLess(r['stress_profit'],r['scenario_profit'])

    def test_unobserved_spend_is_not_extrapolated(self):
        r=predict(1000000,60,1,fitted())
        self.assertEqual(r['status'],'outside_support')
        self.assertNotIn('scenario_profit',r)

    def test_missing_google_never_turns_into_zero_and_meta_remains_visible(self):
        f=fitted();f['google']={'status':'needs_review','reason':'歷史事件待核對'}
        rows=scenario_table(60,Decimal('.5'),f,budgets=[20000])
        self.assertEqual(rows[0]['status'],'unsupported')
        self.assertIn('meta',rows[0]['platforms'])
        self.assertNotIn('google',rows[0]['platforms'])
        self.assertIsNone(rows[0]['scenario_profit'])

    def test_management_required_bookings_are_not_mislabelled_financial_break_even(self):
        rows=scenario_table(60,None,{},budgets=[200000,400000,800000,1600000])
        self.assertEqual([int(r['management_required_bookings']) for r in rows],[996,1991,3981,7961])
        self.assertTrue(all(r['required_incremental_bookings'] is None for r in rows))
        self.assertEqual(rows[1]['additional_cash'],200000)
        self.assertEqual(rows[1]['management_required_extra'],'996')

    def test_profit_optimum_and_lowest_average_cpa_are_different(self):
        r=decision_curve(60,1,fitted(),{'margin_basis':'before_ads','incremental_fraction':'1','dedup_fraction':'1'})
        best=r['conditional_optimum'];lowest=min(r['points'],key=lambda p:p['cash']/p['attributed_sum'])
        self.assertGreater(best['cash'],lowest['cash'])
        self.assertFalse(r['optimum_at_boundary'])

    def test_management_candidate_operates_independently_of_financial_profit(self):
        r=policy_frontiers(60,fitted())['meta']
        self.assertEqual(r['status'],'observational_candidate')
        self.assertLessEqual(r['candidate']['marginal_cpa'],201)
        self.assertNotIn('profit',r['candidate'])

    def test_historical_upper_edge_is_not_declared_true_maximum(self):
        r=policy_frontiers(60,fitted(high=500))['meta']
        self.assertTrue(r['at_boundary'])
        self.assertFalse(r['ceiling_identified'])
        c=decision_curve(60,1,fitted(high=500),{'margin_basis':'before_ads','incremental_fraction':'1','dedup_fraction':'1'})
        self.assertEqual(c['ceiling_status'],'beyond_observed_range')
        self.assertIsNone(c['profit_ceiling'])

    def test_closed_flights_have_no_future_daily_budget(self):
        p={'id':'a','ad_start':'2026-10-01','ad_end':'2026-11-18'}
        r=active_pace([p],'2026-11-29',1,fitted())
        self.assertEqual(r[0]['daily_cash'],0)
        self.assertEqual(r[0]['remaining_days'],0)

    def test_invalid_percentages_types_and_shares_are_rejected(self):
        for bad in ({'cancel_rate':'1.1'},{'margin':'NaN'},{'party_size':'0'},'bad'):
            with self.assertRaises(AppError):config(bad)
        with self.assertRaises(AppError):observed_support(60,Decimal('1.1'),fitted())

    def test_api_snapshots_can_encode_decimal_economics_without_leaking_raw_data_to_history(self):
        r={'config':config(),'through':'2026-11-25','profit_status':'not_identified','models':fitted(),
           'curve':{'support':None,'conditional_optimum':None},'policy_frontiers':policy_frontiers(60,fitted())}
        record=history_record(r,'2026-11-29T09:00:00+08:00')
        json.dumps(json_safe(record))
        self.assertNotIn('bookings',record)
        self.assertIn('policy_candidates',record)

    def test_zero_direct_bookings_in_upper_funnel_does_not_block_whole_portfolio(self):
        start=date(2026,9,1);components=[]
        for kind,weight in [('曝光',.2),('流量',.05),('互動',.05),('轉換／新客',.25),('轉換／再行銷',.45)]:
            rows=[{'date':str(start+timedelta(days=i)),'spend':str((100+i*10)*weight),
                   'bookings':'10' if kind=='轉換／新客' else '0'} for i in range(35)]
            components.append({'platform':'meta','kind':kind,'spend':str(sum(Decimal(r['spend']) for r in rows)),
                               'bookings':'350' if kind=='轉換／新客' else '0','bookings_valid':True,'rows':rows})
        p={'id':'a','name':'人工示例','currency':'TWD','ad_start':'2026-09-01','ad_end':'2026-10-05','read_through':'2026-10-05',
           'components':components}
        fake={'individual':{},'aggregate':{'fit':fitted()['meta'],'included_ids':['a']}}
        with patch('mori.festival_model.build_models',return_value=fake) as build:
            r=fit_portfolios([p],'2026-10-05',{'allocation_mode':'specified'})
        self.assertEqual(r['models']['meta']['status'],'estimated')
        passed=build.call_args.args[0]
        self.assertEqual(len(passed),1)
        self.assertEqual(Decimal(passed[0]['rows'][0]['spend']),100)
        self.assertEqual(Decimal(passed[0]['rows'][0]['bookings']),10)


if __name__=='__main__': unittest.main()
