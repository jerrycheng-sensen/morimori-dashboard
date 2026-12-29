from datetime import date,timedelta
from decimal import Decimal
import copy
import pytest
from mori.core import AppError
from mori.search_demand import estimate,project,collect,reference_month


def row():
    # User screenshot used only as an isolated formula example, never production data.
    return {'campaign':{'id':'1','name':'合成驗證｜品牌核心字'},'segments':{'adNetworkType':'SEARCH'},'metrics':{
        'costMicros':'13597640000','impressions':'14386','clicks':'2566',
        'searchImpressionShare':.8282,'searchBudgetLostImpressionShare':.1107,'searchRankLostImpressionShare':.0611}}


def test_budget_recovery_is_not_full_eligibility_and_does_not_estimate_people():
    r=estimate(row(),'2026-11-01','2026-11-30',30)
    assert Decimal(r['budget_recovery_share'])==Decimal('.9389')
    assert float(r['budget_recovery_cost'])==pytest.approx(15415.14633663366)
    assert float(r['full_eligibility_cost'])==pytest.approx(16418.304757305)
    assert float(r['eligible_impressions_estimate'])==pytest.approx(17370.20043467761)
    assert float(r['budget_recovery_clicks'])==pytest.approx(2908.980198019802)
    assert r['unique_people'] is None
    assert Decimal(r['budget_recovery_cost'])!=Decimal('13597.64')/(1-Decimal('.1107'))
    assert Decimal(project(r,60)['budget_recovery_cost'])==Decimal(r['budget_recovery_cost'])*2


@pytest.mark.parametrize('field,value',[
    ('searchImpressionShare',.0999),('searchBudgetLostImpressionShare',.9001),
    ('searchRankLostImpressionShare',.9001),('searchImpressionShare',None),
    ('searchBudgetLostImpressionShare','NaN'),('searchRankLostImpressionShare',-.1),
    ('searchImpressionShare',.7),('costMicros','12.5'),('clicks',0)])
def test_bad_missing_or_censored_metrics_never_become_precise_forecasts(field,value):
    raw=row();raw['metrics'][field]=value
    with pytest.raises(AppError):estimate(raw,'2026-11-01','2026-11-30',30)


def test_partial_observation_is_not_filled_as_full_month_or_scaled_to_60_days():
    r=estimate(row(),'2026-11-01','2026-11-30',18)
    assert r['projection_ready'] is False
    p=project(r,60)
    assert p['status']=='partial_coverage' and 'budget_recovery_cost' not in p


def test_independently_serialized_double_shares_do_not_reject_real_100_percent():
    raw=row();raw['metrics'].update(searchImpressionShare='0.7486187845303868',
        searchBudgetLostImpressionShare='0.2513812154696133',searchRankLostImpressionShare='0')
    s=estimate(raw,'2026-11-01','2026-11-30',30)
    assert s['budget_recovery_share']=='1'
    assert s['budget_recovery_cost']==s['full_eligibility_cost']
    raw['metrics']['searchBudgetLostImpressionShare']='0.2514'
    with pytest.raises(AppError):estimate(raw,'2026-11-01','2026-11-30',30)


def test_last_complete_month_honors_calendar_and_year_boundary():
    assert reference_month(date(2026,12,28))==(date(2026,11,1),date(2026,11,30))
    assert reference_month(date(2027,1,1))==(date(2026,12,1),date(2026,12,31))


