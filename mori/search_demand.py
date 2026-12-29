"""Conditional Search impression-opportunity scenarios, never unique people.

Budget recovery keeps rank loss; 100% eligibility is a separate counterfactual.
Both cost projections hold CTR and CPC fixed and are not Google budget forecasts.
"""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import re
from mori.core import AppError


def number(raw):
    try: value = Decimal(str(raw))
    except (InvalidOperation, ValueError): raise AppError('搜尋量體欄位未完整取得。') from None
    if not value.is_finite() or value < 0: raise AppError('搜尋量體欄位有缺值或無效值。')
    return value


def reference_month(today):
    last = date.fromisoformat(str(today)).replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last


def estimate(row, since, until, observed_days):
    start, end = date.fromisoformat(str(since)), date.fromisoformat(str(until))
    if end < start: raise AppError('搜尋量體來源期間不正確。')
    days = (end-start).days+1
    if type(observed_days) is not int or not 0 <= observed_days <= days:
        raise AppError('搜尋量體的觀測日數不正確。')
    m = row.get('metrics', {})
    s = number(m.get('searchImpressionShare'))
    b = number(m.get('searchBudgetLostImpressionShare'))
    r = number(m.get('searchRankLostImpressionShare'))
    # API sentinel values mean <10% or >90%, not exact percentages.
    if not Decimal('.1') <= s <= 1 or b > Decimal('.9') or r > Decimal('.9'):
        raise AppError('曝光比重包含區間截尾值，不能當成精確百分比反推。')
    # Google serializes DOUBLE shares independently (e.g. 1.0000000000000001).
    # Tolerate only representation noise at the bound, not a real scope excess.
    if s+b > 1+Decimal('1e-12') or abs(s+b+r-1) > Decimal('.005'):
        raise AppError('曝光、預算流失與排名流失的範圍未一致，暫不反推。')
    impressions, clicks = number(m.get('impressions')), number(m.get('clicks'))
    raw_cost = str(m.get('costMicros', ''))
    if not re.fullmatch(r'\d+', raw_cost): raise AppError('搜尋量體花費未回傳有效 micros。')
    cost = Decimal(raw_cost) / 1_000_000
    if impressions <= 0 or clicks <= 0 or cost <= 0 or observed_days <= 0:
        raise AppError('來源尚無足夠曝光、點擊及花費，暫不反推。')
    recovered_share = min(s+b, Decimal(1))
    recover = recovered_share/s
    full = 1/s
    return {'campaign_id': str(row['campaign']['id']), 'campaign_name': row['campaign'].get('name', ''),
            'since': str(start), 'until': str(end), 'reference_days': days,
            'observed_days': observed_days, 'projection_ready': observed_days == days,
            'observed_cost': str(cost), 'observed_impressions': str(impressions), 'observed_clicks': str(clicks),
            'impression_share': str(s), 'budget_lost_share': str(b), 'rank_lost_share': str(r),
            'eligible_impressions_estimate': str(impressions/s),
            'budget_recovery_share': str(recovered_share), 'budget_recovery_cost': str(cost*recover),
            'budget_recovery_impressions': str(impressions*recover), 'budget_recovery_clicks': str(clicks*recover),
            'full_eligibility_cost': str(cost*full), 'full_eligibility_impressions': str(impressions*full),
            'full_eligibility_clicks': str(clicks*full), 'unique_people': None,
            'basis': '同期間 Google Search 曝光機會；維持歷史 CTR、CPC。補預算保留排名流失；100% 情境另假設排名障礙消失，非可達承諾。',
            'coverage_note': '每日均有曝光觀測，不代表全天投放；跨期仍假設投放時段、需求及競價不變。' if observed_days == days else '來源有未觀測日，不能把未投放或零曝光日當作完整需求；不自動放大為60天。'}


def project(scenario, days):
    if type(days) is not int or not 1 <= days <= 365: raise AppError('規劃天數須為1～365天。')
    if scenario.get('projection_ready') is not True:
        return {'status': 'partial_coverage', 'reason': scenario.get('coverage_note'), 'days': days}
    scale = Decimal(days)/number(scenario['reference_days'])
    fields = ('budget_recovery_cost', 'budget_recovery_impressions', 'budget_recovery_clicks',
              'full_eligibility_cost', 'full_eligibility_impressions', 'full_eligibility_clicks')
    return {'status': 'conditional', 'days': days, 'unique_people': None,
            **{k: str(number(scenario[k])*scale) for k in fields},
            'basis': '按完整觀測期間日均強度換算；未預測季節、競價與新增流量品質。'}


