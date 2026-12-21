"""Region attribution conserves totals and never substitutes another name field."""
from decimal import Decimal
from period_fixtures import with_period_audit
import json
import pandas as pd
import pytest
from mori.region_reports import region_for, summaries, region_bundle, name_mapping, REGION_ORDER


def row(platform='meta', name='桃園', spend=100, conversions=2, **extra):
    return dict(account_key=platform, platform=platform, currency='TWD', date='2026-10-01',
        campaign_id='1', campaign_name=name if platform=='google' else '高雄',
        adset_id='2', adset_name=name if platform=='meta' else '台南',
        ad_id='3', ad_name='新北', channel='META' if platform=='meta' else 'SEARCH',
        spend=spend, conversions=conversions, clicks=10, impressions=1000, **extra)


@pytest.mark.parametrize('region', REGION_ORDER[:7])
@pytest.mark.parametrize('platform', ['meta','google'])
def test_platform_specific_names(region,platform):
    assert region_for(row(platform, '轉換｜'+region+'｜新客'))==region


def test_ambiguous_missing_unverified_and_nonregion_names_are_separate():
    assert region_for(row(name='桃園新竹'))=='多地區／待確認'
    assert region_for(row(name='台中全門店'))=='多地區／待確認'
    assert region_for(row(name='全門店全門店'))=='全門店'
    assert region_for(row(name='再行銷'))=='未分類'
    for missing in (None, '', float('nan'), pd.NA):
        assert region_for(row(name=missing))=='名稱待核對'
    assert region_for(row(names_verified=False,verified_name_fields=['ad_name']))=='名稱待核對'
    assert region_for(row(names_verified=False,verified_name_fields=['adset_name']))=='桃園'
    assert region_for({'platform':'other','campaign_name':'新北'})=='未分類'


def test_weighted_cpa_exact_cost_and_raw_bookings_conserve_totals_once():
    frame=pd.DataFrame([row(spend=1,conversions=1,spend_raw='100.123456789',conversion_raw='1.25'),
        row(spend=900,conversions=9,spend_raw='900',conversion_raw='9.75'),
        row('google','桃園',300,3,spend_raw='300',conversion_raw='3.5'),
        row(name='全門店',spend=100),row(name='桃園新竹',spend=200),row(name='再行銷',spend=50)])
    before=frame.copy(deep=True)
    totals,split=summaries(frame)
    d={r['region']:r for r in totals}
    assert d['桃園']['spend']==Decimal('1300.123456789')
    assert d['桃園']['bookings']==Decimal('14.5')
    assert d['桃園']['cpa']==Decimal('1300.123456789')/Decimal('14.5')
    assert sum(r['spend'] for r in totals if r['spend'] is not None)==Decimal('1650.123456789')
    assert sum(r['spend_share'] for r in totals if r['spend_share'] is not None)==pytest.approx(Decimal(1))
    assert d['新竹']['spend'] is None  # Shared ad costs are never allocated to both cities.
    assert d['新北']['status']=='no_matching_ads'
    pd.testing.assert_frame_equal(frame,before)


def test_failed_platform_blocks_combined_but_preserves_successful_platform_and_unknown():
    frame=pd.DataFrame([row('google','台南',100,0),row('google','高雄',100,None)])
    totals,split=summaries(frame,{'meta'})
    assert all(r['spend'] is None and r['spend_share'] is None and r['status']=='partial' for r in totals)
    assert all(r['spend'] is None for r in split if r['platform']=='meta')
    assert next(r for r in split if r['platform']=='google' and r['region']=='台南')['bookings']==0
    assert next(r for r in split if r['platform']=='google' and r['region']=='台南')['cpa'] is None
    assert next(r for r in split if r['platform']=='google' and r['region']=='高雄')['bookings'] is None


def test_currencies_and_mapping_dedup_are_isolated():
    f=pd.DataFrame([row(),row('google')])
    f.loc[1,'currency']='USD'
    totals,_=summaries(f)
    assert {r['currency'] for r in totals}=={'USD','TWD'}
    mapping=name_mapping(pd.concat([f,f]))
    assert len(mapping)==2
    assert {r['source_field'] for r in mapping}=={'adset_name','campaign_name'}


def test_export_includes_classified_details_exact_daily_summary_and_safe_fields():
    from mori.report_exports import csv_bytes, xlsx_bytes, json_bytes
    f=pd.DataFrame([row(name='桃園 user@example.com',spend_raw='100.123456789',conversion_raw='2.25')])
    source=with_period_audit({'rows':f.to_dict('records')},('2026-10-01','2026-10-01'))
    report=region_bundle(f,{},'all',('2026-10-01','2026-10-01'),{'keys':['meta'],'at':'now','reports':[source]})
    assert report['metadata']['region_read_complete']
    assert report['tables']['daily_ads'][0]['region']=='桃園'
    exact=next(r for r in report['tables']['regional_summary'] if r['region']=='桃園')
    assert exact['spend']=='100.123456789' and exact['bookings']=='2.25'
    assert 'user@example.com' not in json_bytes(report).decode()
    assert 'region_daily_summary' in report['tables']
    assert csv_bytes(report).startswith(b'\xef\xbb\xbf')
    assert xlsx_bytes(report).startswith(b'PK')


def test_project_region_view_uses_loaded_snapshot_and_switches_chart_without_api():
    from streamlit.testing.v1 import AppTest
    import altair as alt
    app=AppTest.from_string('''
import streamlit as st
from mori.overview_home import render_workspace
st.session_state.overview_report_mode='地區成效'
st.session_state.chart_specs=[]
old=st.vega_lite_chart
def capture(*args,**kwargs):
    st.session_state.chart_specs.append(kwargs['spec'])
    return old(*args,**kwargs)
st.vega_lite_chart=capture
try:
    render_workspace(st.session_state.view,['meta'],('2026-10-01','2026-10-01'),{}, {'meta':'Meta'}, {'meta':{'platform':'meta'}})
finally:
    st.vega_lite_chart=old
''')
    app.session_state['view']={'at':'2026-10-02T09:00:00+08:00','period':('2026-10-01','2026-10-01'),
        'keys':['meta'],'loaded_keys':['meta'],'reports':[{'account_key':'meta','currency':'TWD','rows':[row()]}]}
    app.run(timeout=20)
    assert not app.exception
    assert any('地區成效' in x.value for x in app.markdown)
    assert any('Meta 花費' in x.value.columns for x in app.dataframe)
    snapshot=app.session_state['view'].copy()
    assert any('mori-region-board' in str(x.proto) for x in app.get('html'))
    for choice,key in [('Meta','meta'),('Google','google'),('雙平台','combined')]:
        app.button(key='region_platform_'+key).click().run(timeout=20)
        assert app.session_state['region_platform']==choice
        assert not app.exception and app.session_state['view']==snapshot
    assert not app.session_state['chart_specs']
    assert len(app.get('download_button')) >= 3
    holder=app.session_state['region_export_deferred'][1]
    assert holder.report is None
    assert b'regional_summary' in holder.data('CSV')
