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
        if field in ratios:
            data[field] = data[field].map(lambda v: float(v) * 100 if pd.notna(v) else None)
            config[field] = st.column_config.NumberColumn(field, format='%.2f%%')
        elif any(isinstance(v, Decimal) for v in data[field]):
            data[field] = data[field].map(lambda v: float(v) if pd.notna(v) else None)
            is_money = any(s in field for s in ('花費', '成本', 'CPA', 'CPC', 'CPM', '預算')) and '比例' not in field
            money_format = '$%.0f' if meta_only and '花費' in field else '$%.2f'
            config[field] = st.column_config.NumberColumn(field,
                format=money_format if is_money else '%.0f' if field in counts or (meta_only and field in ('訂位', '訂位次數')) else '%.2f')
    st.dataframe(data, hide_index=True, width='stretch', column_config=config, key=key,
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


def render_workspace(view, keys, period, settings, names, account_by_key):
    from mori.dashboard import report_frame, chart_spec
    if not view:
        st.info('選擇專案與期間，按「讀取數據」。將呈現整體成果、雙平台與六類廣告效益。')
        return
    st.caption('資料更新：' + datetime.fromisoformat(view['at']).astimezone(TAIPEI).strftime('%Y/%m/%d %H:%M') + '（台灣時間） · ' + ' — '.join(view['period']))
    if (tuple(map(str, period)) != view['period'] or keys != view['keys'] or
            st.session_state.get('overview_query_project', view.get('project_id', 'all')) != view.get('project_id', 'all')):
        st.warning('查詢條件已變更，請按「讀取數據」。目前顯示上次已讀取的資料。')
    for error in view.get('errors', []):
        st.error(error)
    for report in view['reports']:
        for warning in report.get('overview_warnings', []) + report.get('warnings', []):
            st.warning(warning)
    frame = report_frame(view['reports'])
    if frame.empty:
        st.info('此區間沒有可顯示的資料；讀取失敗不會當成零。')
        return
    groups = project_groups(settings, view['keys'])
    if st.session_state.get('overview_focus_snapshot') != view['at']:
        st.session_state.overview_local_project = view.get('project_id', 'all')
        st.session_state.overview_focus_snapshot = view['at']
    pending = st.session_state.pop('overview_pending_focus', None)
    if pending in groups:
        st.session_state.overview_local_project = pending
    if st.session_state.get('overview_local_project', 'all') not in ['all', *groups]:
        st.session_state.overview_local_project = 'all'
    selected = st.selectbox('在本次資料內切換專案', ['all', *groups], format_func=lambda k: '全部帳號資料' if k == 'all' else groups[k]['name'], key='overview_local_project')
    group = groups.get(selected)
    shown, issue = project_slice(frame, group['plans'], view['period'], settings) if group else (frame, '')
    if issue:
        st.warning(issue)
        return
    relevant = {p['account_key'] for p in group['plans']} if group else set(view['keys'])
    loaded = set(view.get('loaded_keys', []))
    cols = st.columns([2, 1])
    platform = cols[0].radio('查看平台', ['all', 'meta', 'google'], format_func=lambda p: '雙平台' if p == 'all' else PLATFORMS[p], horizontal=True, key='overview_platform')
    cash = cols[1].toggle('含服務費與稅', value=False, key='overview_cash')
    cfg = settings.get('festival_model', {}).get('economics')
    if platform != 'all':
        shown = shown[shown.platform == platform]
        relevant = {k for k in relevant if account_by_key[k]['platform'] == platform}
    if shown.empty:
        st.info('此專案／平台在區間內沒有符合的廣告。')
        return
    incomplete = bool(relevant - loaded)
    if group:
        st.markdown('## ' + group['name'])
        st.caption('專案廣告走期：' + min(p['start'] for p in group['plans']) + ' — ' + max(p['end'] for p in group['plans']))
        if st.button('查看專案預算與認列規則', key='overview_open_budget'):
            st.session_state.overview_budget_target = ('group:' + selected) if not selected.startswith('plan:') else selected[5:]
            st.rerun(scope='app')
    heading('整體成效', '先看投入，再看兩平台各自取得的訂位。')
    for currency, values in shown.groupby('currency'):
        st.caption(currency + ' · ' + ('公司支出，含費用與稅' if cash else '廣告後台花費，未加服務費與稅'))
        m = metrics(values, cash, cfg)
        columns = st.columns(4)
        card(columns[0], '廣告投入', None if incomplete else m['spend'], '依目前查詢範圍加總', True, focus=True)
        for col, p in zip(columns[1:3], ('meta', 'google')):
            sub = values[values.platform == p]
            data = metrics(sub, cash, cfg)
            missing = bool({k for k in relevant if account_by_key[k]['platform'] == p} - loaded) or sub.empty
            card(col, PLATFORMS[p] + ' 訂位', None if missing else data['bookings'], 'CPA ' + unit_cost(None if missing else data['cpa']), platform=p)
        if group and len(set(shown.currency)) == 1:
            plans = [p for p in group['plans'] if p['account_key'] in relevant]
            budget = adjusted_budget(plans, settings, str(datetime.now(TAIPEI).date()))
            raw = metrics(values)['spend']
            card(columns[3], '查詢花費占預算 %', None if incomplete else divide(raw * 100, budget),
                 '後台花費 ' + money_text(raw) + '／調整後預算 ' + money_text(budget))
            full_start=min(p['start'] for p in plans)
            full_end=max(p['end'] for p in plans)
            if view['period'][0] <= full_start and view['period'][1] >= full_end and not incomplete:
                st.caption('整檔預算差額：' + money_text(budget - raw) + ' · 剩餘廣告天數：' + str(max(0, (datetime.fromisoformat(full_end).date()-datetime.now(TAIPEI).date()).days)))
            else:
                st.caption('目前僅查詢部分走期；查詢花費占比不代表整檔累計執行率。選「專案完整走期」可核對結案總額。')
        else:
            card(columns[3], '讀取完成的帳號', len(relevant & loaded), '目前選取 ' + str(len(relevant)) + ' 個帳號；預算請選單一專案')
    st.caption('Meta 與 Google 訂位各依設定事件歸因，可能重複認列，不直接相加為實際訂位或營收。含費用模式沿用模型費率；預算進度固定以後台花費核對專案預算。')
    if view.get('comparison'):
        if view.get('previous_errors'):
            st.warning('前期資料讀取未完整，暫停升降比較。')
        else:
            before = report_frame(view.get('previous_reports', []))
            if group:
                before, previous_issue = project_slice(before, group['plans'], view['previous_period'], settings)
                if previous_issue:
                    before = before.iloc[:0]
            if platform != 'all':
                before = before[before.platform == platform]
            from mori.dashboard import metric_delta
            with st.expander('與前一個相同天數期間比較'):
                st.caption('比較期間：' + ' — '.join(map(str, view.get('previous_period', ()))))
                comparisons = []
                for (p, cur), values in shown.groupby(['platform', 'currency']):
                    old = before[(before.platform == p) & (before.currency == cur)]
                    new, previous = metrics(values, cash, cfg), metrics(old, cash, cfg)
                    missing = old.empty or bool({k for k in relevant if account_by_key[k]['platform'] == p} - loaded)
                    comparisons.append({'平台': PLATFORMS[p], '幣別': cur,
                                        '花費變化': '無可比較資料' if missing else metric_delta(new['spend'], previous['spend'])[0],
                                        '訂位變化': '無可比較資料' if missing else metric_delta(new['bookings'], previous['bookings'])[0],
                                        'CPA 變化': '無可比較資料' if missing else metric_delta(new['cpa'], previous['cpa'], True)[0]})
                if comparisons:
                    st.dataframe(pd.DataFrame(comparisons), hide_index=True, width='stretch')
    if incomplete:
        st.warning('部分帳號尚未完整讀取；整體投入暫不顯示，各已成功平台仍可查看。')
    audit = ownership_audit(frame, groups, view['period'])
    if audit['conflicts']:
        st.warning(f"有 {len(audit['conflicts'])} 筆廣告／日同時符合多個專案。帳號總計只計一次，模型須先釐清歸案。")
    with st.expander('資料核對與訂位事件'):
        st.write(f"未歸入專案：{len(audit['unassigned'])} 筆廣告／日；跨專案重疊：{len(audit['conflicts'])} 筆。")
        for text in audit['issues']:
            st.warning(text)
        from mori.runner import conversion_label
        for key in sorted(relevant):
            st.write(names.get(key, key) + '｜' + ('預約類別（轉換）' if account_by_key[key]['platform']=='google' else conversion_label(account_by_key[key])))
        for report in view['reports']:
            st.caption(str(report.get('account_name', report.get('account_key', ''))) + '｜時區 ' + str(report.get('timezone', '未取得')))
        st.caption('Google 總覽與模型統一採「預約」類別的轉換欄，不混入路線、來電、門市造訪或所有轉換；不再因事件更名要求手填切換日。')
    if not group:
        project_table(frame, groups, view, loaded, settings, cash, cfg)
    heading('基本需求承接實績', '單獨核對再行銷與品牌搜尋；這是已觀察到的投放，不是預算上限預測。')
    basis_period = view['period']
    if group:
        basis_period = (max(view['period'][0], min(p['start'] for p in group['plans'])),
                        min(view['period'][1], max(p['end'] for p in group['plans'])))
    observed_until = datetime.fromisoformat(view['at']).astimezone(TAIPEI).date().isoformat()
    basis_period = (basis_period[0], min(basis_period[1], observed_until))
    if incomplete:
        st.warning('資料未完整，暫不列基本需求合計。成功讀取的平台仍可在下方核對。')
    else:
        metric_table(basic_demand_rows(shown, basis_period, cash, cfg))
    st.caption('觀測期間：' + ' — '.join(basis_period) + '。每日平均含未投放日，不含未來日期；另列有花費日數。當日資料可能尚未完整。兩平台訂位分開，不當作去重人數；未辨識到廣告不代表沒有需求。')
    for currency, values in shown.groupby('currency'):
        if len(set(shown.currency)) > 1:
            st.subheader(currency)
        for p in ('meta', 'google'):
            if platform != 'all' and p != platform:
                continue
            if {k for k in relevant if account_by_key[k]['platform'] == p} - loaded:
                st.warning(PLATFORMS[p] + ' 資料未完整，暫不列此平台分類合計。')
                continue
            type_panel(values, p, view['reports'], view['period'], cash, cfg)
    heading('每天的變化', '兩平台分開畫線，方便辨識花費與訂位的變化。')
    trend_labels = {'spend': '花費', 'bookings': '訂位', 'cpa': 'CPA', 'impressions': '曝光',
                    'clicks': '連結／Google 點擊', 'cpc': 'CPC', 'ctr': 'CTR', 'cpm': 'CPM',
                    'landing': 'Meta 頁面瀏覽', 'engagement': 'Meta 貼文互動'}
    indicator = st.selectbox('趨勢指標', list(trend_labels), format_func=trend_labels.get, key='overview_trend_metric')
    for currency, values in shown.groupby('currency'):
        chart_rows = []
        for (p, day), part in values.groupby(['platform', 'date']):
            value = metrics(part, cash, cfg)[indicator]
            chart_rows.append({'date': day, 'value': float(value) if value is not None else None, '平台': PLATFORMS[p]})
        spec = chart_spec(trend_labels[indicator], '#17421E', indicator in ('spend', 'cpa', 'cpc', 'cpm'))
        if indicator == 'ctr':
            spec['encoding']['y']['axis'] = {'format': '.1%'}
        spec['encoding']['y']['stack'] = None
        spec['encoding']['color'] = {'field': '平台', 'scale': {'domain': ['Meta', 'Google Ads'], 'range': ['#17421E', '#ad8c55']}, 'legend': {'title': None, 'orient': 'top'}}
        for layer in spec['layer']:
            layer['mark'].pop('color', None)
        st.vega_lite_chart(pd.DataFrame(chart_rows), spec, width='stretch')
    with st.expander('全部廣告明細與匯出'):
        render_detail(shown, cash, cfg, reports=view['reports'], period=view['period'])
        output = shown.drop(columns=[c for c in shown if any(isinstance(v, (dict, list)) for v in shown[c])], errors='ignore').copy()
        st.download_button('下載每日明細 CSV', output.to_csv(index=False).encode('utf-8-sig'), 'mori-ad-daily.csv', 'text/csv', on_click='ignore')
        export_key = (view['at'], selected, platform, cash)
        cached = st.session_state.get('overview_excel_export')
        if cached is None or cached[0] != export_key:
            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                output.to_excel(writer, index=False, sheet_name='每日廣告明細')
                pd.DataFrame(performance_rows(shown, view['reports'], view['period'], cash, cfg)).to_excel(writer, index=False, sheet_name='活動完整指標')
                pd.DataFrame(basic_demand_rows(shown, basis_period, cash, cfg)).to_excel(writer, index=False, sheet_name='基本需求承接實績')
                pd.DataFrame(budget_settings(shown, view['reports'])).to_excel(writer, index=False, sheet_name='目前預算設定')
                pd.DataFrame(campaign_shares(shown, view['reports'], view['period'])).to_excel(writer, index=False, sheet_name='整段搜尋曝光占比')
                pd.DataFrame([{'專案': group['name'] if group else '全部帳號', '開始': view['period'][0], '結束': view['period'][1],
                               '每日原始花費口徑': '後台花費，未加服務費與稅', '畫面顯示口徑': '含服務費與稅' if cash else '後台花費',
                               '訂位口徑': '各平台歸因訂位，未去重'}]).to_excel(writer, index=False, sheet_name='查詢口徑')
            cached = (export_key, buffer.getvalue())
            st.session_state.overview_excel_export = cached
        st.download_button('下載 Excel 報表', cached[1], 'mori-ad-report.xlsx', on_click='ignore')
