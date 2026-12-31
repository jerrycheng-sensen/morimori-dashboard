"""A partial refresh cannot erase the last coherent cross-platform cohort."""
from copy import deepcopy
from datetime import datetime,timedelta
from mori.core import TAIPEI,AppError
from mori.decision_sources import retain,source,valid,view
from mori.festival_model import refresh_snapshot,SNAPSHOT_PATH
from test_festival_model import settings,Provider,Store,BASELINE_NAMES


def setup():
    s=settings();s['accounts'].append({'key':'m','name':'Meta','platform':'meta','account_id':'123','meta_action_type':'purchase'})
    for i,p in enumerate(deepcopy(s['projects'])):
        p.update(id='meta'+str(i),account_key='m');s['projects'].append(p)
    class Meta:
        def fetch_model(self,a,start,end):
            rows=[{'campaign_id':str(i+1),'ad_id':str(i+10),'adset_id':str(i+20),'campaign_name':name,
                'date':'2026-11-18','spend':'500','conversion_raw':'10','names_verified':True} for i,name in enumerate(BASELINE_NAMES)]
            return {'currency':'TWD','attribution_detail':True,'rows':rows,'whole_rows':rows}
    g=Provider();m=Meta()
    return s,g,lambda a:m if a['platform']=='meta' else g


def test_partial_refresh_preserves_complete_source_not_mixed_timestamp_or_zero():
    s,g,factory=setup();store=Store();now=datetime(2026,11,28,tzinfo=TAIPEI)
    good=refresh_snapshot(store,s,factory,now)
    assert valid(good['decision_source'],good['source_signature'],s)
    original=deepcopy(good)
    g.fail=True
    bad=refresh_snapshot(store,s,factory,now+timedelta(days=1))
    assert bad['updated_at'] != good['updated_at'] and bad['last_error'] is None
    assert all({c['platform'] for c in p['components']}=={'meta'} for p in bad['projects'])
    selected,status=view(bad,s)
    assert selected['updated_at']==good['updated_at'] and status['retained'] is True
    assert selected['mature_through']==good['mature_through']
    assert selected['projects']==good['projects']
    assert status['diagnostics'][0]['reason']=='讀取失敗，不當成零。'
    assert good==original  # No old or current raw sources rewritten
    again=refresh_snapshot(store,s,factory,now+timedelta(days=2))
    assert again['decision_source']['updated_at']==good['updated_at']
    assert again['decision_source']['last_attempt']==again['updated_at']


def test_recovery_replaces_retained_cohort_only_after_full_success():
    s,g,factory=setup();store=Store();now=datetime(2026,11,28,tzinfo=TAIPEI)
    good=refresh_snapshot(store,s,factory,now);g.fail=True
    refresh_snapshot(store,s,factory,now+timedelta(days=1));g.fail=False
    fresh=refresh_snapshot(store,s,factory,now+timedelta(days=2))
    assert fresh['decision_source']['updated_at']==fresh['updated_at']
    assert fresh['decision_source']['retained'] is False and fresh['source_diagnostics']==[]
    assert view(fresh,s)[1] is None


def test_incompatible_sources_unverified_events_and_missing_project_fail_closed():
    s,g,factory=setup();store=Store()
    good=refresh_snapshot(store,s,factory,datetime(2026,11,28,tzinfo=TAIPEI))
    c=source(good)
    assert not valid(c,'changed',s)
    c['projects'].pop()
    assert not valid(c,good['source_signature'],s)
    c=source(good);c['projects'][0]['components'][0]['bookings_valid']=False
    assert not valid(c,good['source_signature'],s)
    c['projects'][0]['components'][0]['bookings_valid']=None
    assert not valid(c,good['source_signature'],s)
    current={**good,'source_signature':'changed','projects':[]}
    assert retain(current,good,s) is None


def test_no_previous_full_cohort_keeps_missing_and_records_actual_error():
    s,g,factory=setup();g.fail=True
    out=refresh_snapshot(Store(),s,factory,datetime(2026,11,28,tzinfo=TAIPEI))
    assert out['decision_source'] is None
    assert out['planning_decision']['status']=='missing'
    assert out['source_diagnostics'][0]['platform']=='google'


def test_manual_workflow_refresh_bypasses_cache_but_schedule_does_not(monkeypatch):
    import mori.festival_model as module
    import mori.storage,mori.credentials,mori.vault
    s=settings();store=Store();store.settings=lambda:(s,None)
    monkeypatch.setattr(mori.storage,'GitHubStore',lambda *a:store)
    monkeypatch.setattr(mori.credentials,'credentials_from_env',lambda:{})
    monkeypatch.setattr(mori.vault,'resolve_credentials',lambda *a:{})
    calls=[]
    def refresh(*args,**kwargs):
        calls.append(kwargs['force']);return {'fit':{'status':'estimated'}}
    monkeypatch.setattr(module,'refresh_snapshot',refresh)
    monkeypatch.setenv('GITHUB_EVENT_NAME','workflow_dispatch')
    assert module.main()==0
    monkeypatch.setenv('GITHUB_EVENT_NAME','schedule')
    assert module.main()==0
    assert calls==[True,False]


def test_global_rate_limit_preserves_source_date_and_reports_latest_attempt():
    s,g,factory=setup();good=refresh_snapshot(Store(),s,factory,datetime(2026,11,28,tzinfo=TAIPEI))
    failed={**good,'last_attempt':'2026-11-29T10:00:00+08:00',
        'last_error':'Meta API 請求量已達限制（代碼4）'}
    selected,status=view(failed,s)
    assert status['retained'] and status['last_attempt']==failed['last_attempt']
    assert selected['updated_at']==good['updated_at'] and selected['projects']==good['projects']
    assert status['diagnostics'][-1]['reason']==failed['last_error']
