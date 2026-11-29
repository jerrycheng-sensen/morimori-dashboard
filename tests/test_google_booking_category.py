import copy
from datetime import date

import pytest

from mori.core import AppError
from mori.providers import GoogleProvider
from mori.festival_integrity import event_audit, model_segments


def provider():
    return GoogleProvider({'GOOGLE_CLIENT_ID':'x','GOOGLE_CLIENT_SECRET':'x','GOOGLE_REFRESH_TOKEN':'x'})


def test_category_campaign_query_uses_conversions_not_all_conversions_and_keeps_all_cost():
    p=provider();queries=[]
    def query(a,sql):
        queries.append(sql)
        if 'FROM customer' in sql:return [{'customer':{'currencyCode':'TWD','timeZone':'Asia/Taipei'}}]
        if 'BOOK_APPOINTMENT' in sql:
            return [{'campaign':{'id':'1'},'segments':{'date':'2026-06-02','conversionActionCategory':'BOOK_APPOINTMENT'},'metrics':{'conversions':5106,'allConversions':99999}}]
        return [{'campaign':{'id':cid,'advertisingChannelType':'SEARCH'},'segments':{'date':'2026-06-02'},
                 'metrics':{'costMicros':cost,'conversions':99999}} for cid,cost in [('1','126931460000'),('2','1000000')]]
    p.query=query
    r=p.fetch({'key':'g','name':'g','google_booking_category':'BOOK_APPOINTMENT'},date(2026,6,2),date(2026,7,19))
    assert [v['conversions'] for v in r['rows']]==[5106,0]
    assert sum(v['spend'] for v in r['rows'])==126932.46
    assert 'metrics.all_conversions' not in '\n'.join(queries)
    assert 'segments.conversion_action_category' not in queries[1]


def test_search_and_pmax_category_detail_reconciles_without_event_ids():
    p=provider();queries=[]
    source={'rows':[{'campaign_id':'1','ad_id':'10','date':'2026-10-01','channel':'SEARCH','spend':100},
                    {'campaign_id':'2','asset_group_id':'20','date':'2026-10-01','channel':'PERFORMANCE_MAX','spend':200}],
            'campaign_rows':[{'campaign_id':'1','date':'2026-10-01','conversions':5160.09},
                             {'campaign_id':'2','date':'2026-10-01','conversions':175}]}
    def budget(a,*args):
        assert a['google_booking_category']=='BOOK_APPOINTMENT'
        return copy.deepcopy(source)
    p.fetch_budget=budget
    def query(a,sql):
        queries.append(sql);asset='FROM asset_group ' in sql
        return [{'campaign':{'id':'2' if asset else '1'},'adGroupAd':{'ad':{'id':'10'}},'assetGroup':{'id':'20'},
                 'segments':{'date':'2026-10-01','conversionActionCategory':'BOOK_APPOINTMENT'},
                 'metrics':{'conversions':175 if asset else 5160.09,'allConversions':99999}}]
    p.query=query
    r=p.fetch_booking_model({'platform':'google','google_action_ids':[]},date(2026,10,1),date(2026,11,18))
    assert sum(v['conversions'] for v in r['rows'])==5335.09
    assert r['category_reconciled'] is True and len(queries)==2
    assert all('BOOK_APPOINTMENT' in q and 'metrics.all_conversions' not in q for q in queries)
    audit=event_audit(r,r['rows'],{'platform':'google'},date(2026,10,1),date(2026,11,18))
    assert audit['status']=='checked' and audit['category']=='BOOK_APPOINTMENT'


def test_category_bypasses_obsolete_event_timelines_without_changing_settings():
    settings={'festival_model':{'booking_timelines':{'g':[{'old':'unused'}]}}}
    before=copy.deepcopy(settings)
    account={'platform':'google','google_booking_category':'BOOK_APPOINTMENT'}
    result=model_segments(settings,{'id':'g'},account,date(2026,6,2),date(2026,7,19))
    assert len(result)==1 and result[0][3] is True and settings==before


def test_wrong_category_or_unreconciled_source_is_not_marked_checked():
    rows=[{'campaign_id':'1','ad_id':'10','date':'2026-06-02','conversions':2}]
    audit=event_audit({'booking_category':'BOOK_APPOINTMENT','category_reconciled':False},rows,{'platform':'google'},date(2026,6,2),date(2026,7,19))
    assert audit['status']=='needs_review'
