"""Mori overview: native Streamlit controls with a modern dashboard layout."""
from __future__ import annotations

import html
import io
import base64
from pathlib import Path
from decimal import Decimal
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from mori.core import TAIPEI
from mori.runner import conversion_label
from mori.money_display import money_metric, money_html, money_text, money_table, styled_money_frame

PLATFORMS = {'meta': 'Meta', 'google': 'Google Ads'}

from mori.design_system import stylesheet, page_header

CSS = stylesheet()


def filter_rows(df, project=None, query='', channels=None):
    result = df.copy()
    if project:
        from mori.project_matching import matches
        mask = result.apply(lambda row: row.get('account_key') == project['account_key'] and matches(project, row), axis=1)
        result = result[mask]
    if channels is not None:
        result = result[result.channel.isin(channels)]
    if query.strip():
        result = result[result.campaign_name.fillna('').str.contains(query.strip(), case=False, regex=False)]
    return result


def totals(part):
    complete = part.conversions.notna().all()
    bookings = float(part.conversions.sum()) if complete else None
    spend = sum((Decimal(str(r.get('spend_raw') if pd.notna(r.get('spend_raw')) else r['spend'])) for r in part.to_dict('records')), Decimal(0))
    return {'spend': spend, 'bookings': bookings,
            'cpa': spend / Decimal(str(bookings)) if bookings and bookings > 0 else None,
            'clicks': float(part.clicks.sum())}


def summary_table(df, names):
    rows = []
    for (key, platform, cid, name, currency), part in df.groupby(
            ['account_key', 'platform', 'campaign_id', 'campaign_name', 'currency'], dropna=False):
        metrics = totals(part)
        impressions, clicks = part.impressions.sum(), part.clicks.sum()
        rows.append({'平台': PLATFORMS.get(platform, platform), '帳號': names.get(key, key),
                     '活動 ID': cid, '活動': name, '幣別': currency, '花費': metrics['spend'],
                     '訂位': metrics['bookings'], 'CPA': metrics['cpa'], '曝光': impressions,
                     '點擊': clicks, 'CTR %': 100 * clicks / impressions if impressions else None,
                     'CPC': metrics['spend'] / Decimal(str(clicks)) if clicks else None})
    return pd.DataFrame(rows)


def trend_data(part, field):
    # Missing conversion measurements remain null, including partially missing days.
    groups = part.groupby('date')[field]
    values = groups.apply(lambda x: x.sum() if x.notna().all() else None)
    return values.rename('value').reset_index()


def chart_spec(title, color, money=False, platform='combined'):
    money_format = '$,.0f' if platform == 'meta' else '$,.2f'
    return {
        'height': 215,
        'layer': [
            {'mark': {'type': 'area', 'color': color, 'opacity': .09, 'interpolate': 'linear'}},
            {'mark': {'type': 'line', 'color': color, 'strokeWidth': 2.6}},
        ],
        'encoding': {
            'x': {'field': 'date', 'type': 'temporal', 'title': None,
                  'axis': {'format': '%m/%d', 'grid': False, 'labelAngle': 0, 'tickCount': 6}},
            'y': {'field': 'value', 'type': 'quantitative', 'title': None,
                  'scale': {'zero': True}, 'axis': {'format': money_format if money else ',.1~f', 'tickCount': 4}},
            'tooltip': [{'field': 'date', 'type': 'temporal', 'title': '日期', 'format': '%Y/%m/%d'},
                        {'field': 'value', 'type': 'quantitative', 'title': title, 'format': money_format if money else ',.2f'}],
        },
        'config': {'font': 'Microsoft JhengHei', 'view': {'stroke': None}, 'axis': {'domain': False, 'ticks': False,
                   'gridColor': '#edf1ee', 'labelColor': '#7d8b82', 'labelPadding': 10},
                   'background': 'transparent'},
    }


def previous_period(period):
    start, end = map(lambda d: date.fromisoformat(str(d)), period)
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)


