from decimal import Decimal
from xml.etree import ElementTree as ET
import pandas as pd
import pytest
from mori.region_board import scope_rows, board_html, board_svg, visible_rows
from test_region_reports import row


def test_switch_recalculates_denominators_and_weighted_cpa_without_mutating_source():
    f=pd.DataFrame([row(name='桃園',spend=100,conversions=2),row(name='新竹',spend=300,conversions=3),
        row('google','桃園',900,18),row('google','全門店',100,2)])
    original=f.copy(deep=True)
    for choice,spend,bookings,share in [('雙平台',1000,20,Decimal(1000)/1400),('Meta',100,2,Decimal('.25')),('Google',900,18,Decimal('.9'))]:
        result=scope_rows(f,choice)
        r=next(r for r in result if r['region']=='桃園')
        assert r['spend']==spend and r['bookings']==bookings and r['cpa']==Decimal(spend)/bookings
        assert r['spend_share']==share
        assert sum(r['booking_share'] for r in result if r['booking_share'] is not None)==pytest.approx(Decimal(1))
    pd.testing.assert_frame_equal(f,original)


def test_failed_platform_only_blocks_its_own_view_and_combined():
    f=pd.DataFrame([row('google','桃園',100,2),row('google','其他',50,0)])
    assert all(r['spend_share'] is None for r in scope_rows(f,'雙平台',{'meta'}))
    assert all(r['spend_share'] is None for r in scope_rows(f,'Meta',{'meta'}))
    r=next(r for r in scope_rows(f,'Google',{'meta'}) if r['region']=='桃園')
    assert r['spend_share']==Decimal(100)/150
    assert r['booking_share']==1 and r['cpa']==50


def test_zero_unknown_and_currency_shares_never_become_fake_zero_or_cross_currency():
    f=pd.DataFrame([row('google','桃園',0,0),row('google','新竹',100,None)])
    f.loc[1,'currency']='USD'
    rows=scope_rows(f,'Google')
    a=next(r for r in rows if r['currency']=='TWD' and r['region']=='桃園')
    assert a['spend']==0 and a['bookings']==0 and a['cpa'] is None
    assert a['spend_share'] is None and a['booking_share'] is None
    b=next(r for r in rows if r['currency']=='USD' and r['region']=='新竹')
    assert b['spend_share']==1 and b['booking_share'] is None


def test_board_and_image_include_all_figures_without_hover_and_escape_text():
    rows=scope_rows(pd.DataFrame([row('google','桃園',100,2)]),'Google')
    html=board_html(rows,'Google','TWD')
    assert '$100' in html and '100.0%' in html and '$50' in html and '2<em> 組' in html
    assert 'title=' not in html and '全門店' in html and '無符合廣告' in html
    svg=board_svg(rows,'Google','TWD','<script>','2026-01-01 2026-01-07'.split())
    ET.fromstring(svg)
    assert '&lt;script&gt;' in svg and '100.0%' in svg and '$50' in svg and '2026-01-01' in svg
    assert len(visible_rows(rows))==7
    assert 'TWD' not in html and 'TWD' not in svg
    assert all(zone in html and zone in svg for zone in ['北區','中區','南區'])


def test_zone_totals_are_exact_weighted_and_do_not_distribute_all_store():
    from mori.region_board import zone_groups,zone_total
    rows=scope_rows(pd.DataFrame([row(name='桃園',spend=100,conversions=1),row(name='新竹',spend=900,conversions=3),row(name='全門店',spend=1000,conversions=2)]))
    groups=dict(zone_groups(rows))
    north=zone_total(groups['北區'])
    assert north['spend']==1000 and north['bookings']==4 and north['cpa']==250
    assert north['spend_share']==Decimal('.5')
    assert zone_total(groups['全門店與其他'])['spend']==1000
    assert zone_total(groups['中區'])['spend'] is None
    rows=scope_rows(pd.DataFrame([row('google','桃園',100,1)]),'雙平台',{'meta'})
    assert zone_total(dict(zone_groups(rows))['北區'])['spend'] is None
