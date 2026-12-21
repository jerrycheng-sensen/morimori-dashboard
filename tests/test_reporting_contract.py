"""Synthetic fixtures: shared Google booking contract across UI, edits and alerts."""
from datetime import datetime
from copy import deepcopy
import pytest
from mori.core import AppError, TAIPEI, conversion_ready, default_settings, validate_settings
from mori.accounts import save_account, account_label
from mori.runner import check_rules, conversion_label
from mori.providers import GoogleProvider


def account():
    return {'key':'g','name':'Synthetic Google','platform':'google','account_id':'123',
            'google_conversion_mode':'selected','google_action_ids':[],
            'google_booking_category':'BOOK_APPOINTMENT'}


def test_category_ready_without_legacy_event_ids_and_edit_preserves_contract():
    a = account()
    settings = default_settings()
    settings['accounts'] = [a]
    before = deepcopy(settings)
    assert conversion_ready(a)
    updated = save_account(settings, {'key':'g','platform':'google','account_id':'123','name':'Renamed'})
    assert updated['accounts'][0]['google_booking_category'] == 'BOOK_APPOINTMENT'
    assert '預約類別' in account_label(updated['accounts'][0])
    assert 'conversions' in conversion_label(a) and 'all_conversions' not in conversion_label(a)
    assert settings == before


def test_unknown_category_rejected():
    settings = default_settings()
    settings['accounts'] = [{**account(),'google_booking_category':'OTHER'}]
    with pytest.raises(AppError, match='預約類別'):
        validate_settings(settings)


def test_alert_reads_same_booking_category_as_overview_not_all_conversions():
    a = account()
    settings = default_settings()
    settings['accounts'] = [a]
    settings['rules'] = [{'id':'r','name':'Synthetic rule','account_key':'g','enabled':True,
        'level':'campaign','period_days':1,'minimum_spend':10,'cpa_threshold':20,'notify_zero':True}]
    queries = []
    p = GoogleProvider({'GOOGLE_CLIENT_ID':'synthetic','GOOGLE_CLIENT_SECRET':'synthetic','GOOGLE_REFRESH_TOKEN':'synthetic'})
    def query(acct, sql):
        queries.append(sql)
        assert acct['google_booking_category'] == 'BOOK_APPOINTMENT'
        if 'FROM customer' in sql:
            return [{'customer':{'currencyCode':'TWD','timeZone':'Asia/Taipei'}}]
        if 'BOOK_APPOINTMENT' in sql:
            return [{'campaign':{'id':'1'},'segments':{'date':'2026-12-20','conversionActionCategory':'BOOK_APPOINTMENT'},
                     'metrics':{'conversions':2.5,'allConversions':900}}]
        return [{'campaign':{'id':'1','name':'Synthetic Search','advertisingChannelType':'SEARCH'},
                 'segments':{'date':'2026-12-20'},'metrics':{'costMicros':'100000000','conversions':800}}]
    p.query = query
    found, errors = check_rules(settings, {}, datetime(2026,12,21,9,tzinfo=TAIPEI), lambda *_:p)
    assert not errors and len(found) == 1
    assert found[0]['conversions'] == 2.5 and found[0]['cpa'] == 40
    assert 'all_conversions' not in '\n'.join(queries)
