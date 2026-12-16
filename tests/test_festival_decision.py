import copy
from datetime import date,timedelta
from decimal import Decimal
from unittest.mock import Mock,patch
import math
import pytest
from mori.core import AppError
from mori.festival_decision import (split_projects,solve_frontier,planning_config,Frontier,response,capacity_constraints,analyze)
from mori.festival_plans import make_record,save_record,reconcile


def fits(slope=2):
    return {k:{'status':'estimated','k':100.,'slope':slope,'amplitudes':{'all':100.},'ranges':{'all':[10.,500.]}}
            for k in ('meta_retention','google_brand','growth')}


def project():
    return {'id':'a','name':'檔期','category':'檔期','currency':'TWD','ad_start':'2026-06-01','ad_end':'2026-06-02','read_through':'2026-06-02',
        'components':[
            {'platform':'meta','spend':'300','bookings':'30','bookings_valid':True,'rows':[{'date':'2026-06-01','spend':'100','bookings':'10'},{'date':'2026-06-02','spend':'200','bookings':'20'}]},
            {'platform':'google','spend':'500','bookings':'50','bookings_valid':True,'rows':[{'date':'2026-06-01','spend':'200','bookings':'20'},{'date':'2026-06-02','spend':'300','bookings':'30'}]}],
        'baseline_components':[
            {'platform':'meta','kind':'meta_retention','rows':[{'date':'2026-06-01','spend':'40','bookings':'4'},{'date':'2026-06-02','spend':'80','bookings':'8'}]},
            {'platform':'google','kind':'google_brand','rows':[{'date':'2026-06-01','spend':'120','bookings':'12'},{'date':'2026-06-02','spend':'200','bookings':'20'}]}]}


def test_split_conserves_cost_and_bookings_and_cuts_future_data():
    p=project();before=copy.deepcopy(p);s=split_projects([p],'2026-06-02')
    total=sum(Decimal(r['spend']) for group in s.values() for p in group for r in p['rows'])
    assert total==Decimal('300')*Decimal('1.0815')+Decimal('500')*Decimal('1.05')
    assert sum(Decimal(r['bookings']) for group in s.values() for p in group for r in p['rows'])==80
    assert p==before
    s=split_projects([p],'2026-06-01')
    assert all(r['date']=='2026-06-01' for group in s.values() for p in group for r in p['rows'])


def test_bad_or_missing_split_and_events_never_fall_back_to_old_whole_curve():
    p=project();p.pop('baseline_components')
    with pytest.raises(AppError,match='更新模型'):split_projects([p],'2026-06-02')
    p=project();p['baseline_components'][0]['rows'][0]['bookings']='999'
    with pytest.raises(AppError,match='超過'):split_projects([p],'2026-06-02')
    p=project();p['components'][1]['bookings_valid']=False
    assert analyze([p],'2026-06-02',60)['status']=='missing'
    assert split_projects([{**project(),'category':'新店開幕'}],'2026-06-02')=={k:[] for k in fits()}


def test_allocator_matches_dense_reference_and_uses_data_not_budget_tiers():
    f=fits();frontier=Frontier(f,60)
    q,a=frontier.allocate(450)
    assert sum(a)==pytest.approx(450) and q==pytest.approx(3*response(f['growth'],150),rel=.002)
    assert q>=max(response(f[k],450) for k in f)
    for x in (10,50,100,180,450,1000):
        value,_=frontier.allocate(x)
        dense=max(sum(response(f[k],v) for k,v in zip(f,(a,b,x-a-b))) for a in [x*i/20 for i in range(21)] for b in [(x-a)*j/20 for j in range(21)])
        assert value>=dense-.01


def test_solver_returns_three_results_and_coincident_profit_without_double_subtraction():
    r=solve_frontier(fits(),60)
    assert r['status']=='estimated' and r['efficiency'] and r['profit'] and r['ceiling']
    assert r['efficiency']['average_cpa']==pytest.approx(2,rel=.003)
    assert r['ceiling']['marginal_cpa']==pytest.approx(201,rel=.001)
    assert r['coincident'] and r['profit']['budget']==pytest.approx(r['ceiling']['budget'])
    for p in (r['efficiency'],r['profit'],r['ceiling']):
        assert p['profit_estimate']==pytest.approx(p['bookings']*201)
        assert sum(v['cash'] for v in p['allocations'].values())==pytest.approx(p['budget'])
    assert r['efficiency']['budget'] not in [200000,400000,600000,800000]