def overview_controls(names, settings=None):
    st.html(stylesheet())
    st.markdown(page_header('廣告成效','投入、訂位與預算，一頁掌握。','MORI / PERFORMANCE'), unsafe_allow_html=True)
    with st.container(key='overview_query'):
        from mori.overview_data import project_groups
        groups = project_groups(settings or {})
        pending = st.session_state.pop('overview_pending_project', None)
        if pending in groups:
            st.session_state.overview_query_project = pending
            st.session_state.overview_period_preset = '專案完整走期'
        options = ['all', *groups]
        if st.session_state.get('overview_query_project', 'all') not in options:
            st.session_state.overview_query_project = 'all'
        a, b, c, d = st.columns([2.2, 1.3, 1, .9], vertical_alignment='bottom')
        selected = a.selectbox('專案', options, format_func=lambda k: '全部帳號成效' if k == 'all' else groups[k]['name'], key='overview_query_project')
        presets = ['近 7 天', '昨天', '近 30 天', '近 90 天', '本月', '專案完整走期', '自訂日期']
        preset = b.selectbox('查詢期間', presets, key='overview_period_preset')
        read = c.button('讀取數據', type='primary', icon=':material/refresh:', key='overview_read',width='stretch')
        with d.popover('查詢設定', icon=':material/tune:', width='stretch'):
            keys = st.multiselect('廣告帳號', list(names), default=list(names), format_func=names.get, key='overview_accounts')
            compare = st.checkbox('與前期比較', value=True, help='與前一個相同天數期間比較。', key='overview_compare')
            st.toggle('含服務費與稅', value=False, key='overview_cash')
            st.caption('預設為後台未稅花費；Meta 另計儲值費及稅，Google 另計稅。')
        st.session_state.overview_query_has_cash = True
        today = datetime.now(TAIPEI).date()
        yesterday = today - timedelta(days=1)
        if preset == '專案完整走期' and selected != 'all':
            plans = groups[selected]['plans']
            period = (date.fromisoformat(min(p['start'] for p in plans)), min(today, date.fromisoformat(max(p['end'] for p in plans))))
            keys = [k for k in keys if k in {p['account_key'] for p in plans}]
        elif preset == '專案完整走期':
            st.info('請先選擇專案；目前暫列近 7 天。')
            period = (today-timedelta(days=7), yesterday)
        elif preset == '自訂日期':
            period = st.date_input('查詢區間（依各廣告帳號時區）', (today-timedelta(days=7), yesterday), max_value=today, key='overview_custom_period')
        else:
            start = yesterday if preset == '昨天' else today.replace(day=1) if preset == '本月' else today-timedelta(days=90 if preset == '近 90 天' else 30 if preset == '近 30 天' else 7)
            period = (start, max(start, yesterday))
        if len(period) == 2:
            days = (period[1] - period[0]).days + 1
            st.caption(f'{period[0]:%Y/%m/%d} — {period[1]:%Y/%m/%d} · {days} 天 · {len(keys)} 個帳號')
    return keys, period, compare, read


def report_frame(reports):
    columns = ['account_key', 'platform', 'date', 'campaign_id', 'campaign_name', 'channel', 'currency',
               'spend', 'conversions', 'impressions', 'clicks']
    rows = [row for report in reports for row in report['rows']]
    return pd.DataFrame(rows) if rows else pd.DataFrame(columns=columns)


def project_slice(df, plans, period):
    from mori.overview_data import project_slice as shared_slice
    return shared_slice(df, plans, period)


def metric_delta(current, previous, lower=False):
    if current is None or previous is None:
        return '尚無可比較資料', 'neutral'
    if previous == 0:
        return ('前期為 0，無法計算升降' if current else '與前期相同'), 'neutral'
    change = (Decimal(str(current)) / Decimal(str(previous)) - 1) * 100
    if abs(change) < Decimal('.05'):
        return '與前期持平', 'neutral'
    favorable = change < 0 if lower else change > 0
    return f'{"下降" if change < 0 else "上升"} {abs(change):.1f}% · 對比前期', ('good' if favorable else 'attention') if lower else 'neutral'


def number_html(value):
    if value is None:
        return '—'
    text = f'{value:,.2f}'.rstrip('0').rstrip('.')
    if '.' in text:
        integer, fraction = text.split('.')
        return integer + '<span class="overview-fraction">.' + fraction + '</span>'
    return text


def render_kpis(part, previous=None, incomplete=False, comparison=False):
    currencies = list(part.currency.dropna().unique())
    if len(currencies) > 1:
        st.warning('查詢結果包含不同幣別，以下按幣別分開呈現，不直接加總金額。')
    for currency in currencies or ['TWD']:
        current = part[part.currency == currency]
        metrics = totals(current)
        before = totals(previous[previous.currency == currency]) if previous is not None else {}
        platform = 'meta' if set(current.platform.unique()) == {'meta'} else 'combined'
        if currency != 'TWD':
            st.write('帳號幣別：' + currency)
        with st.container(key='overview_kpis_' + str(currency)):
            for col, label, key, monetary in zip(st.columns(3), ['廣告花費', '平台回報訂位', '訂位 CPA'], ['spend', 'bookings', 'cpa'], [True, False, True]):
                value = None if incomplete else metrics[key]
                content = money_html(value, platform) if monetary else number_html(value)
                delta, kind = metric_delta(value, before.get(key), key == 'cpa') if comparison else ('按各平台指定的訂位事件統計' if key == 'bookings' else '廣告花費 ÷ 平台回報訂位' if key == 'cpa' else '未含服務費與稅', 'neutral')
                if incomplete:
                    delta, kind = '資料尚未完整，不以部分數字當成總計', 'attention'
                col.markdown(f'<article class="overview-kpi"><div class="overview-kpi-label">{label}</div><div class="overview-kpi-value">{content}</div><div class="overview-delta {kind}">{delta}</div></article>', unsafe_allow_html=True)


def platform_logo(platform):
    path = Path(__file__).resolve().parents[1] / 'assets' / ('meta-logo.svg' if platform == 'meta' else 'google-ads-logo.svg')
    data = base64.b64encode(path.read_bytes()).decode()
    return f'<img alt="{PLATFORMS[platform]} Logo" src="data:image/svg+xml;base64,{data}">'


def render_report(view, keys, period, settings, names, account_by_key):
    st.html(stylesheet())
    with st.container(key='overview_workspace'):
        from mori.overview_workspace import render_workspace
        render_workspace(view, keys, period, settings, names, account_by_key)


OVERVIEW_CSS = CSS
