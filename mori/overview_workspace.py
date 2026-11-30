"""Decision-first overview. Navigation only reuses the loaded API snapshot."""
import html
import io
from datetime import datetime
from decimal import Decimal

import pandas as pd
import streamlit as st

from mori.core import TAIPEI
from mori.design_system import section_heading
from mori.money_display import money_html, money_text, money_table
from mori.overview_tables import (campaign_shares, performance_rows, budget_settings,
                                  basic_demand_rows, result_metric, numeric)
from mori.overview_data import (activity_type, strategy, metrics, divide, known_sum,
                                project_groups, project_slice, reach_for,
                                adjusted_budget, ownership_audit)

PLATFORMS = {'meta': 'Meta', 'google': 'Google Ads'}


def number(value):
    return '未取得' if value is None else f'{value:,.2f}'.rstrip('0').rstrip('.')


def rate(value):
    return '未取得' if value is None else f'{value * 100:.2f}%'


def unit_cost(value):
    return money_text(value, 'google')


def card(column, title, value, note, money=False, platform='combined', focus=False):
    shown = money_html(value, platform) if money else html.escape(number(value))
    column.markdown('<article class="mori-overview-card' + (' focus' if focus else '') + '"><div class="mori-overview-label">' + html.escape(title) +
                    '</div><div class="mori-overview-value">' + shown + '</div><p>' + html.escape(note) + '</p></article>', unsafe_allow_html=True)


def heading(title, description):
    st.markdown(section_heading(title, description), unsafe_allow_html=True)


def search_shares(frame, reports):
    """Compatibility wrapper for the original daily-share table."""
    return campaign_shares(frame, reports)


