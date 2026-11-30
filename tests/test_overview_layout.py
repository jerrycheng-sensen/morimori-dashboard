"""Reconcile the four composition panels and validate the actual chart grammar."""
import base64
import re
from decimal import Decimal
import pandas as pd
from streamlit.testing.v1 import AppTest
import altair as alt
from mori.overview_presenter import compositions, composition_card


def sample():
    return pd.DataFrame([
        dict(platform='meta',currency='TWD',date='2026-10-01',campaign_name='曝光',spend=20,conversions=2,clicks=10,impressions=100),
        dict(platform='meta',currency='TWD',date='2026-10-01',campaign_name='轉換',spend=60,conversions=6,clicks=10,impressions=100),
        dict(platform='meta',currency='TWD',date='2026-10-01',campaign_name='未命名',spend=20,conversions=2,clicks=10,impressions=100),
        dict(platform='google',currency='TWD',date='2026-10-01',channel='SEARCH',spend=100,conversions=Decimal('7.25'),clicks=10,impressions=100),
        dict(platform='google',currency='TWD',date='2026-10-01',channel='PERFORMANCE_MAX',spend=100,conversions=Decimal('2.75'),clicks=10,impressions=100)])


def test_four_compositions_reconcile_and_keep_unknown_types_and_fractional_google_bookings():
    html=compositions(sample(),{'meta':False,'google':False},budget=250,spend=300,period_complete=True)
    assert html.count('class="mori-composition-card"')==4
    assert '待分類' in html and '7.25' in html and '2.75' in html
    assert '120%' in html and '超出' in html
    images=re.findall('src="data:image/svg\\+xml;base64,([^"]+)',html)
    assert len(images)==4
    for encoded in images:
        svg=base64.b64decode(encoded).decode()
        shares=[Decimal(v) for v in re.findall('stroke-dasharray="([0-9.]+) ',svg)]
        assert abs(sum(shares)-100)<Decimal('0.00000001')
    assert '平台回報' in html


def test_incomplete_or_zero_composition_never_claims_a_complete_split():
    html=composition_card('訂位',[('Meta',10,'#0866FF'),('Google',None,'#D99A00')])
    assert '暫不畫占比' in html and 'base64' not in html
    assert '100%' not in html and 'None' not in html
    assert '總量為 0' in composition_card('訂位',[('Meta',0,'#0866FF')])


def test_default_trends_have_separate_units_and_labelled_average_rules_with_valid_vega_lite():
    app=AppTest.from_string("""
import streamlit as st
from mori.overview_home import trend_chart
original=st.vega_lite_chart
st.session_state.chart_specs=[]
def capture(*args,**kwargs):
    st.session_state.chart_specs.append(kwargs['spec'])
    return original(*args,**kwargs)
st.vega_lite_chart=capture
try:
    trend_chart(st.session_state.frame,None,False,benchmarks=st.session_state.history)
finally:
    st.vega_lite_chart=original
""")
    app.session_state['frame']=sample()
    app.session_state['history']={'projects':[dict(id='a',name='檔期',platform='meta',currency='TWD',
        start='2026-10-01',end='2026-10-01',days=1,units=[('m','ad','1','2026-10-01')],
        metrics=dict(spend=100,bookings=10,clicks=30,impressions=300))]}
    app.run()
    assert not app.exception
    specs=app.session_state['chart_specs']
    assert len(specs)==2
    assert specs[0]['title']['text'].startswith('廣告花費')
    assert specs[1]['title']['text'].startswith('廣告訂位')
    for spec in specs:
        assert all(l['mark']['type']!='area' for l in spec['layer'])
        assert '歷史平均' in str(spec)
        assert spec['autosize']['type']=='fit-x'
        alt.LayerChart.from_dict(spec,validate=True)
    app.selectbox(key='overview_trend_metric').set_value('cpa').run()
    assert not app.exception
    single=app.session_state['chart_specs']
    assert len(single)==1
    alt.LayerChart.from_dict(single[0],validate=True)
