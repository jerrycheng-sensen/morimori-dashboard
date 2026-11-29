import copy
import unittest
from decimal import Decimal

from mori.owner_decision import solve_answers,joint_projects


def model(slope=2):
    return {'status':'estimated','k':100.,'slope':slope,'amplitudes':{'all':100.},'ranges':{'all':[10.,500.]}}


class OwnerDecisionTests(unittest.TestCase):
    def test_sweet_point_is_analytic_average_cpa_minimum_not_observed_edge(self):
        r=solve_answers(model(),60)
        self.assertAlmostEqual(r['sweet']['budget'],6000)
        self.assertAlmostEqual(r['sweet']['average_cpa'],2)
        self.assertFalse(r['sweet']['extrapolated'])

    def test_ceiling_solves_201_crossing_beyond_historical_range_and_flags_extrapolation(self):
        r=solve_answers(model(),60)
        self.assertAlmostEqual(r['ceiling']['marginal_cpa'],201,places=6)
        self.assertGreater(r['ceiling']['budget'],500*60)
        self.assertTrue(r['ceiling']['extrapolated'])
        self.assertLess(r['ceiling']['average_cpa'],201)

    def test_concave_curve_has_no_positive_interior_sweet_point(self):
        r=solve_answers(model(slope=1),60)
        self.assertIsNone(r['sweet'])
        self.assertIsNotNone(r['ceiling'])
        self.assertIn('不能',r['sweet_reason'])

    def test_ceiling_has_a_lower_cpa_than_the_next_higher_dose(self):
        from mori.owner_decision import metrics
        f=model();r=solve_answers(f,60)
        above=metrics(f,r['ceiling']['daily_cash']*1.01,60)
        self.assertGreater(above['marginal_cpa'],201)

    def test_all_platform_costs_and_all_verified_platform_bookings_without_mutation(self):
        p={'id':'a','ad_start':'2026-11-01','read_through':'2026-11-01','currency':'TWD','bookings_valid':False,
           'components':[{'platform':'meta','bookings_valid':True,'rows':[{'date':'2026-11-01','spend':'100','bookings':'10'}]},
                         {'platform':'google','bookings_valid':True,'rows':[{'date':'2026-11-01','spend':'200','bookings':'100'}]}]}
        before=copy.deepcopy(p);rows,reason=joint_projects([p],expected_platforms={'a':{'meta','google'}})
        self.assertIsNone(reason)
        self.assertEqual(Decimal(rows[0]['rows'][0]['spend']),Decimal('318.1500'))
        self.assertEqual(Decimal(rows[0]['rows'][0]['bookings']),110)
        self.assertEqual(p,before)

    def test_unverified_google_event_blocks_answers_instead_of_using_meta_only(self):
        p={'id':'a','currency':'TWD','components':[
            {'platform':'meta','bookings_valid':True,'rows':[]},
            {'platform':'google','bookings_valid':False,'rows':[]}]}
        rows,reason=joint_projects([p],expected_platforms={'a':{'meta','google'}})
        self.assertIsNone(rows)
        self.assertIn('歷史訂位事件',reason)

    def test_missing_google_cost_never_becomes_zero(self):
        p={'id':'a','components':[{'platform':'meta','rows':[]}]}
        rows,reason=joint_projects([p],expected_platforms={'a':{'meta','google'}})
        self.assertIsNone(rows)
        self.assertIn('成本當成零',reason)

    def test_unreliable_fit_does_not_fabricate_either_answer(self):
        r=solve_answers({'status':'unreliable','reason':'回測不通過'},60)
        self.assertIsNone(r['ceiling']);self.assertIsNone(r['sweet']);self.assertFalse(r['curve'])


if __name__=='__main__':unittest.main()