def type_panel(frame, platform, reports, period, cash, cfg):
    part = frame[frame.platform == platform].copy()
    if part.empty:
        st.info(PLATFORMS[platform] + ' 此區間沒有符合資料。')
        return
    part['_type'] = [activity_type(r) for r in part.to_dict('records')]
    types = ['曝光', '流量', '互動', '轉換'] if platform == 'meta' else ['搜尋', 'PMAX']
    if any(t not in types for t in part['_type']):
        types.append('待分類' if platform == 'meta' else '其他')
    heading('Meta｜四大核心效益' if platform == 'meta' else 'Google｜搜尋與 PMAX',
            '按活動目的評估成果；每類都保留訂位作為補充。' if platform == 'meta' else '先看訂位與 CPA，再看需求承接及素材群組。')
    total = metrics(part, cash, cfg)
    total_reach = reach_for(part, reports, period) if platform == 'meta' else None
    platform_summary = {'平台': PLATFORMS[platform], '花費': total['spend'], '訂位': total['bookings'],
                        'CPA': total['cpa'], '曝光': total['impressions'], '點擊': total['clicks'],
                        'CTR': total['ctr'], 'CPC': total['cpc']}
    if platform == 'meta':
        platform_summary.update({'觸及人數': total_reach,
            '頻率': divide(total['impressions'], numeric(total_reach)), 'CPM': total['cpm'],
            '連外點擊': total['outbound_clicks'], '連外 CTR': total['outbound_ctr']})
    metric_table([platform_summary])
    denom = metrics(part, cash, cfg)['spend']
    # Two columns remain legible on a laptop; native columns stack on phones.
    for offset in range(0, len(types), 2):
        for col, kind in zip(st.columns(2), types[offset:offset + 2]):
            scope = part[part['_type'] == kind]
            with col, st.container(border=True):
                st.markdown('### ' + kind)
                if scope.empty:
                    st.caption('此期間沒有這一類廣告')
                    continue
                m = metrics(scope, cash, cfg)
                st.caption('投入 ' + money_text(m['spend'], platform) + ' · 占平台 ' + rate(divide(m['spend'], denom)))
                if kind == '曝光':
                    reach = reach_for(scope, reports, period)
                    st.metric('觸及人數', number(reach))
                    st.write('曝光 ' + number(m['impressions']) + ' · CPM ' + unit_cost(m['cpm']))
                    st.caption('頻率 ' + number(divide(m['impressions'], Decimal(str(reach)) if reach is not None else None)))
                    if reach is None:
                        st.caption('觸及須同範圍整段查詢；未取得時不加總每日或各活動人數。')
                elif kind == '流量':
                    st.metric('到達頁面瀏覽', number(m['landing']))
                    st.write('每次到達 ' + unit_cost(m['landing_cost']) + ' · 到達率 ' + rate(m['landing_rate']))
                    st.caption('連結點擊 ' + number(m['clicks']) + ' · 連結 CPC ' + unit_cost(m['cpc']))
                    st.caption('連外點擊 ' + number(m['outbound_clicks']) + ' · 連外 CTR ' + rate(m['outbound_ctr']))
                elif kind == '互動':
                    label, result, result_cost = result_metric(scope, m, reach_for(scope, reports, period))
                    st.metric(label, number(result))
                    st.write('每次成果成本 ' + unit_cost(result_cost))
                    st.caption('影片 ThruPlay ' + number(known_sum(scope, 'video_thruplays')) + '；影片與貼文互動分開，不相加。')
                else:
                    st.metric('平台回報訂位', number(m['bookings']))
                    st.write('訂位 CPA ' + unit_cost(m['cpa']))
                    st.caption('點擊 ' + number(m['clicks']) + ' · CPC ' + unit_cost(m['cpc']))
                if platform == 'google':
                    st.caption('曝光 ' + number(m['impressions']) + ' · 點閱率 ' + rate(m['ctr']))
                if platform == 'meta' and kind != '曝光':
                    reach = reach_for(scope, reports, period)
                    st.caption('觸及 ' + number(reach) + ' · 頻率 ' + number(divide(m['impressions'], numeric(reach)))
                               + ' · CPM ' + unit_cost(m['cpm']))
                if kind in ('曝光', '流量', '互動'):
                    st.caption('補充：訂位 ' + number(m['bookings']) + ' · CPA ' + unit_cost(m['cpa']))
    chosen = st.radio(PLATFORMS[platform] + ' 深入查看', ['全部', *types], horizontal=True, key='overview_type_' + platform)
    detail = part if chosen == '全部' else part[part['_type'] == chosen]
    purposes = sorted({strategy(r) for r in detail.to_dict('records')})
    purpose = st.selectbox('投放用途', ['全部', *purposes], key='overview_strategy_' + platform)
    if purpose != '全部':
        detail = detail.loc[[strategy(r) == purpose for r in detail.to_dict('records')]]
    with st.expander(PLATFORMS[platform] + ' 配置、策略分組與活動明細', expanded=chosen != '全部'):
        scope = detail.copy()
        scope['_strategy'] = [strategy(r) for r in scope.to_dict('records')]
        rows = []
        for (kind, group), values in scope.groupby(['_type', '_strategy']):
            m = metrics(values, cash, cfg)
            rows.append({'類型': kind, '投放分組': group, '花費': m['spend'], '占平台預算': rate(divide(m['spend'], denom)),
                         '訂位': number(m['bookings']), 'CPA': m['cpa'], '曝光': number(m['impressions']),
                         '點擊': number(m['clicks']), 'CTR': rate(m['ctr'])})
        if rows:
            money_table(st, pd.DataFrame(rows), [platform] * len(rows), {'花費', 'CPA'}, unit_columns={'CPA'})
        if platform == 'meta':
            st.caption('策略按活動／群組名稱標示；新客投放不等於已證明是首次用餐的顧客。指定配置為曝光20%、流量5%、互動5%、新客轉換25%、再行銷轉換45%，上表為實際配置。')
            st.caption('四類以平台活動目標辨識；缺少目標時只採用明確的活動名稱前綴，其餘保留待分類。')
        else:
            shares = campaign_shares(scope, reports, period)
            if shares:
                st.markdown('**活動整段曝光占比**')
                metric_table(shares)
            else:
                st.caption('此範圍尚無可套用的整段曝光占比。部分廣告／素材群組不挪用整個活動占比。')
            with st.expander('每天的搜尋曝光與流失占比'):
                metric_table(campaign_shares(scope, reports))
            st.caption('占比直接使用平台回傳的同範圍數值，不平均每日百分比。PMAX 預算流失占比為不適用，其餘未回傳欄位顯示未取得。')
        render_detail(scope, cash, cfg, platform, reports, period)


def metric_table(rows, key=None):
    """Sortable numeric cells with consistent units; blanks remain explicit."""
    if not rows:
        st.caption('此範圍沒有可顯示的資料。')
        return
    data = pd.DataFrame(rows)
    config = {}
    ratios = {'CTR', '連外 CTR'}
    counts = {'曝光', '曝光次數', '點擊', '點擊次數', '連結點擊次數', '觸及人數',
              '連外點擊', '連外點擊次數', '全部點擊次數', '連結頁面瀏覽次數', '購買次數'}
    meta_only = '平台' in data and set(data['平台']) == {'Meta'}
    for field in data:
        if data[field].isna().all():
            data[field] = '未取得'
            config[field] = st.column_config.TextColumn(field)
            continue
        if field in ratios:
            data[field] = data[field].map(lambda v: float(v) * 100 if pd.notna(v) else None)
            config[field] = st.column_config.NumberColumn(field, format='%.2f%%')
        elif any(isinstance(v, Decimal) for v in data[field]):
            data[field] = data[field].map(lambda v: float(v) if pd.notna(v) else None)
            is_money = any(s in field for s in ('花費', '成本', 'CPA', 'CPC', 'CPM', '預算')) and '比例' not in field
            money_format = '$%.0f' if meta_only and '花費' in field else '$%.2f'
            config[field] = st.column_config.NumberColumn(field,
                format=money_format if is_money else '%.0f' if field in counts or (meta_only and field in ('訂位', '訂位次數')) else '%.2f')
    st.dataframe(data.style.format(na_rep='—'), hide_index=True, width='stretch', column_config=config, key=key,
                 height=min(560, 72 + 36 * len(data)))


