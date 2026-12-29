"""Regression contracts: mixed history, formal flight and honest result targets."""
import copy
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from mori.core import TAIPEI
from mori.customer_mix import policy
from mori.festival_model import collect_projects, hill
from mori.festival_planning import plan, capture_targets
from mori.festival_decision import planning_config
from mori.festival_plans import make_record
from mori.owner_decision import joint_projects


def flights():
    projects=[]
    for j in range(2):
        rows=[]
        for i in range(64):
            spend=50+(i*17%63)*15
            q=(100+j*20)*hill(spend,350,2)
            rows.append({'date':str(date(2026,6,1)+timedelta(days=i)), 'spend':str(spend), 'bookings':str(q)})
        projects.append({'id':str(j),'name':'測試檔期'+str(j),'category':'檔期', 'currency':'TWD',
            'ad_start':rows[0]['date'],'ad_end':rows[-1]['date'],'read_through':rows[-1]['date'],
            'components':[{'platform':'meta','rows':rows,'bookings_valid':True}], 'rows':rows})
    return projects


def test_mixed_history_produces_references_without_fake_identity_or_spend_split():
    cfg=planning_config({'customer_mix':policy(), 'meta_fee':'0','vat':'0'})
    result=plan(flights(),'2026-09-01',60,cfg)
    assert result['status']=='estimated'
    assert result['planning_basis']=='mixed_history_reference' and result['mix_validated'] is False
    assert result['training_ids']==['0','1']
    for point in [result['efficiency'] or result['efficiency_reference'], result['ceiling']]:
        assert point and point['budget']>0
        assert point['target_new_groups']==pytest.approx(point['bookings']*.3)
        assert point['target_returning_groups']==pytest.approx(point['bookings']*.7)
        assert point['new_bookings_estimate'] is None and point['new_share_estimate'] is None
        assert point['allocations']=={}
        assert point['profit_estimate']==pytest.approx(point['bookings']*201)


def test_target_change_does_not_pretend_to_change_unidentified_costs():
    cfg=planning_config({'customer_mix':policy({'target_new_share':'.3'})})
    first=plan(flights(),'2026-09-01',60,cfg)
    second=plan(flights(),'2026-09-01',60,{**cfg,'customer_mix':policy({'target_new_share':'.4'})})
    assert first['ceiling']['budget']==second['ceiling']['budget']
    assert first['ceiling']['target_new_groups']!=second['ceiling']['target_new_groups']
    assert first['ceiling']['new_bookings_estimate'] is None


@pytest.mark.parametrize('q',[0,1.5,17805.113,17805.9])
def test_integer_targets_add_to_displayed_total_without_rewriting_forecast(q):
    from mori.festival_planning import display_groups
    p={'bookings':q,'target_new_groups':q*.3,'target_returning_groups':q*.7}
    before=copy.deepcopy(p)
    total,new,old=display_groups(p)
    assert new+old==total and p==before


def test_streaming_google_error_envelope_is_safe_and_useful():
    from mori.providers import request_json
    class Response:
        ok=False;status_code=400
        def json(self):return [{'error':{'message':'PRIVATE_TOKEN secret query names',
            'details':[{'errors':[{'message':'PRIVATE_TOKEN', 'errorCode':{'queryError':'PROHIBITED_SEGMENT_IN_SELECT_OR_WHERE_CLAUSE'}}]}]}}]
    class Session:
        def request(self,*a,**kw):return Response()
    with pytest.raises(Exception) as exc:
        request_json(Session(),'POST','https://googleads.googleapis.com/v26/customers/123/googleAds:searchStream')
    assert 'PROHIBITED_SEGMENT' in str(exc.value) and 'PRIVATE_TOKEN' not in str(exc.value) and '123' not in str(exc.value)


def test_fully_explicit_mix_uses_constrained_solver(monkeypatch):
    called=[]
    def strict(*args):called.append(args);return {'status':'not_feasible'}
    monkeypatch.setattr('mori.festival_planning.analyze',strict)
    cfg={'customer_mix':policy({'new_share_by_stream':{'meta_retention':'.1','google_brand':'.4','growth':'.8'},
        'calibration_kind':'assumption','calibration_source':'測試情境','calibrated_at':'2026-12-29'})}
    assert plan(flights(),'2026-09-01',60,cfg)['planning_basis']=='calibrated_mix'
    assert called


def test_missing_data_never_becomes_a_zero_cost_or_synthetic_budget():
    result=plan([], '2026-12-29',60)
    assert result['status']!='estimated' and result['ceiling'] is None
    assert result['efficiency_reference'] is None


def test_forecast_retains_reference_basis_and_goal_as_separate_fields():
    cfg=planning_config({'customer_mix':policy()})
    point=plan(flights(),'2026-09-01',60,cfg)['ceiling']
    record=make_record(point,'參考',cfg,date(2027,1,1),date(2027,3,1),['0','1'],'2026-12-29')
    assert record['forecast']['planning_basis']=='mixed_history_reference'
    assert record['forecast']['mix_validated'] is False
    assert record['forecast']['target_new_groups'] is not None
    assert record['forecast']['new_bookings_estimate'] is None


def test_meta_80_percent_capture_is_a_goal_not_overall_ceiling():
    source={'meta':{'status':'ready','currency':'TWD','audience_lower':'255100','audience_upper':'300100',
                   'frequency_per_day':'.1','cpm':'100'}}
    rows=capture_targets(source,60,planning_config({'vat':'0','meta_fee':'0'}))
    meta=next(r for r in rows if r['stream']=='meta_retention')
    assert meta['target']==.8
    assert meta['lower_cash']==pytest.approx(255100*.8*6*100/1000)
    assert next(r for r in rows if r['stream']=='google_brand')['lower_cash'] is None