def test_no_interior_minimum_and_finance_boundary_is_not_a_fake_ceiling():
    r=solve_frontier(fits(.8),60)
    assert r['efficiency'] is None
    f=fits();f={k:{**v,'amplitudes':{'all':1e9}} for k,v in f.items()}
    r=solve_frontier(f,60)
    assert r['ceiling'] is None and r['profit']['at_boundary']
    assert r['profit']['budget']==pytest.approx(2_000_000)
    assert '尚未辨識' in r['ceiling_reason']


def test_capacity_constraints_apply_before_allocation_and_do_not_invent_coverage():
    source={'meta':{'status':'ready','currency':'TWD','audience_lower':'1000','audience_upper':'2000','frequency_per_day':'1','cpm':'50'},
        'google':{'status':'ready','currency':'TWD','monthly_searches':'10000','ctr':'.1','cpc':'10'}}
    limits,rows=capacity_constraints(source,60,planning_config())
    assert rows[0]['upper_cash']==pytest.approx(2000*60*.05*1.0815)
    assert rows[0]['historical_coverage'] is None and rows[1]['target']==1
    assert rows[1]['upper_cash']==pytest.approx(10000*60/30.4375*.1*10*1.05)
    frontier=Frontier(fits(),60,{'meta_retention':40,'google_brand':70})
    _,a=frontier.allocate(1000)
    assert a[0]<=40+1e-6 and a[1]<=70+1e-6
    assert capacity_constraints({},60,planning_config())[0]=={}


def test_classification_brand_negative_and_verified_keywords():
    from mori.investment_model import baseline_kind
    assert baseline_kind('google',{'channel':'SEARCH','campaign_name':'非品牌搜尋'}) is None
    for name in ('品牌核心字','品牌+門店地區','品牌+高意圖'):
        assert baseline_kind('google',{'channel':'SEARCH','campaign_name':name})=='google_brand'
    assert baseline_kind('google',{'channel':'SEARCH','campaign_name':'核心字','brand_verified':True})=='google_brand'
    assert baseline_kind('google',{'channel':'SEARCH','campaign_name':'品牌','brand_verified':False}) is None
    assert baseline_kind('google',{'channel':'PERFORMANCE_MAX','campaign_name':'品牌'}) is None
    assert baseline_kind('meta',{'campaign_name':'轉換','adset_name':'桃園再行銷'})=='meta_retention'


def test_insufficient_samples_are_missing_not_zero_decisions():
    r=analyze([project()],'2026-06-02',60)
    assert r['status']=='missing' and r['efficiency'] is None and not r['curve']
    assert set(r['models'])==set(fits())


def test_forecasts_saved_immutably_and_actual_profit_not_claimed():
    p=project();cfg=planning_config();point={'budget':1000,'bookings':40,'revenue':100500,'profit_estimate':8040,'average_cpa':25,'marginal_cpa':30,'extrapolated':False}
    record=make_record(point,'效率甜蜜點',cfg,'2026-06-01','2026-06-02',['old'],'source','a')
    before=copy.deepcopy(record)
    out=reconcile(record,[p],'2026-06-02')
    assert out['平台實際訂位']==80 and out['原假設換算實績利潤估值']==80*201
    assert record==before and '實際淨利' not in out
    assert reconcile(record,[p],'2026-06-01')['對帳狀態']=='尚待全檔資料成熟'
    p['ad_end']='2026-06-03'
    assert '走期不同' in reconcile(record,[p],'2026-06-10')['對帳狀態']
    store=Mock();store.read.return_value=({'records':[]},'sha')
    save_record(store,record);assert store.write.call_args.args[2]=='sha'


