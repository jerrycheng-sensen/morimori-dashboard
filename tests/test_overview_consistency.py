from copy import deepcopy
from datetime import date
from decimal import Decimal as D
from unittest.mock import Mock

import pandas as pd

from mori.overview_consistency import project_period, project_view, ensure_period_costs, VERSION
from mori.overview_data import project_slice, metrics
from mori.overview_snapshots import snapshot_key, SnapshotCache


def config():
    return {'project_groups':[{'id':'p','name':'人工測試'}], 'projects':[{
        'id':'plan','group_id':'p','name':'人工測試','account_key':'m',
        'start':'2026-09-29','end':'2026-11-18','match_field':'ad_name','keyword':'人工'}]}


def source():
    # Artificial example of a coherent cohort, not live account numbers.
    rows=[dict(account_key='m',platform='meta',currency='TWD',ad_id='1',ad_name='人工廣告',
               date=day,spend=10,conversions=number,clicks=1,impressions=10)
          for day,number in [('2026-09-29',3),('2026-09-30',4),('2026-10-01',20),('2026-11-18',30)]]
    return {'reports':[{'account_key':'m','currency':'TWD','timezone':'Asia/Taipei','rows':rows}],
            'at':'2026-12-21T10:00:00+08:00','project_id':'p','keys':['m'],'loaded_keys':['m'],'errors':[]}


def count(view):
    frame=pd.DataFrame([r for report in view['reports'] for r in report['rows']])
    selected,issue=project_slice(frame,config()['projects'],view['period'])
    assert not issue
    return metrics(selected)['bookings']


def test_three_windows_share_one_batch_and_exact_raw_booking_additivity():
    settings=config(); original=source();before=deepcopy(original)
    full=project_period(settings,['m'],'p',date(2026,12,21))
    assert tuple(map(str,full))==('2026-09-29','2026-11-18')
    windows=[('2026-09-29','2026-11-30'),('2026-09-29','2026-09-30'),('2026-10-01','2026-11-30')]
    views=[project_view(original,w,full) for w in windows]
    assert count(views[0])==count(views[1])+count(views[2])==D(57)
    assert len({v['source_batch'] for v in views})==1
    assert original==before
    assert all(v['booking_source_basis']==VERSION for v in views)
    # A single new full-project source updates every derived window together.
    refreshed=deepcopy(original);refreshed['at']='2026-12-21T11:00:00+08:00'
    refreshed['reports'][0]['rows'][2]['conversions']=21
    newer=[project_view(refreshed,w,full) for w in windows]
    assert count(newer[0])==count(newer[1])+count(newer[2])==58
    assert newer[0]['source_batch']!=views[0]['source_batch']


def test_project_source_key_excludes_requested_window_and_does_not_reuse_legacy_cache():
    settings=config();full=project_period(settings,['m'],'p',date(2026,12,21))
    key=snapshot_key(settings,['m'],full,'p','context|'+VERSION)
    assert key!=snapshot_key(settings,['m'],('2026-09-29','2026-09-30'),'p','context')
    memory={}; cache=SnapshotCache(None,memory)
    cache.put(key,source())
    for window in [('2026-09-29','2026-09-30'),('2026-10-01','2026-11-30')]:
        projected=project_view(cache.get(key),window,full)
        assert projected['period']==window
    assert project_period(settings,['m'],'all',date(2026,12,21)) is None
    assert project_period(settings,['m'],'p',date(2026,10,1))[1]==date(2026,10,1)


def test_new_date_cost_audit_cannot_replace_daily_bookings_or_the_batch():
    view=project_view(source(),('2026-09-29','2026-09-30'),('2026-09-29','2026-11-18'))
    before=deepcopy(view['reports'][0]['rows']);batch=view['source_batch']
    provider=Mock()
    provider.fetch_budget.return_value={'rows':[{'ad_id':'1','ad_name':'人工廣告',
        'date':'2026-09-29','date_stop':'2026-09-30','spend_raw':'20'}],
        'currency':'TWD','timezone':'Asia/Taipei','spend_basis':'meta_ad_whole_period'}
    factory=Mock(return_value=provider)
    accounts={'m':{'key':'m','platform':'meta'}}
    assert ensure_period_costs(view,config(),'p',accounts,factory,view['period'])
    assert view['reports'][0]['rows']==before and view['source_batch']==batch
    assert count(view)==7
    assert not ensure_period_costs(view,config(),'p',accounts,factory,view['period'])
    assert factory.call_count==1 and provider.fetch_budget.call_count==1


def test_real_app_date_changes_reuse_one_project_source_and_refresh_replaces_it(monkeypatch):
    from pathlib import Path
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from mori.core import default_settings
    from mori.dashboard import report_frame
    monkeypatch.setenv('DEMO_MODE','true')
    selected={'period':(date(2026,9,29),date(2026,11,30)), 'refresh':False}
    def controls(*args,**kwargs):
        st.session_state.overview_query_project='p'
        st.session_state.overview_force_refresh_requested=selected['refresh']
        return ['m'],selected['period'],False,True
    monkeypatch.setattr('mori.dashboard.overview_controls',controls)
    settings=default_settings()
    settings['accounts']=[{'key':'m','name':'人工Meta','platform':'meta','account_id':'1','meta_action_type':'booking'}]
    settings['project_groups']=[{'id':'p','name':'人工專案','start':'2026-09-29','end':'2026-11-18','status':'已結案'}]
    settings['projects']=[{'id':'plan','group_id':'p','name':'人工專案','account_key':'m',
        'start':'2026-09-29','end':'2026-11-18','status':'已結案','budget':1000,
        'match_field':'ad_name','keyword':'示範'}]
    app=AppTest.from_file(str(Path(__file__).parents[1]/'app.py'),default_timeout=20)
    app.session_state.demo_settings=settings
    windows=[(date(2026,9,29),date(2026,11,30)),(date(2026,9,29),date(2026,9,30)),(date(2026,10,1),date(2026,11,30))]
    counts=[];batches=[]
    for window in windows:
        selected['period']=window
        app.run()
        assert not app.exception
        view=app.session_state.report_view
        assert view['period']==tuple(map(str,window))
        assert len(view['reports'][0]['rows'])==51
        part,issue=project_slice(report_frame(view['reports']),settings['projects'],view['period'])
        assert not issue
        counts.append(metrics(part)['bookings']);batches.append(view['source_batch'])
    assert counts[0]==counts[1]+counts[2] and len(set(batches))==1
    selected['refresh']=True
    app.run()
    assert not app.exception and app.session_state.report_view['source_batch']!=batches[0]


def test_failed_refresh_or_period_cost_lookup_cannot_mix_new_booking_rows():
    from mori.core import AppError
    memory={};cache=SnapshotCache(None,memory);original=source()
    cache.put('source',original)
    partial=deepcopy(original);partial['at']='newer';partial['reports'][0]['rows'][0]['conversions']=999
    assert not cache.put('source',partial,complete=False)
    preserved=cache.get('source')
    assert preserved==original
    view=project_view(preserved,('2026-09-29','2026-09-30'),('2026-09-29','2026-11-18'))
    provider=Mock();provider.fetch_budget.side_effect=AppError('人工測試讀取失敗')
    ensure_period_costs(view,config(),'p',{'m':{'key':'m','platform':'meta'}},lambda _:provider,view['period'])
    assert count(view)==7 and view['reports'][0]['rows']==original['reports'][0]['rows']
    assert view['reports'][0]['meta_spend_audits'][0]['status']=='unavailable'
