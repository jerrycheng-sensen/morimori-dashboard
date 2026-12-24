"""Synthetic regression: bookings after planned delivery remain in observation."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import pandas as pd

from mori.overview_consistency import project_period, project_view
from mori.overview_data import project_groups, project_slice, reporting_end, metrics
from mori.report_exports import overview_bundle


def settings():
    return {'accounts':[{'key':'m','platform':'meta'}],
            'project_groups':[{'id':'p','name':'Synthetic','start':'2026-09-29','end':'2026-11-30'}],
            'projects':[{'id':'plan','group_id':'p','name':'Synthetic','account_key':'m',
                         'start':'2026-09-29','end':'2026-11-18',
                         'match_field':'ad_name','keyword':'Synthetic'}]}


def test_source_and_projection_include_observation_tail_without_editing_budget_dates():
    s = settings(); before = deepcopy(s)
    source = project_period(s,['m'],'p',date(2026,12,22))
    assert tuple(map(str,source)) == ('2026-09-29','2026-11-30')
    plan = s['projects'][0]
    assert reporting_end(plan,s) == '2026-11-30'
    assert reporting_end(project_groups(s)['p']['plans'][0]) == '2026-11-30'
    assert project_period(s,['m'],'p',date(2026,11,20))[1] == date(2026,11,20)
    rows = [dict(account_key='m',platform='meta',currency='TWD',ad_id='1',ad_name='Synthetic',
                 date=day,spend=cost,spend_raw=str(cost),conversions=count,impressions=0,clicks=0)
            for day,cost,count in [('2026-09-29',5,2),('2026-10-01',10,4),
                                   ('2026-11-20',0,3),('2026-12-01',0,90)]]
    frame = pd.DataFrame(rows)
    counts = []
    for window in [('2026-09-29','2026-11-30'),('2026-09-29','2026-09-30'),('2026-10-01','2026-11-30')]:
        part, issue = project_slice(frame,s['projects'],window,s)
        assert not issue
        counts.append(metrics(part)['bookings'])
    assert counts == [9,2,7] and counts[0] == counts[1] + counts[2]
    assert s == before and s['projects'][0]['end'] == '2026-11-18'


def test_overview_export_keeps_zero_spend_bookings_after_delivery_end():
    s = settings()
    row = dict(account_key='m',platform='meta',currency='TWD',ad_id='1',ad_name='Synthetic',
               campaign_id='1',campaign_name='Synthetic',adset_name='Synthetic',channel='META',
               date='2026-11-20',spend=0,spend_raw='0',conversions=3,impressions=0,clicks=0)
    frame = pd.DataFrame([row])
    report = {'account_key':'m','currency':'TWD','timezone':'Asia/Taipei','rows':[row]}
    view = {'reports':[report],'keys':['m'],'at':'synthetic'}
    tables = overview_bundle(frame,s,'p',('2026-10-01','2026-11-30'),view)['tables']
    assert tables['combined_summary'][0]['bookings'] == '3'
    assert any(Decimal(str(r['conversions'])) == 3 and r['date'] == '2026-11-20'
               for r in tables['daily_ads'])
