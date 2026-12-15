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


def summaries(frame, missing_platforms=()):
    if frame.empty:
        return [], []
    from mori.report_exports import precision_frame
    frame = precision_frame(frame)
    work = classified_frame(frame)
    combined, platforms = [], []
    missing = set(missing_platforms)
    fields = ('spend', 'bookings', 'cpa', 'impressions', 'clicks', 'cpc', 'ctr', 'cpm')
    for currency, currency_rows in work.groupby('currency', sort=True):
        total = metrics(currency_rows)
        for region in REGION_ORDER:
            part = currency_rows[currency_rows.region == region]
            values = metrics(part) if not part.empty else {}
            combined.append({'currency': currency, 'region': region, 'complete': not missing,
                'status': 'partial' if missing else 'ok' if not part.empty else 'no_matching_ads',
                **{k: values.get(k) if not missing else None for k in fields},
                'spend_share': divide(values.get('spend'), total['spend']) if not missing and not part.empty else None,
                'booking_share': divide(values.get('bookings'), total['bookings']) if not missing and not part.empty else None})
            for platform in ('meta', 'google'):
                scope = part[part.platform == platform]
                values = metrics(scope) if not scope.empty else {}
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
    combined, platforms = summaries(frame, missing_platforms)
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
    from mori.chart_exports import render_chart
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
    combined, platforms = summaries(frame, missing_platforms)
    if missing_platforms:
        st.warning('部分帳號讀取失敗，雙平台合計與占比暫不顯示；已成功的平台可在表內查看。')
    work = classified_frame(frame)
    if work.region.isin(('多地區／待確認', '未分類', '名稱待核對')).any():
        st.warning('部分名稱尚無法歸入單一地區，已另外列示並保留花費；請展開「地區認列明細」核對。')
    lookup = {(r['currency'], r['region'], r['platform']): r for r in platforms}
    for currency in sorted({r['currency'] for r in combined}):
        st.markdown('### '+str(currency)+'｜各地區比較')
        visible = []
        for r in (r for r in combined if r['currency'] == currency):
            meta, google = (lookup[(currency, r['region'], p)] for p in ('meta', 'google'))
            visible.append({'地區': r['region'], '狀態': {'ok':'已讀取', 'partial':'資料未完整', 'no_matching_ads':'無符合資料'}[r['status']],
                '花費': money_text(r['spend']), '訂位': whole(r['bookings']), 'CPA': whole_cash(r['cpa']),
                '花費占比': '—' if r['spend_share'] is None else f"{r['spend_share'] * 100:.1f}%",
                '訂位占比': '—' if r['booking_share'] is None else f"{r['booking_share'] * 100:.1f}%",
                'Meta 花費': money_text(meta['spend'], 'meta'), 'Meta 訂位': whole(meta['bookings']), 'Meta CPA': whole_cash(meta['cpa']),
                'Google 花費': money_text(google['spend'], 'google'), 'Google 訂位': whole(google['bookings']), 'Google CPA': whole_cash(google['cpa'])})
        st.dataframe(pd.DataFrame(visible), hide_index=True, width='stretch')
        metric = st.radio('比較指標', ['廣告訂位', '廣告花費', 'CPA'], horizontal=True, key='region_chart_'+str(currency))
        field = {'廣告訂位':'bookings', '廣告花費':'spend', 'CPA':'cpa'}[metric]
        chart_data = [{'地區': r['region'], '平台': 'Meta' if r['platform']=='meta' else 'Google Ads', '數值': float(r[field])}
                      for r in platforms if r['currency']==currency and r[field] is not None]
        if chart_data:
            render_chart(spec={'data': {'values': chart_data}, 'height': 380, 'mark': {'type':'bar','cornerRadiusEnd':4},
                'encoding': {'y': {'field':'地區', 'type':'nominal', 'sort':list(REGION_ORDER), 'title':None},
                    'yOffset': {'field':'平台'},
                    'x': {'field':'數值', 'type':'quantitative', 'title':metric, 'axis':{'format':',.0f'}},
                    'color': {'field':'平台', 'type':'nominal', 'scale':{'domain':['Meta','Google Ads'], 'range':['#0866FF','#D99A00']}},
                    'tooltip': [{'field':'地區'}, {'field':'平台'}, {'field':'數值', 'type':'quantitative', 'title':metric, 'format':',.2f'}]},
                'config': {'font':'Microsoft JhengHei', 'view':{'stroke':None}, 'axis':{'labelFontSize':16,'titleFontSize':16}, 'legend':{'labelFontSize':16}}}, width='stretch')
        else:
            st.info('本次沒有可繪製的完整'+metric+'資料。')
    st.caption('花費為廣告後台未稅金額。CPA＝同地區總花費 ÷ 總訂位，不平均每日 CPA。訂位及 CPA 顯示整數，計算與匯出保留原始精度。雙平台訂位未去重。')
    with st.expander('地區認列明細'):
        st.dataframe(pd.DataFrame([{'平台':'Meta' if r['platform']=='meta' else 'Google Ads', '地區':r['region'],
            '認列欄位':'廣告組合名稱' if r['platform']=='meta' else '廣告活動名稱', '名稱':r['source_name']} for r in name_mapping(frame)]), hide_index=True, width='stretch')
        st.caption('採用本次 API 取得的名稱，無法還原改名前的歷史地區。多個地區或同時含全門店與地區，均列待確認，不重複計算。不以其他欄位猜測地區。')
    st.markdown('### 下載地區完整資料')
    render_direct_downloads(export_factory,export_source,key='region_export_footer',cache_key='region_export',inline=True)