def test_delivery_stop_does_not_clip_formal_flight_and_tail_is_not_trained():
    from test_festival_model import settings, Provider, report
    s=settings()
    for g in s['project_groups']:
        g['reporting']={'mode':'rolling','flight_start':'2026-10-01','flight_end':'2026-11-30'}
    class LateProvider(Provider):
        def fetch_model(self,a,start,end):
            out=super().fetch_model(a,start,end)
            for row in copy.deepcopy(out['rows']):
                row['date']='2026-11-25';row['spend_raw']='0';row['spend']=0
                row['conversion_raw']='26';out['rows'].append(row)
            for row in copy.deepcopy(report()['rows']):
                row['date']='2026-12-02';row['spend_raw']='0';row['spend']=0
                row['conversion_raw']='7';out['rows'].append(row)
            return out
    p=LateProvider()
    projects=collect_projects(s,lambda _:p,datetime(2026,12,5,tzinfo=TAIPEI))
    assert p.calls==[(date(2026,10,1),date(2026,12,5))]
    for x in projects:
        assert x['delivery_end']=='2026-11-18' and x['ad_end']=='2026-11-30'
        assert x['read_through']=='2026-11-30' and x['observed_through']=='2026-12-05'
        assert Decimal(x['training_bookings'])==Decimal('28.5')
        assert Decimal(x['bookings'])==Decimal('35.5')
        assert x['observation_tail_bookings']=='7'
    joint,error=joint_projects(projects,planning_config())
    assert error is None
    assert all(r['date']<='2026-11-30' for x in joint for r in x['rows'])
    assert sum(Decimal(r['bookings']) for r in joint[0]['rows'])==Decimal('28.5')


def test_efficiency_outside_support_is_reference_and_finance_scope_is_not_optimum(monkeypatch):
    def fake(*args):
        return {'status':'estimated','fit':{'status':'estimated','k':1,'slope':1,'amplitudes':{'all':100},
            'ranges':{'all':[10,20]},'eligible_ids':['0']},'sweet':{'budget':1,'extrapolated':True},
            'ceiling':{'budget':3000000},'curve':[]}
    monkeypatch.setattr('mori.festival_planning.owner_answers',fake)
    result=plan(flights(),'2026-09-01',60)
    assert result['efficiency'] is None and result['efficiency_reference']['budget']==600
    assert result['ceiling'] is None and '200' in result['ceiling_reason']


def test_reference_ui_exports_targets_without_estimating_customer_identity():
    from streamlit.testing.v1 import AppTest
    from mori.festival_decision import settings_config
    settings={'accounts':[], 'projects':[], 'project_groups':[]}
    cfg=settings_config(settings)
    result=plan(flights(),'2026-09-01',60,cfg)
    app=AppTest.from_string('''
import streamlit as st
from mori.festival_planning_ui import render_mixed
from datetime import date
render_mixed(st.session_state.answer,st.session_state.cfg,date(2027,1,1),date(2027,3,1),[],{'updated_at':'test'},st.session_state.settings,None)
''', default_timeout=30)
    app.session_state['answer']=result
    app.session_state['cfg']=cfg
    app.session_state['settings']=settings
    app.run()
    assert not app.exception
    assert any('尚未證明' in x.value for x in app.caption)
    assert any('效率驗證起點' in x.value for x in app.markdown)
    report=app.session_state['festival_decision_export_deferred'][1].data('CSV').decode('utf-8-sig')
    assert 'mixed_history_reference' in report and 'target_new_groups' in report
    assert 'mix_validated' in report
    assert 'marginal_tiers' in report and 'target_marginal_cpa' in report
    assert 'management_recommendation' in report and 'historical_budget_benchmarks' in report
    app.run()
    assert not app.exception


def test_marginal_tiers_conserve_targets_and_are_not_a_claim_of_optimality():
    from mori.festival_decision import decision_items
    from mori.festival_planning import display_groups
    result=plan(flights(),'2026-09-01',60)
    assert [t['target_marginal_cpa'] for t in result['milestones']]==[50,100,150,201]
    points=[t['point'] for t in result['milestones']]
    assert all(points)
    assert [p['budget'] for p in points]==sorted(p['budget'] for p in points)
    assert result['validation_start']==points[0]
    assert decision_items(result)[0][0]=='validation_start'
    assert decision_items(result)[-1][1]=='加碼上限情境'
    for tier,p in zip(result['milestones'],points):
        assert p['marginal_cpa']==pytest.approx(tier['target_marginal_cpa'])
        assert p['efficiency_scope']=='management_validation_tier' and p['mix_validated'] is False
        total,new,old=display_groups(p)
        assert new+old==total
    assert result['ceiling']['budget']==pytest.approx(points[-1]['budget'])
    assert points[1]['interval_additional_cpa']==pytest.approx(points[1]['additional_cash']/points[1]['additional_bookings'])
    doubled=plan(flights(),'2026-09-01',120)
    assert doubled['validation_start']['budget']==pytest.approx(2*points[0]['budget'])


def test_unreachable_tier_stays_missing_and_over_scope_is_not_replaced(monkeypatch):
    def fake(*args):
        return {'status':'estimated','fit':{'status':'estimated','k':10000,'slope':1,'amplitudes':{'all':1},
            'ranges':{'all':[10,20]},'eligible_ids':['0']},'sweet':None,'ceiling':None,'curve':[]}
    monkeypatch.setattr('mori.festival_planning.owner_answers',fake)
    result=plan(flights(),'2026-09-01',60)
    assert result['validation_start'] is None and all(t['point'] is None for t in result['milestones'])
