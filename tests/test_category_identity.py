"""Regression: a mixed Meta/Google DataFrame must not use truthy NaN as an ad ID."""
from datetime import date
from decimal import Decimal
import pandas as pd
import pytest
from mori.category_reports import daily_unit_key,daily_identity_issues,collect_category,category_summary,diagnostic_rows


def meta(a):return dict(account_key='m',platform='meta',date='2026-06-01',campaign_id='10',adset_id='11',ad_id=a)
def google(a,group='21',asset=''):return dict(account_key='g',platform='google',date='2026-06-01',campaign_id='20',adset_id=group,ad_id=a,asset_group_id=asset)


@pytest.mark.parametrize('blank',[None,float('nan'),pd.NA,'','nan','<NA>'])
def test_meta_ignores_inapplicable_asset_id_and_keeps_real_ad_id(blank):
    a=meta('100');b=meta('200');a['asset_group_id']=b['asset_group_id']=blank
    assert daily_unit_key(a)!=daily_unit_key(b)
    assert daily_unit_key(a)[-1]=='100'
    assert not daily_identity_issues(pd.DataFrame([a,b,google('',asset='100')]))


def test_union_dataframe_reproduces_old_bug_and_preserves_spend_and_bookings():
    rows=[dict(meta('100'),spend=100,conversions=2),dict(meta('200'),spend=200,conversions=3),dict(google('',asset='300'),spend=400,conversions=5)]
    frame=pd.DataFrame(rows);before=frame.copy(deep=True)
    old=[(r['account_key'],r['date'],r['campaign_id'],r.get('asset_group_id') or r.get('ad_id')) for r in frame.to_dict('records')]
    assert len(old)!=len(set(old))  # Precisely the .74 production false positive.
    assert not daily_identity_issues(frame)
    pd.testing.assert_frame_equal(frame,before)
    assert frame.spend.sum()==700 and frame.conversions.sum()==10


def test_google_ad_scope_and_resource_type_do_not_collide():
    rows=[google('100','21'),google('100','22'),google('',asset='100')]
    assert not daily_identity_issues(pd.DataFrame(rows))
    duplicate=daily_identity_issues(pd.DataFrame([rows[0],rows[0]]))
    assert len(duplicate)==1 and duplicate[0]['code']=='duplicate_daily_units'
    assert duplicate[0]['unit_id']=='100' and duplicate[0]['row_count']==2
    assert duplicate[0]['platform']=='google'


def test_real_meta_duplicates_and_missing_ids_stay_blocked():
    duplicates=daily_identity_issues(pd.DataFrame([meta('100'),meta('100')]))
    assert duplicates[0]['code']=='duplicate_daily_units'
    assert daily_identity_issues(pd.DataFrame([meta(None)]))[0]['code']=='missing_daily_identity'


def cfg():
    return {'accounts':[{'key':'m','platform':'meta'},{'key':'g','platform':'google'}],
        'project_groups':[{'id':'f','name':'足球祭','category':'檔期'}],
        'projects':[{'id':p,'name':p,'account_key':p,'group_id':'f','keyword':'足球祭','start':'2026-06-01','end':'2026-06-02','budget':100} for p in ('m','g')]}


def fetch(a,start,end,gid):
    rows=[meta('100'),meta('200')] if a['key']=='m' else [google('300'),google('',asset='400')]
    return {'rows':[{**r,'currency':'TWD','campaign_name':'足球祭','spend':100,'spend_raw':'100.123','conversions':2,'impressions':1000,'clicks':10} for r in rows]}


def test_full_category_two_meta_ads_plus_search_pmax_gives_complete_benchmark():
    report=collect_category(cfg(),'檔期',['m','g'],date(2026,6,2),fetch)
    assert not report['issues'] and len(report['rows'])==4
    totals=category_summary(report)[0]
    assert totals['complete'] and totals['spend']==Decimal('400.492') and totals['bookings']==8


def test_full_category_still_blocks_actual_duplicate_instead_of_silently_dropping():
    def duplicate(a,*args):
        result=fetch(a,*args)
        if a['key']=='m':result['rows'].append(dict(result['rows'][0]))
        return result
    report=collect_category(cfg(),'檔期',['m','g'],date(2026,6,2),duplicate)
    assert not report['rows'] and report['issues'][0]['code']=='duplicate_daily_units'
    assert report['issues'][0]['unit_id']=='100'


def test_diagnostics_translate_reason_and_keep_internal_codes_out_of_visible_table():
    visible=diagnostic_rows([{'project_id':'secretid','project_name':'足球祭','status':'conflict','code':'duplicate_daily_units','platform':'meta','unit_id':'100'}])[0]
    assert visible['狀態']=='明細需核對' and '重複' in visible['問題原因'] and visible['平台']=='Meta'
    assert 'project_id' not in visible and 'code' not in visible
