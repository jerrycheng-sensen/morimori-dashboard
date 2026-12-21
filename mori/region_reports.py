"""Regional performance from loaded ad rows; never a user's physical location."""
from mori.overview_data import metrics, divide

REGIONS = ('新北', '桃園', '新竹', '台中', '台南', '高雄')
REGION_ORDER = (*REGIONS, '全門店', '多地區／待確認', '未分類', '名稱待核對')
RULE = 'meta_adset_google_campaign_region_name_v1'
SOURCE_FIELDS = {'meta': 'adset_name', 'google': 'campaign_name'}


def region_for(row):
    field = SOURCE_FIELDS.get(row.get('platform'))
    if field is None:
        return '未分類'
    name = row.get(field)
    if not isinstance(name, str) or not name.strip():
        return '名稱待核對'
    if row.get('names_verified') is False:
        verified = row.get('verified_name_fields')
        if not isinstance(verified, (list, tuple)) or field not in verified:
            return '名稱待核對'
    hits = [region for region in (*REGIONS, '全門店') if region in name]
    return '多地區／待確認' if len(hits) > 1 else hits[0] if hits else '未分類'


def classified_frame(frame):
    result = frame.copy()
    result['region'] = [region_for(row) for row in frame.to_dict('records')]
    return result


def summaries(frame, missing_platforms=(), *, reports=None, period=None):
    if frame.empty:
        return [], []
    from mori.report_exports import precision_frame
    frame = precision_frame(frame)
    work = classified_frame(frame)
    combined, platforms = [], []
    missing = set(missing_platforms)
    fields = ('spend', 'bookings', 'cpa', 'impressions', 'clicks', 'cpc', 'ctr', 'cpm')
    for currency, currency_rows in work.groupby('currency', sort=True):
        total = metrics(currency_rows,reports=reports,period=period)
        for region in REGION_ORDER:
            part = currency_rows[currency_rows.region == region]
            values = metrics(part,reports=reports,period=period) if not part.empty else {}
            combined.append({'currency': currency, 'region': region, 'complete': not missing,
                'status': 'partial' if missing else 'ok' if not part.empty else 'no_matching_ads',
                **{k: values.get(k) if not missing else None for k in fields},
                'spend_share': divide(values.get('spend'), total['spend']) if not missing and not part.empty else None,
                'booking_share': divide(values.get('bookings'), total['bookings']) if not missing and not part.empty else None})
            for platform in ('meta', 'google'):
                scope = part[part.platform == platform]
                values = metrics(scope,reports=reports,period=period) if not scope.empty else {}
                platforms.append({'currency': currency, 'region': region, 'platform': platform,
                    'complete': platform not in missing,
                    'status': 'partial' if platform in missing else 'ok' if not scope.empty else 'no_matching_ads',
                    **{k: values.get(k) if platform not in missing else None for k in fields}})
    return combined, platforms


def name_mapping(frame):
    seen, output = set(), []
    for row in frame.to_dict('records'):
        platform = row.get('platform')
        field = SOURCE_FIELDS.get(platform)
        if field is None:
            continue
        name = row.get(field)
        name = name if isinstance(name, str) else ''
        key = (row.get('account_key'), platform, str(row.get('campaign_id', '')),
               str(row.get('adset_id', '')) if platform == 'meta' else '', name, region_for(row))
        if key in seen:
            continue
        seen.add(key)
        output.append({'account_key': key[0], 'platform': platform, 'source_field': field,
                       'campaign_id': key[2], 'adset_id': key[3], 'source_name': name, 'region': key[5]})
    return output


def region_bundle(frame, settings, selected, period, view, missing_platforms=()):
    from mori.report_exports import overview_bundle, exact
    report = overview_bundle(frame, settings, selected, period, view)
    combined, platforms = summaries(frame, missing_platforms, reports=view.get('reports',[]), period=period)
    daily = []
    for day, part in frame.groupby('date'):
        rows, _ = summaries(part, missing_platforms)
        daily.extend({'date': str(day), **row} for row in rows if row['status'] != 'no_matching_ads')
    report['metadata'].update(kind='regional_performance', region_rule=RULE,
        region_basis='投放名稱分類，非顧客實際所在地；全門店不分攤；多地區名稱只列一次待確認',
        region_read_complete=not bool(missing_platforms))
    report['tables'].update(regional_summary=combined, regional_platform_summary=platforms,
                            region_name_mapping=name_mapping(frame), region_daily_summary=daily)
    return exact(report)


