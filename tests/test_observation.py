"""Synthetic, platform-attributed observation; not inferred customer journeys."""
from copy import deepcopy
from datetime import date
from decimal import Decimal as D
import pandas as pd
import pytest

from mori.core import AppError
from mori.observation import policy, validate, summary, render
from mori.overview_data import project_slice, metrics
from mori.overview_consistency import project_period, project_view, cache_period
from mori.overview_snapshots import snapshot_key
from mori.report_exports import overview_bundle


def data():
    settings = {'accounts':[{'key':'m','platform':'meta'}],
        'project_groups':[{'id':'p','name':'Synthetic','start':'2026-09-29','end':'2026-11-30',
            'reporting':{'mode':'rolling','flight_start':'2026-10-01','flight_end':'2026-11-30'}}],
        'projects':[{'id':'plan','name':'Synthetic','group_id':'p','account_key':'m',
            'start':'2026-09-29','end':'2026-11-18','match_field':'ad_name','keyword':'Synthetic'}]}
    rows = [dict(account_key='m',platform='meta',currency='TWD',campaign_id='1',ad_id=ad,
            ad_name='Synthetic' if ad=='1' else 'Other project',campaign_name='Synthetic',adset_name='Synthetic',channel='META',
            date=day,spend=cost,spend_raw=str(cost),conversions=count,
            conversion_raw=str(count),impressions=0,clicks=0)
        for ad,day,cost,count in [('1','2026-09-29',10,2),('1','2026-10-02',20,3),
                                 ('1','2026-11-24',0,4),('1','2026-12-02',0,5),
                                 ('2','2026-12-02',10,90)]]
    report = {'account_key':'m','currency':'TWD','timezone':'Asia/Taipei','rows':rows}
    view = {'reports':[report],'keys':['m'],'project_id':'p','period':('2026-10-01','2026-11-30'),
            'source_period':('2026-09-29','2026-12-22'),'at':'2026-12-22T10:00:00+08:00'}
    return settings, pd.DataFrame(rows), view


def test_rolling_observation_follows_read_day_without_extending_platform_attribution():
    s,_,_ = data(); before = deepcopy(s)
    p = policy(s['project_groups'][0], date(2026,12,22))
    assert p['flight_end']=='2026-11-30' and p['until']=='2026-12-22'
    assert project_period(s,['m'],'p',date(2026,12,23))[1]==date(2026,12,23)
    assert project_period(s,['m'],'p',date(2026,11,20))[1]==date(2026,11,20)
    assert s==before and s['projects'][0]['end']=='2026-11-18'


def test_late_actions_keep_original_ad_cohort_and_main_calendar_does_not_change():
    s,frame,view=data()
    main, issue = project_slice(frame,s['projects'],view['period'],s)
    assert not issue and metrics(main)['bookings']==7
    full, issue = project_slice(frame,s['projects'],view['source_period'],s)
    assert not issue and metrics(full)['bookings']==14 and set(full.ad_id)=={'1'}
    r=summary(s,'p',view)[0]
    assert [r[k] for k in ('preheat_bookings','flight_bookings','postflight_reported_bookings','project_bookings')]==[2,7,5,14]


def test_meta_name_is_authoritative_even_with_delivery_after_the_flight():
    s,frame,view=data()
    frame.loc[(frame.ad_id=='1')&(frame.date=='2026-12-02'),'impressions']=100
    part, issue = project_slice(frame,s['projects'],view['source_period'],s)
    assert not issue and metrics(part)['bookings']==14


def test_meta_new_ad_id_with_same_project_name_is_included_and_other_project_is_not():
    s,frame,view=data()
    frame.loc[frame.ad_id=='2','ad_name']='Synthetic'
    part,issue=project_slice(frame,s['projects'],view['source_period'],s)
    assert not issue and metrics(part)['bookings']==104
    frame.loc[frame.ad_id=='2','ad_name']='Other project'
    part,issue=project_slice(frame,s['projects'],view['source_period'],s)
    assert not issue and metrics(part)['bookings']==14


def test_fixed_cutoff_is_explicit_and_cannot_end_before_campaign():
    s,frame,view=data()
    s['project_groups'][0]['reporting'].update(mode='fixed',until='2026-12-01')
    validate(s)
    part,issue=project_slice(frame,s['projects'],view['source_period'],s)
    assert not issue and metrics(part)['bookings']==9
    s['project_groups'][0]['reporting']['until']='2026-11-18'
    with pytest.raises(AppError,match='截止日'):
        validate(s)


def test_exports_separate_delivery_dates_and_observation_and_do_not_double_count():
    s,frame,view=data()
    main,issue=project_slice(frame,s['projects'],view['period'],s)
    tables=overview_bundle(main,s,'p',view['period'],view)['tables']
    assert D(tables['combined_summary'][0]['bookings'])==7
    assert D(tables['attribution_observation'][0]['project_bookings'])==14
    meta=tables['project_settings'][0]
    assert meta['planned_end']=='2026-11-18' and meta['flight_end']=='2026-11-30'
    assert meta['observation_mode']=='rolling'


def test_policy_ui_saves_without_calling_advertising_providers():
    from streamlit.testing.v1 import AppTest
    s,_,view=data()
    app=AppTest.from_string('''
import streamlit as st
from mori.observation import render
def save(value): st.session_state.saved=value
render(st.session_state.cfg, 'p', st.session_state.view, save)
''')
    app.session_state.cfg=s;app.session_state.view=view
    app.run()
    assert not app.exception
    next(b for b in app.button if b.label=='儲存認列設定').click().run()
    assert not app.exception and app.session_state.saved['project_groups'][0]['reporting']['mode']=='rolling'


def test_rolling_snapshot_key_survives_next_day_and_preserves_actual_read_coverage():
    s,_,view=data()
    first=project_period(s,['m'],'p',date(2026,12,22))
    next_day=project_period(s,['m'],'p',date(2026,12,23))
    assert first != next_day
    a=snapshot_key(s,['m'],cache_period(s,['m'],'p',first),'p','observation')
    b=snapshot_key(s,['m'],cache_period(s,['m'],'p',next_day),'p','observation')
    assert a==b
    shown=project_view(view,('2026-10-01','2026-11-30'),view['source_period'])
    assert shown['source_period']==('2026-09-29','2026-12-22')
    assert shown['at']==view['at']
