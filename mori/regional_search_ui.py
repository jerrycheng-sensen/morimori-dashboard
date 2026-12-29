"""Native, cache-only navigation over the project/region Search analysis."""
from datetime import datetime
from decimal import Decimal

import pandas as pd
import streamlit as st

from mori.core import AppError, TAIPEI
from mori.design_system import stylesheet, page_header, section_heading, insight_card, empty_state
from mori.money_display import money_text
from mori.regional_search import scope, refresh, selected_rows, matrix, export_report, REGIONS, KINDS
from mori.search_demand import project


def _percent(value):
    if value is None:
        return '未取得'
    n = Decimal(str(value))
    if n == Decimal('.0999'):
        return '<10%'
    if n == Decimal('.9001'):
        return '>90%'
    return f'{n:.2%}'


def _money_table(rows, key):
    if not rows:
        return
    money = {c for c in rows[0] if c.endswith(('花費', '預算', '投入', '追加'))}
    data = pd.DataFrame(rows)
    for c in money:
        data[c] = data[c].map(lambda v: float(v) if v is not None else None)
    st.dataframe(data, hide_index=True, width='stretch', key=key,
                 column_config={c: st.column_config.NumberColumn(c, format='$%.2f') for c in money})


def render_regional_search(settings, store, factory):
    st.html(stylesheet())
    st.markdown(page_header('Google 品牌搜尋承接', '按專案期間與地區，查看搜尋需求、預算流失與承接情境。', 'MORI / SEARCH DEMAND'), unsafe_allow_html=True)
    google_keys = {a['key'] for a in settings.get('accounts', []) if a['platform'] == 'google'}
    gids = {p.get('group_id') for p in settings.get('projects', []) if p.get('account_key') in google_keys}
    groups = [g for g in settings.get('project_groups', []) if g['id'] in gids]
    if not groups or store is None:
        st.markdown(empty_state('尚無可用的搜尋資料來源', '設定 Google 帳號、專案走期與投放計畫後，即可讀取並保存。'), unsafe_allow_html=True)
        return
    names = {g['id']: g['name'] for g in groups}
    if st.session_state.get('search_project') not in names:
        st.session_state.search_project = groups[0]['id']
    choose, area, update = st.columns([2, 1, 1.3], vertical_alignment='bottom')
    gid = choose.selectbox('搜尋承接專案', list(names), format_func=names.get, key='search_project')
    region = area.selectbox('地區', ['全部地區', *REGIONS], key='search_region')
    load = update.button('讀取／更新搜尋資料', key='regional_search_refresh', type='primary', icon=':material/refresh:', width='stretch')
    st.caption('已保存就直接使用；切換地區、專案、展開明細及下載都不重查廣告 API。新專案沿用同一套功能，首次按讀取即可。')
    try:
        selected = scope(settings, gid)
        snapshot, _ = store.read(selected['path'], {})
    except AppError as exc:
        st.error(str(exc)); return
    if load:
        try:
            with st.spinner('正在讀取此專案各地區的整段搜尋實績並核對逐日資料…'):
                snapshot = refresh(store, settings, gid, factory)
            st.success('搜尋資料已讀取並保存。')
        except AppError as exc:
            st.error(str(exc))
            if snapshot:
                st.warning('本次更新未完成，以下保留上次已保存的資料。')
        except Exception:
            st.error('搜尋資料本次未完整取得，保留上次資料；未使用 CSV 或估計數字補值。')
    if not snapshot:
        st.markdown(empty_state('此專案尚未保存搜尋承接資料', '按「讀取／更新搜尋資料」即可直接由 Google Ads API 建立，無需下載或上傳 CSV。'), unsafe_allow_html=True)
        return
    st.caption(snapshot['since'] + ' — ' + snapshot['until'] + '｜來源：Google Ads API｜更新 ' + datetime.fromisoformat(snapshot['updated_at']).astimezone(TAIPEI).strftime('%m/%d %H:%M'))
    if snapshot['until'] < selected['until']:
        st.info('這是已保存至 ' + snapshot['until'] + ' 的資料；需要後續日期時，按「讀取／更新搜尋資料」。')
    st.info('此頁是檔期期間的品牌搜尋活動整體，可能包含同活動的其他廣告。專案訂位與 CPA 仍看「廣告成效」；這裡不把所有轉換當訂位。')
    if snapshot['until'] < snapshot['planned_until']:
        st.caption('檔期尚未結束，僅顯示目前已回傳日期；近期曝光比重可能仍待平台處理。')
    accounts = snapshot.get('accounts', [])
    currencies = {a['currency'] for a in accounts}
    if currencies != {'TWD'}:
        st.warning('此來源非單一台幣口徑，以下分活動呈現，不跨幣別加總。幣別：' + '、'.join(sorted(currencies)))
    rows = selected_rows(snapshot, region)
    observed = [r for r in rows if 'historical' in r]
    total = sum((Decimal(r['historical']['cost']) for r in observed), Decimal(0)) if observed and currencies == {'TWD'} else None
    # Never present the sum of only calculable campaigns as the region's complete budget.
    expected = [m for m in matrix(snapshot) if region == '全部地區' or m['地區'] == region]
    complete = bool(rows) and all(m['活動數'] > 0 and m['實績狀態'] == '實績已取得' for m in expected)
    scenarios_complete = complete and all(r.get('scenario') for r in rows) and currencies == {'TWD'}
    recovery = sum((Decimal(r['scenario']['budget_recovery_cost']) for r in rows), Decimal(0)) if scenarios_complete else None
    theoretical = sum((Decimal(r['scenario']['full_eligibility_cost']) for r in rows), Decimal(0)) if scenarios_complete else None
    for col, args in zip(st.columns(3), [
        ('已取得活動花費', total, f'{len(observed)} 個活動；' + ('三類活動實績齊全。' if complete else '資料未齊，不當作完整地區總額。'), '歷史實績'),
        ('補足預算流失｜情境總投入', recovery, '保留排名流失，假設 CTR、CPC 不變；同期間的活動成本試算。', '條件試算'),
        ('100% 曝光｜理論總投入', theoretical, '另假設排名障礙消失；不是保證可買到的量或整檔投資上限。', '理論情境')]):
        col.markdown(insight_card(args[0], args[1], args[2], tag=args[3], empty='來源尚未齊全', platform='google'), unsafe_allow_html=True)
    st.markdown(section_heading('六地區資料總覽', '缺活動、未回傳與確定零投放分開；三類品牌搜尋逐一核對。'), unsafe_allow_html=True)
    coverage = [m for m in matrix(snapshot) if region == '全部地區' or m['地區'] == region]
    _money_table(coverage, 'search_coverage_table')
    kind = st.radio('品牌搜尋類型', ['全部類型', *KINDS], horizontal=True, key='search_kind')
    rows = selected_rows(snapshot, region, kind)
    detail = []
    for r in rows:
        s = r.get('scenario') or {}; shares = r.get('shares', {}); h = r.get('historical', {})
        detail.append({'地區': r['region'], '類型': r['kind'], '活動': r['campaign_name'],
                       '活動整體花費': h.get('cost'), '曝光': h.get('impressions'), '點擊': h.get('clicks'),
                       'Google搜尋花費': r.get('google_search', {}).get('cost'),
                       '曝光比重': _percent(shares.get('searchImpressionShare')),
                       '預算流失': _percent(shares.get('searchBudgetLostImpressionShare')),
                       '排名流失': _percent(shares.get('searchRankLostImpressionShare')),
                       '補預算情境總投入': s.get('budget_recovery_cost'), '100%情境總投入': s.get('full_eligibility_cost'),
                       '狀態': '可作同期間條件試算' if s else r.get('scenario_reason')})
    st.markdown(section_heading('活動實績與承接試算', '直接顯示數字。總投入包含原本花費；試算只用 Google 搜尋，排除搜尋夥伴。'), unsafe_allow_html=True)
    primary = ('地區', '類型', '活動整體花費', '預算流失', '補預算情境總投入', '100%情境總投入')
    _money_table([{k: r[k] for k in primary} for r in detail], 'search_campaign_table')
    blocked = [{'活動': r['campaign_name'], '原因': r['scenario_reason']} for r in rows if not r.get('scenario')]
    if blocked:
        st.caption('以下活動未試算；實際花費仍保留。')
        st.dataframe(pd.DataFrame(blocked), hide_index=True, width='stretch')
    if not rows:
        st.info('此地區／類型尚未找到明確命名的搜尋活動，不以其他地區或零值補入。')
    with st.expander('試算明細、未納入活動與計算依據'):
        _money_table(detail, 'search_full_details')
        st.write('活動整體花費、曝光與點擊：同期間 Google Ads 活動報表，不限定專案廣告。曝光流失試算另用 Google 搜尋實績，避免把搜尋夥伴花費配上不含夥伴的曝光比重。')
        st.write('補預算流失的總投入＝搜尋花費 ×（曝光比重＋預算流失）÷ 曝光比重。100%曝光理論總投入＝搜尋花費 ÷ 曝光比重。兩者都假設 CPC 與 CTR 不變；排名障礙不會只靠加預算消失。')
        st.write('地區依活動名稱辨識，不等於用戶實際所在縣市。僅納入「地區｜品牌核心字／品牌+門店/地區字／品牌+高意圖字」，不納入 PMAX 或一般高意圖字。活動 ID 保存於快照，未識別名稱列在下方。')
        st.write('關鍵字以同期間曾曝光的歷史資料核對。無曝光、缺值、截尾百分比或品牌範圍未核對時，不反推。曝光機會不是去重人數；不同活動不當作獨立搜尋人數相加。')
        days = int(st.number_input('下一檔試算天數', min_value=1, max_value=365, value=60, key='search_projection_days'))
        forecasts = []
        for r in rows:
            s = r.get('scenario')
            p = project(s, days) if s else {'status': 'unavailable', 'reason': r.get('scenario_reason')}
            forecasts.append({'活動': r['campaign_name'], '實際曝光日數': r.get('observed_days'),
                              '規劃天數': days, '補預算情境預算': p.get('budget_recovery_cost'),
                              '100%曝光情境預算': p.get('full_eligibility_cost'),
                              '說明': '按完整觀測期間日均換算，未預測季節與競價。' if p['status'] == 'conditional' else p.get('reason')})
        _money_table(forecasts, 'search_projection_table')
        if accounts:
            st.caption('帳號時區：' + '、'.join(sorted({a['timezone'] for a in accounts})))
        excluded = [r for a in accounts for r in a.get('excluded', [])]
        if excluded:
            st.dataframe(pd.DataFrame(excluded), hide_index=True, width='stretch')
        st.markdown('[Google 官方：曝光比重定義與搜尋夥伴範圍](https://support.google.com/google-ads/answer/2497703?hl=zh-Hant)')
    with st.popover('匯出目前搜尋分析', width='stretch'):
        from mori.report_exports import csv_bytes
        st.download_button('下載搜尋分析 CSV', csv_bytes(export_report(snapshot, rows)), 'mori-regional-search.csv', 'text/csv', key='search_download', width='stretch')