def test_ui_replaces_old_two_answers_and_exports_without_fetching_on_selection():
    from streamlit.testing.v1 import AppTest
    from mori.festival_decision import LABELS
    answer=solve_frontier(fits(),60)
    answer.update(capacity_complete=False,models={},capacities=[])
    app=AppTest.from_string('''
import streamlit as st
from unittest.mock import patch
from mori.festival_decision_ui import render
settings={'accounts':[],'projects':[],'project_groups':[{'id':'a','name':'檔期','category':'檔期'}]}
with patch('mori.festival_decision_ui.calculate',return_value=st.session_state.answer):
    render(settings,{'projects':[],'mature_through':'2026-06-02','updated_at':'2026-06-05T00:00:00+08:00'},'all',lambda *a,**k:None)
''',default_timeout=30)
    app.session_state['answer']=answer;app.run()
    assert not app.exception
    text=' '.join(m.value for m in app.markdown)
    assert all(label in text for label in ('效率甜蜜點','獲利甜蜜點','建議加碼上限'))
    assert '一檔最高可投入預算' not in text
    assert app.radio(key='festival_allocation_choice')
    app.radio(key='festival_allocation_choice').set_value('獲利甜蜜點').run()
    assert not app.exception and len(app.get('download_button'))>=3
    holder=app.session_state['festival_decision_export_deferred'][1]
    assert holder.report is None
    report=holder.data('CSV')
    assert b'profit_estimate' in report and b'decisions' in report


def test_end_to_end_learns_three_real_streams_from_multiple_festivals():
    projects=[]
    for flight in range(2):
        p={'id':str(flight),'name':'歷史檔期'+str(flight),'category':'檔期','currency':'TWD',
            'ad_start':'2026-06-01','ad_end':'2026-07-30','read_through':'2026-07-30','components':[],'baseline_components':[]}
        meta=[];google=[];mr=[];gb=[]
        for i in range(60):
            day=str(date(2026,6,1)+timedelta(days=i));a=30+(i*17)%170;b=40+(i*13)%160;c=25+(i*29)%200
            f=fits()['growth']
            q1=response(f,a*1.0815)*(1+flight*.1);q2=response(f,b*1.05)*(1+flight*.1);q3=response(f,c*1.0815)*(1+flight*.1)
            meta.append({'date':day,'spend':str(a+c),'bookings':str(q1+q3)})
            google.append({'date':day,'spend':str(b),'bookings':str(q2)})
            mr.append({'date':day,'spend':str(a),'bookings':str(q1)})
            gb.append({'date':day,'spend':str(b),'bookings':str(q2)})
        for platform,rows in [('meta',meta),('google',google)]:
            p['components'].append({'platform':platform,'rows':rows,'bookings_valid':True,
                'spend':str(sum(Decimal(r['spend']) for r in rows)),'bookings':str(sum(Decimal(r['bookings']) for r in rows))})
        p['baseline_components']=[{'platform':'meta','kind':'meta_retention','rows':mr},{'platform':'google','kind':'google_brand','rows':gb}]
        projects.append(p)
    before=copy.deepcopy(projects)
    r=analyze(projects,'2026-08-01',61)
    assert r['status']=='estimated' and r['efficiency'] and r['ceiling']
    assert all(len(m['project_ids'])==2 for m in r['models'].values())
    assert not r['capacity_complete'] and projects==before
    assert r['profit']['profit_estimate']==pytest.approx(r['profit']['bookings']*201)


def test_other_model_types_do_not_read_or_reuse_festival_snapshots():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_string('''
import streamlit as st
from unittest.mock import Mock
from mori.festival_ui import render_festival_model
store=Mock();store.read.side_effect=AssertionError('Must not read festival snapshots')
render_festival_model({},store,lambda *a:None,lambda *a,**k:None)
''',default_timeout=20)
    app.session_state['investment_model_type']='新店開幕'
    app.run();assert not app.exception and any('獨立模型尚未啟用' in i.value for i in app.info)
    app.radio(key='investment_model_type').set_value('特殊專案').run()
    assert not app.exception and not app.get('download_button')


def test_disjoint_eligible_flights_are_not_spliced_into_a_typical_festival(monkeypatch):
    calls=[]
    def build(*args):
        i=len(calls);calls.append(i)
        return {'aggregate':{'fit':fits()['growth'],'included_ids':[str(i)],'diagnostics':[]}}
    monkeypatch.setattr('mori.festival_model.build_models',build)
    answer=analyze([project()],'2026-06-02',60)
    assert answer['status']=='missing' and '共同' in answer['reason']
    assert answer['efficiency'] is None and answer['curve']==[]