def render_regions(frame, settings, selected, period, view, missing_platforms=()):
    import pandas as pd
    import streamlit as st
    from mori.overview_presenter import whole, whole_cash
    from mori.money_display import money_text
    from mori.report_exports import render_direct_downloads
    from mori.overview_performance import export_signature

    st.markdown('## 地區成效')
    st.caption('Meta 依廣告組合名稱；Google Ads 依廣告活動名稱。全門店獨立列示，不分攤到縣市。')
    if selected == 'all':
        st.info('目前為全部帳號資料；選擇上方專案，可查看單一檔期各地區的成效。')
    export_factory = lambda: region_bundle(frame, settings, selected, period, view, missing_platforms)
    export_source = export_signature(settings,selected,period,view,extra=sorted(missing_platforms))
    render_direct_downloads(export_factory,export_source,key='region_export')
    combined, platforms = summaries(frame, missing_platforms, reports=view.get('reports',[]), period=period)
    if missing_platforms:
        st.warning('部分帳號讀取失敗，雙平台合計與占比暫不顯示；已成功的平台可在表內查看。')
    work = classified_frame(frame)
    if work.region.isin(('多地區／待確認', '未分類', '名稱待核對')).any():
        st.warning('部分名稱尚無法歸入單一地區，已另外列示並保留花費；請展開「地區認列明細」核對。')
    from mori.region_board import scope_rows, board_html, board_svg, render_platform_switch
    from mori.chart_exports import image_download
    st.markdown('### 地區投放版圖')
    choice = render_platform_switch()
    st.caption('北區：新北、桃園、新竹；中區：台中；南區：台南、高雄。占比以目前平台的專案總量計算，全門店另列。')
    scoped = scope_rows(frame, choice, missing_platforms, prepared=(combined, platforms),reports=view.get('reports',[]),period=period)
    if choice != '雙平台' and {'Meta':'meta','Google':'google'}[choice] in missing_platforms:
        st.warning(choice+' 尚未完整讀取；不以零或另一平台的數據代替。')
    for currency in sorted({r['currency'] for r in scoped}):
        rows = [r for r in scoped if r['currency']==currency]
        if currency != 'TWD':
            st.markdown('#### '+str(currency))
        st.html(board_html(rows,choice,str(currency)))
        from mori.overview_data import project_groups
        title = project_groups(settings).get(selected,{}).get('name','全部帳號成效')
        image_download(board_svg(rows,choice,str(currency),title,period),'region_board_'+str(currency),svg=True,label='下載目前地區圖表')
    with st.expander('查看雙平台完整數字明細'):
        lookup = {(r['currency'], r['region'], r['platform']): r for r in platforms}
        visible = []
        for r in combined:
            meta, google = (lookup[(r['currency'], r['region'], p)] for p in ('meta', 'google'))
            visible.append({'幣別':r['currency'],'地區':r['region'], '花費':money_text(r['spend']),
                '訂位':whole(r['bookings']),'CPA':whole_cash(r['cpa']),
                '花費占比':'—' if r['spend_share'] is None else f"{r['spend_share']*100:.1f}%",
                '訂位占比':'—' if r['booking_share'] is None else f"{r['booking_share']*100:.1f}%",
                'Meta 花費':money_text(meta['spend'],'meta'),'Meta 訂位':whole(meta['bookings']),'Meta CPA':whole_cash(meta['cpa']),
                'Google 花費':money_text(google['spend'],'google'),'Google 訂位':whole(google['bookings']),'Google CPA':whole_cash(google['cpa'])})
        table=pd.DataFrame(visible)
        if not table.empty and set(table['幣別'])=={'TWD'}:table=table.drop(columns='幣別')
        st.dataframe(table,hide_index=True,width='stretch')
    st.caption('花費為廣告後台未稅金額。CPA＝同地區總花費 ÷ 總訂位，不平均每日 CPA。訂位及 CPA 顯示整數，計算與匯出保留原始精度。雙平台訂位未去重。')
    with st.expander('地區認列明細'):
        st.dataframe(pd.DataFrame([{'平台':'Meta' if r['platform']=='meta' else 'Google Ads', '地區':r['region'],
            '認列欄位':'廣告組合名稱' if r['platform']=='meta' else '廣告活動名稱', '名稱':r['source_name']} for r in name_mapping(frame)]), hide_index=True, width='stretch')
        st.caption('採用本次 API 取得的名稱，無法還原改名前的歷史地區。多個地區或同時含全門店與地區，均列待確認，不重複計算。不以其他欄位猜測地區。')
    st.markdown('### 下載地區完整資料')
    st.caption('完整報表保留雙平台明細；上方圖表圖片依目前選擇的平台下載。')
    render_direct_downloads(export_factory,export_source,key='region_export_footer',cache_key='region_export',inline=True)