def collect(provider, account, selected, since, until):
    from mori.retention_capacity import ids
    try: since,until=date.fromisoformat(str(since)),date.fromisoformat(str(until))
    except ValueError: raise AppError('搜尋量體來源期間不正確。') from None
    if until<since: raise AppError('搜尋量體來源期間不正確。')
    selected = ids(selected); clause = ','.join(selected)
    def query(stage,sql):
        try:return provider.query(account,sql)
        except AppError as exc:raise AppError('品牌搜尋／'+stage+'：'+str(exc)) from None
    metadata = query('活動類型核對', 'SELECT campaign.id, campaign.advertising_channel_type FROM campaign WHERE campaign.id IN ('+clause+')')
    if {str(r['campaign']['id']) for r in metadata} != set(selected) or any(r['campaign']['advertisingChannelType'] != 'SEARCH' for r in metadata):
        raise AppError('曝光流失估算只使用已核對的搜尋活動，不混入PMAX。')
    # Whole-campaign shares are meaningful only when the whole keyword scope is branded.
    words = query('品牌關鍵字核對', "SELECT campaign.id, ad_group_criterion.keyword.text FROM ad_group_criterion WHERE campaign.id IN ("+clause+") AND ad_group_criterion.type = 'KEYWORD' AND ad_group_criterion.negative = FALSE")
    by_id = {k: [] for k in selected}
    for item in words:
        key = str(item['campaign']['id']); word = item['adGroupCriterion']['keyword']['text']
        if key in by_id: by_id[key].append(word)
    if any(not values or any(not any(t in w.casefold() for t in ('森森', 'mori')) for w in values) for values in by_id.values()):
        raise AppError('活動含非品牌字或關鍵字未核對，不把整個活動當品牌搜尋量。')
    info = query('幣別與時區核對', 'SELECT customer.currency_code, customer.time_zone FROM customer LIMIT 1')
    if len(info) != 1 or not info[0].get('customer', {}).get('currencyCode') or not info[0]['customer'].get('timeZone'):
        raise AppError('搜尋量體幣別與時區尚未核對。')
    scope = f"campaign.id IN ({clause}) AND campaign.advertising_channel_type = 'SEARCH' AND segments.ad_network_type = 'SEARCH' AND segments.date BETWEEN '{since}' AND '{until}'"
    # Non-date segments referenced in WHERE must also be selected in GAQL.
    fields = 'campaign.id, campaign.name, segments.ad_network_type, metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.search_impression_share, metrics.search_budget_lost_impression_share, metrics.search_rank_lost_impression_share'
    rows = query('整段曝光流失', 'SELECT '+fields+' FROM campaign WHERE '+scope)
    daily = query('逐日範圍核對', 'SELECT campaign.id, segments.date, segments.ad_network_type, metrics.impressions, metrics.clicks, metrics.cost_micros FROM campaign WHERE '+scope)
    seen = set(); totals = {}; active = {k: set() for k in selected}
    for item in daily:
        if item.get('segments',{}).get('adNetworkType')!='SEARCH':raise AppError('搜尋每日聯播網未核對，不混入搜尋夥伴。')
        cid = str(item['campaign']['id']); day = item['segments']['date']; key = (cid, day)
        if cid not in active or key in seen or not str(since) <= day <= str(until): raise AppError('搜尋每日資料範圍或重複列尚未核對。')
        seen.add(key); m = item.get('metrics', {})
        values = tuple(number(m.get(k)) for k in ('impressions','clicks','costMicros'))
        totals[cid] = tuple(a+b for a,b in zip(totals.get(cid,(Decimal(0),)*3),values))
        if values[0] > 0: active[cid].add(day)
    scenarios = []; diagnostics = []; seen = set()
    for row in rows:
        if row.get('segments',{}).get('adNetworkType')!='SEARCH':raise AppError('搜尋整段聯播網未核對，不混入搜尋夥伴。')
        cid = str(row['campaign']['id'])
        if cid not in active or cid in seen: raise AppError('搜尋整段資料範圍或重複列尚未核對。')
        seen.add(cid)
        try:
            m = row.get('metrics', {})
            whole = tuple(number(m.get(k)) for k in ('impressions','clicks','costMicros'))
            if whole != totals.get(cid, (Decimal(0),)*3): raise AppError('搜尋每日與整段花費、曝光或點擊尚未對齊。')
            scenarios.append(estimate(row, since, until, len(active[cid])))
        except AppError as exc:
            diagnostics.append({'campaign_id':cid,'reason':str(exc)})
    for cid in set(selected)-seen: diagnostics.append({'campaign_id':cid,'reason':'本期間未回傳整段資料，不當成零需求。'})
    if not scenarios: raise AppError('品牌搜尋曝光流失資料尚無可計算來源；缺值或截尾值不反推。')
    return {'status':'scenario_only','method':'search_impression_share','currency':info[0]['customer']['currencyCode'],
            'timezone':info[0]['customer']['timeZone'],'since':str(since),'until':str(until),'ids':selected,
            'scenarios':scenarios,'diagnostics':diagnostics,'constraint_eligible':False,
            'reason':'已取得預算流失及全曝光情境；不是去重人數、舊客量體或硬性預算上限。',
            'basis':'逐活動整段曝光比重反推，不平均每日百分比，不將重疊活動曝光當獨立人數。'}
