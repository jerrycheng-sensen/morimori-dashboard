import copy
import math
import pytest
from mori.core import AppError
from mori.customer_mix import policy, ready, constrain, MixCurve, REFERENCE
from mori.festival_decision import settings_config, planning_config, response


def fits():
    return {k: {'status':'estimated','k':v,'slope':2.,'amplitudes':{'all':100.},'ranges':{'all':[2.,600.]}}
            for k,v in [('meta_retention',50.),('google_brand',100.),('growth',200.)]}


def calibrated(rates=None):
    return policy({'target_new_share':'.4','new_share_by_stream':rates or {'meta_retention':'.1','google_brand':'.3','growth':'.9'},
                   'calibration_kind':'assumption','calibration_source':'明確標示的合成測試資料',
                   'calibrated_at':'2026-12-28'})


def test_default_is_customer_result_target_not_budget_or_benchmark():
    p=policy(); assert p['target_new_share']=='0.3'
    assert p['reference']['new_share']=='0.3' and p['reference']['returning_share']=='0.7'
    assert '非王品目前實績' in p['reference']['scope']
    assert not ready(p) and p['new_share_by_stream']=={}
    assert settings_config({})['customer_mix']==p


@pytest.mark.parametrize('bad',['NaN','Infinity','-0.01','1.1',True])
def test_invalid_ratio_rejected(bad):
    with pytest.raises(AppError):policy({'target_new_share':bad})


def test_unknown_rates_block_recommendations_and_keep_reference_separate():
    old={'status':'estimated','efficiency':{'budget':123},'ceiling':{'budget':456},'scenarios':[{'budget':123}]}
    before=copy.deepcopy(old)
    a=constrain(old,fits(),60,{**planning_config(),'customer_mix':policy()})
    assert a['status']=='mix_needs_calibration' and a['efficiency'] is None and a['ceiling'] is None
    assert not a['curve'] and not a['scenarios']
    assert a['unconstrained_reference']['ceiling']['budget']==456 and old==before
    assert not ready(policy({'calibration_kind':'measured','new_share_by_stream':{k:'.4' for k in fits()}}))


def test_exact_outcome_ratio_and_cash_conservation_not_40_percent_budget():
    p=calibrated();f=fits();curve=MixCurve(f,60,planning_config(),p)
    domain=curve.domain();point=curve.point(90.,domain)
    assert point and point['new_share_estimate']==pytest.approx(.4,abs=1e-8)
    assert point['new_bookings_estimate']+point['returning_bookings_estimate']==pytest.approx(point['bookings'])
    assert sum(v['cash'] for v in point['allocations'].values())==pytest.approx(point['budget'])
    for k,v in point['allocations'].items():
        assert response(f[k],v['cash']/60)*60==pytest.approx(v['bookings'])
    # Targeting growth is mixed too; no binary new/old identity shortcut.
    assert point['allocations']['growth']['cash']/point['budget']!=pytest.approx(.4,abs=.02)


def test_solver_matches_dense_feasible_reference():
    p=calibrated();f=fits();curve=MixCurve(f,60,planning_config(),p)
    q=90.;got=curve.allocation(q)[0];dense=[]
    # .1*q1 + .3*q2 + .9*q3 = .4*90, q1+q2+q3=90.
    for i in range(10001):
        a=i/10000*90;b=(.5*q-.8*a)/.6;c=q-a-b
        if min(a,b,c)<0 or max(a,b,c)>=100:continue
        dense.append(sum(f[k]['k']*math.sqrt(v/(100-v)) if v else 0 for k,v in zip(f,(a,b,c))))
    assert got<=min(dense)+.01


def test_infeasible_result_target_is_not_a_zero_budget_recommendation():
    p=calibrated({k:'.8' for k in fits()})
    a=constrain({'status':'estimated'},fits(),60,{**planning_config(),'customer_mix':p})
    assert a['status']=='mix_infeasible' and a['ceiling'] is None


def test_solver_recalculates_marginal_ceiling_under_mix_constraint():
    p=calibrated();cfg={**planning_config(),'customer_mix':p}
    a=constrain({'status':'estimated'},fits(),60,cfg)
    assert a['status']=='estimated' and a['ceiling']
    assert a['ceiling']['marginal_cpa']==pytest.approx(201,rel=.001)
    for point in [a['efficiency'] or a['efficiency_reference'],a['ceiling'],*a['curve']]:
        assert point['new_share_estimate']==pytest.approx(.4,abs=1e-6)
        assert point['budget']<=2000000.01
        assert point['profit_estimate']==pytest.approx(point['bookings']*201)


def test_ui_has_clear_source_target_unknown_status_and_export():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_string('''
from unittest.mock import patch
from mori.festival_decision_ui import render
from mori.customer_mix import policy
answer={'status':'mix_needs_calibration','reason':'新舊客成本待校準','models':{},'efficiency':None,'ceiling':None,'curve':[],'scenarios':[]}
settings={'accounts':[],'projects':[],'project_groups':[{'id':'a','name':'合成測試檔期','category':'檔期'}]}
with patch('mori.festival_decision_ui.calculate',return_value=answer):
    render(settings,{'projects':[],'updated_at':'test','mature_through':'2026-12-24'},'all',lambda *a,**k:None)
''',default_timeout=30).run()
    assert not app.exception
    assert app.metric[0].value=='30%：70%' and app.metric[1].value=='30%：70%'
    assert any('非王品目前實績' in c.value for c in app.caption)
    assert any('待校準' in i.value for i in app.info)
    holder=app.session_state['festival_decision_export_deferred'][1]
    report=holder.data('CSV').decode('utf-8-sig')
    assert 'target_new_share' in report and '0.3' in report and 'customer_mix' in report
    assert 'new_share_by_stream' in report