class Provider:
    def __init__(self):self.calls=[];self.mode='valid'
    def query(self,account,sql):
        self.calls.append(sql)
        if 'FROM customer' in sql:return [{'customer':{'currencyCode':'TWD','timeZone':'Asia/Taipei'}}]
        if 'FROM ad_group_criterion' in sql:
            return [{'campaign':{'id':'1'},'adGroupCriterion':{'keyword':{'text':'燒肉推薦' if self.mode=='generic' else '森森燒肉'}}}]
        if 'campaign.advertising_channel_type FROM' in sql:
            return [{'campaign':{'id':'1','advertisingChannelType':'PERFORMANCE_MAX' if self.mode=='pmax' else 'SEARCH'}}]
        if 'segments.date,' in sql:
            out=[];raw=row()['metrics'];n=30
            for i in range(n):
                day=str(date(2026,11,1)+timedelta(days=i));m={}
                for key in ('impressions','clicks','costMicros'):
                    total=int(raw[key]);m[key]=str(total//n+(total%n if i==0 else 0))
                out.append({'campaign':{'id':'1'},'segments':{'date':day,'adNetworkType':'SEARCH'},'metrics':m})
            if self.mode=='duplicate':out.append(out[0])
            if self.mode=='mismatch':out[0]['metrics']['clicks']='1'
            return out
        return [row()]


def test_collection_uses_period_api_share_and_identical_search_only_costs():
    p=Provider();r=collect(p,{'account_id':'123'},['1'],date(2026,11,1),date(2026,11,30))
    assert r['status']=='scenario_only' and r['constraint_eligible'] is False
    assert len(r['scenarios'])==1 and r['scenarios'][0]['projection_ready']
    share=[q for q in p.calls if 'metrics.search_impression_share' in q]
    assert len(share)==1 and 'segments.date,' not in share[0]
    assert "segments.ad_network_type = 'SEARCH'" in share[0]
    for sql in p.calls:
        if 'segments.ad_network_type' in sql.split(' WHERE ')[-1]:
            assert 'segments.ad_network_type' in sql.split(' FROM ')[0]
    assert not any('conversions' in q for q in p.calls)
    from mori.retention_capacity import capacity_projection
    projection=capacity_projection({'google':r},60)
    assert projection['upper'] is None
    assert projection['platforms']['google']['status']=='scenario_only'
    assert projection['platforms']['google']['source']['scenarios']


@pytest.mark.parametrize('mode',['generic','pmax','duplicate','mismatch'])
def test_scope_and_reconciliation_failures_stop_partial_total(mode):
    p=Provider();p.mode=mode
    with pytest.raises(AppError):collect(p,{'account_id':'123'},['1'],'2026-11-01','2026-11-30')


def test_new_source_does_not_become_a_hard_constraint(monkeypatch):
    from mori.festival_decision import capacity_constraints,planning_config
    s=collect(Provider(),{'account_id':'123'},['1'],'2026-11-01','2026-11-30')
    limits,rows=capacity_constraints({'google':s},60,planning_config())
    assert 'google_brand' not in limits
    assert rows[1]['search_scenarios'] and rows[1]['status']=='scenario_only'


def test_failed_request_reports_stage_without_reclassifying_as_zero():
    class Failing(Provider):
        def query(self,account,sql):
            if 'metrics.search_impression_share' in sql:raise AppError('safe enum')
            return super().query(account,sql)
    with pytest.raises(AppError,match='整段曝光流失.*safe enum'):
        collect(Failing(),{'account_id':'123'},['1'],'2026-11-01','2026-11-30')


@pytest.mark.parametrize('network',[None,'SEARCH_PARTNERS'])
def test_network_provenance_is_required_on_period_and_daily_rows(network):
    class BadNetwork(Provider):
        def query(self,account,sql):
            data=super().query(account,sql)
            if 'metrics.search_impression_share' in sql or 'segments.date,' in sql:
                for item in data:item.setdefault('segments',{})['adNetworkType']=network
            return data
    with pytest.raises(AppError,match='聯播網未核對'):
        collect(BadNetwork(),{'account_id':'123'},['1'],'2026-11-01','2026-11-30')


def test_render_and_exports_use_saved_values_without_fetch(monkeypatch):
    from streamlit.testing.v1 import AppTest
    r=estimate(row(),'2026-11-01','2026-11-30',18)
    app=AppTest.from_string('''
import streamlit as st
from mori.search_demand_ui import render_search_demand
from mori.festival_decision import planning_config
render_search_demand(st.session_state.answer,60,planning_config())
''')
    app.session_state['answer']={'capacities':[{'stream':'google_brand','search_scenarios':[r]}]}
    app.run();assert not app.exception
    assert any('不直接放大' in i.value for i in app.info)
    from mori.search_demand_ui import export_search_rows
    rows=export_search_rows(app.session_state['answer'],60)
    assert rows[0]['planning_projection']['status']=='partial_coverage'
    assert rows[0]['unique_people'] is None
    from mori.festival_decision_ui import export_report
    from mori.festival_decision import planning_config
    answer={**app.session_state['answer'],'status':'mix_needs_calibration','curve':[],'scenarios':[]}
    report=export_report(answer,planning_config(),date(2026,12,28),date(2027,2,25),[])
    assert report['tables']['google_search_demand'][0]['observed_cost']=='13597.64'


def test_saved_stale_model_does_not_fetch_until_explicit_update():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_string('''
import streamlit as st
from unittest.mock import Mock,patch
from mori.festival_ui import render_festival_model
if 'fetches' not in st.session_state:st.session_state.fetches=0
snapshot={'version':9,'source_signature':'old','updated_at':'2020-01-01T00:00:00+08:00',
          'projects':[{'id':'a','name':'合成檔期','duration_days':60}]}
store=Mock();store.read.return_value=(snapshot,'sha')
def update(*a,**kw):
    st.session_state.fetches+=1
    return {'source_signature':'new','projects':[]}
with patch('mori.festival_ui.festival_groups',return_value=[{'id':'a'}]),patch('mori.festival_ui.source_signature',return_value='new'),patch('mori.festival_ui.model_settings'),patch('mori.festival_ui.refresh_snapshot',side_effect=update):
    render_festival_model({'festival_model':{'enabled':True}},store,Mock(),Mock())
''').run()
    assert not app.exception and app.session_state['fetches']==0
    app.run();assert app.session_state['fetches']==0
    app.button(key='festival_refresh').click().run()
    assert not app.exception and app.session_state['fetches']==1