def render_detail(frame, cash, cfg, platform='combined', reports=(), period=()):
    if frame.empty:
        return
    query = st.text_input('搜尋活動、廣告或素材群組', key='overview_detail_query_' + platform)
    data = frame.copy()
    fields = [k for k in ('campaign_name', 'adset_name', 'ad_name', 'asset_group_name') if k in data]
    if query:
        text = data[fields].fillna('').astype(str).agg(' '.join, axis=1)
        data = data[text.str.contains(query, regex=False, case=False)]
    level = st.radio('明細層級', ['campaign', 'adset', 'ad'],
        format_func=lambda k: {'campaign': '廣告活動', 'adset': '廣告組合／群組', 'ad': '廣告／PMAX 素材群組'}[k],
        horizontal=True, key='overview_detail_level_' + platform)
    rows = performance_rows(data, reports, period, cash, cfg, level)
    mode = st.radio('表格欄位', ['核心指標', '全部指標'], horizontal=True, key='overview_detail_columns_' + platform)
    if mode == '核心指標':
        core = {'平台', '幣別', '活動', '類型', '用途', '廣告組合／群組', '廣告／素材群組', '狀態',
                '目前預算設定', '花費金額', '成果類型', '成果', '每次成果成本', '訂位次數', '訂位 CPA', '曝光次數', '觸及人數', '頻率', '點擊次數', 'CPC'}
        shown = [{k: v for k, v in r.items() if k in core} for r in rows]
    else:
        shown = rows
    metric_table(shown, 'overview_full_table_' + platform)
    st.caption('— 代表未取得或不適用；成本以總花費除以總成果計算。Meta CPC 分為全部／連結／連外點擊，避免混用。')
    if platform == 'meta':
        st.caption('成果類型依可取得的最佳化目標辨識；混合目標分開查看。標示「參考」的成果尚不能視為後台成果欄的完全對帳。')
    if rows:
        st.download_button('下載本表完整指標 CSV', pd.DataFrame(rows).to_csv(index=False).encode('utf-8-sig'),
            'mori-' + platform + '-' + level + '.csv', 'text/csv', key='overview_table_csv_' + platform, on_click='ignore')
    with st.expander('目前預算與投放狀態'):
        st.caption('以下是讀取時的設定，不是歷史每日預算。活動／組合／共享預算不相加；專案核准金額請查看「專案預算」。')
        budgets = budget_settings(data, reports)
        metric_table(budgets)
        if not budgets:
            st.info('尚未取得此範圍的目前預算設定；請按「讀取數據」更新。')


def project_table(frame, groups, view, loaded, settings, cash, cfg):
    heading('各專案成效', '與專案預算共用認列規則及廣告走期；點選專案可直接深入查看。')
    rows, platforms = [], []
    for gid, group in groups.items():
        part, issue = project_slice(frame, group['plans'], view['period'], settings)
        if set(p['account_key'] for p in group['plans']) - loaded:
            issue = '帳號資料未完整'
        if len(set(part.currency)) > 1:
            issue = '不同幣別須分開'
        m = metrics(part, cash, cfg)
        row = {'專案': group['name'], '廣告期間': min(p['start'] for p in group['plans']) + ' — ' + max(p['end'] for p in group['plans']),
               '花費': None if issue else m['spend'], '狀態': issue or ('此區間無投放' if part.empty else '已依規則認列')}
        for platform, label in PLATFORMS.items():
            sub = metrics(part[part.platform == platform], cash, cfg)
            row[label + ' 訂位'] = '未取得' if issue else number(sub['bookings'])
            row[label + ' CPA'] = None if issue else sub['cpa']
        rows.append(row)
        platforms.append('combined')
    if rows:
        money_table(st, pd.DataFrame(rows), platforms, {'花費', 'Meta CPA', 'Google Ads CPA'}, unit_columns={'Meta CPA','Google Ads CPA'})
    options = ['all', *groups]
    chosen = st.selectbox('深入查看專案', options, format_func=lambda k: '全部帳號' if k == 'all' else groups[k]['name'], key='overview_project_focus')
    if chosen != 'all':
        if st.button('開啟專案成效', key='overview_project_apply'):
            st.session_state.overview_pending_focus = chosen
            st.rerun(scope='app')


def render_workspace(view, keys, period, settings, names, account_by_key, save_settings=None):
    from mori.overview_home import render_workspace as render_home
    return render_home(view, keys, period, settings, names, account_by_key, save_settings=save_settings)
