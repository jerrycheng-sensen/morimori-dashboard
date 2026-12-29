"""Source periods, exact costs and missing identity must survive projections."""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import json
import pytest
from mori.core import AppError,TAIPEI
from mori.festival_decision import planning_config
from mori.planning_sources import _insights,_report_rows,context,retain_sources,collect,AUDIENCE_PATH,GROWTH_PATH


def sample():
    return {'project_id':'f','project_name':'測試檔期','region':'桃園','since':'2026-11-01','until':'2026-11-30',
        'account_key':'m','adset_id':'1','spend':'3000.125','impressions':'60000','reach':'10000',
        'active_days':20,'identity_verified':False}


def test_whole_reach_cost_and_calendar_active_assumptions_never_fabricate_identity():
    inputs={'updated_at':'now','audience_reference':{'rows':[{'region':'桃園','estimated_audience_lower':10000,'estimated_audience_upper':12000},
        {'region':'台南','estimated_audience_lower':1000,'estimated_audience_upper':2000}]},'retention_samples':[sample()],
        'growth':{'status':'observed','rows':[{'stage':'awareness','spend':'100','purchases':'1'},
            {'stage':'direct_conversion','spend':'200','purchases':'2'}]}}
    cfg=planning_config()
    result=context(inputs,60,cfg,['f'])
    r=result['retention_regions'][0]
    assert abs(Decimal(r['lower_cash'])-Decimal('10000')*Decimal('.8')*Decimal('3000.125')/10000/30*60*Decimal('1.0815'))<Decimal('.00000001')
    assert Decimal(r['upper_cash'])==Decimal('12000')*Decimal('.8')*Decimal('3000.125')/10000/20*60*Decimal('1.0815')
    assert result['retention_samples'][0]['frequency']=='6'
    assert result['retention_regions'][1]['local_proxy'] is False
    assert result['mix_validated'] is False and r['identity_verified'] is False
    assert sum(Decimal(r['media']) for r in result['growth'])==300
    assert all(r['identity_verified'] is False for r in result['growth'])
    assert context(inputs,60,cfg,['different'])['retention_regions'][0]['lower_cash'] is None


def test_select_one_covering_report_cohort_not_overlapping_duplicates():
    reports={('m','2026-10-01','2026-12-31'): {'rows':[{'date':'2026-11-01','spend':'1'}]},
        ('m','2026-11-01','2026-11-30'):{'rows':[{'date':'2026-11-01','spend':'2'}]}}
    assert _report_rows(reports,'m','2026-11-01','2026-11-30')==[{'date':'2026-11-01','spend':'2'}]
    assert _report_rows(reports,'other','2026-11-01','2026-11-30')==[]


def test_insights_exact_purchase_event_whole_period_ad_id_scope_and_pagination():
    class Provider:
        def __init__(self):self.calls=[]
        def _get(self,path,params):
            self.calls.append((path,params))
            if not path.endswith('/insights'):return {'currency':'TWD'}
            row={'adset_id':'1','date_start':'2026-11-01','date_stop':'2026-11-30',
                 'spend':'3000.125','reach':'10000','impressions':'60000',
                 'actions':[{'action_type':'purchase','value':'100'},{'action_type':'configured_purchase','value':'3'}]}
            return {'data':[row]}
    p=Provider();account={'account_id':'123','meta_action_type':'configured_purchase'}
    rows=_insights(p,account,{'999'},'2026-11-01','2026-11-30')
    params=p.calls[-1][1]
    assert params['time_increment']=='all_days' and params['action_report_time']=='impression'
    assert params['use_unified_attribution_setting']=='true'
    assert json.loads(params['filtering'])[0]=={'field':'ad.id','operator':'IN','value':['999']}
    assert rows[0]['purchases']=='3' and rows[0]['spend']=='3000.125'
    p._get=lambda *args:{'currency':'USD'}
    with pytest.raises(AppError):_insights(p,account,{'999'},'2026-11-01','2026-11-30')


def test_isolated_source_failure_keeps_original_observed_timestamp():
    old={'updated_at':'old','retention_samples':[sample()],
         'growth':{'status':'observed','rows':[{'spend':'10'}]},'audience_reference':{'rows':[1]}}
    current={'updated_at':'new','retention_samples':[],'growth':{'status':'unavailable','reason':'retry'},
             'audience_reference':{},'search_snapshots':[],'diagnostics':[{'source':'retention','project_id':'f','reason':'retry'}]}
    saved=deepcopy(old)
    out=retain_sources(current,old)
    assert out['retention_samples'][0]['observed_at']=='old'
    assert out['growth']['observed_at']=='old' and out['growth']['last_error']=='retry'
    assert out['growth']['retained'] and old==saved


def test_missing_sources_never_trigger_reads_from_context_or_zero_estimates():
    result=context({},60,planning_config())
    assert result['retention_regions']==[] and result['growth']==[] and result['searches']==[]


def test_collector_gathers_full_funnel_from_project_matched_ads_not_catalog_names():
    class Store:
        def read(self,path,default):
            if path==GROWTH_PATH:return {'account_key':'m','project_group_id':'growth','since':'2026-11-03',
                'until':'2026-12-27','rows':[{'adset_id':'1'}]},'sha'
            return default,None
    settings={'accounts':[{'key':'m','platform':'meta','account_id':'123','meta_action_type':'purchase'}],
              'projects':[{'account_key':'m','group_id':'growth','match_conditions':[{'field':'ad_name','text':'桃竹'}]}]}
    daily=[{'date':'2026-11-03','ad_id':'11','adset_id':'1','ad_name':'桃竹直接轉換','impressions':'1'},
           {'date':'2026-11-03','ad_id':'22','adset_id':'2','ad_name':'桃竹曝光','impressions':'1'},
           {'date':'2026-11-03','ad_id':'33','adset_id':'3','ad_name':'別專案','impressions':'1'}]
    class Provider:
        def _get(self,path,params):
            if not path.endswith('/insights'):return {'currency':'TWD'}
            assert json.loads(params['filtering'])[0]['value']==['11','22']
            return {'data':[{'adset_id':aid,'date_start':'2026-11-03','date_stop':'2026-12-27',
                'campaign_name':name,'spend':'10','impressions':'100','reach':'50'} for aid,name in [('1','轉換'),('2','曝光')]]}
    out=collect(Store(),settings,[],{}, {('m','2026-09-29','2026-12-30'):{'rows':daily}}, lambda a:Provider(),datetime(2026,12,30,tzinfo=TAIPEI))
    assert out['growth']['status']=='observed'
    assert {r['stage'] for r in out['growth']['rows']}=={'direct_conversion','awareness'}
    assert out['growth']['identity_verified'] is False
