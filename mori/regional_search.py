"""Saved project-window brand Search observations and conditional demand scenarios.

Campaign totals match the unsegmented Ads campaign report. Demand estimates use
Google Search only, because impression share excludes search partners. No booking
metric, customer identity, scheduler, or ad mutation is introduced here.
"""
import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal

from mori.core import AppError, TAIPEI
from mori.search_demand import estimate, number, project

VERSION = 1
REGIONS = ('新北', '桃園', '新竹', '台中', '台南', '高雄')
KINDS = ('品牌核心字', '品牌＋門店／地區字', '品牌＋高意圖字')
METRICS = 'metrics.cost_micros, metrics.impressions, metrics.clicks'
SHARES = 'metrics.search_impression_share, metrics.search_budget_lost_impression_share, metrics.search_rank_lost_impression_share'


def classify(name):
    text = re.sub(r'\s+', '', str(name)).replace('臺', '台').replace('＋', '+').replace('／', '/')
    # Multiple regions and ambiguous/mixed/generic names remain outside the sum.
    regions = [r for r in REGIONS if r in text]
    if len(regions) != 1:
        return None
    suffix = text.split('｜')[-1].split('|')[-1]
    kinds = {'品牌核心字': KINDS[0], '品牌+門店/地區字': KINDS[1], '品牌+門店+地區字': KINDS[1], '品牌+高意圖字': KINDS[2]}
    return (regions[0], kinds[suffix]) if suffix in kinds else None


def scope(settings, gid, today=None):
    group = next((g for g in settings.get('project_groups', []) if g['id'] == gid), None)
    if not group:
        raise AppError('搜尋承接專案不存在。')
    accounts = {a['key']: a for a in settings.get('accounts', []) if a['platform'] == 'google'}
    plans = [p for p in settings.get('projects', []) if p.get('group_id') == gid and p.get('account_key') in accounts]
    if not plans:
        raise AppError('此專案尚未設定 Google 投放計畫。')
    start = date.fromisoformat(group.get('start') or min(p['start'] for p in plans))
    end = date.fromisoformat(group.get('reporting', {}).get('flight_end') or group.get('end') or max(p['end'] for p in plans))
    if end < start:
        raise AppError('搜尋承接專案期間不正確。')
    selected = [accounts[k] for k in sorted({p['account_key'] for p in plans})]
    # The key is stable as an ongoing project advances. No secret enters the file.
    identity = [VERSION, gid, str(start), str(end), [(a['key'], a['account_id']) for a in selected]]
    signature = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return {'id': gid, 'name': group['name'], 'since': str(start), 'planned_until': str(end),
            'until': str(min(end, today or datetime.now(TAIPEI).date())), 'signature': signature,
            'accounts': selected, 'path': 'search-demand/' + signature + '.json'}


def _query(provider, account, stage, sql):
    try:
        return provider.query(account, sql)
    except AppError as exc:
        raise AppError('搜尋承接／' + stage + '：' + str(exc)) from None


def _totals(row):
    if not isinstance(row.get('metrics'), dict):
        raise AppError('搜尋活動缺少指標，暫不保存。')
    m = row['metrics']
    raw = str(m.get('costMicros', '0'))
    if not re.fullmatch(r'\d+', raw):
        raise AppError('搜尋花費 micros 格式不正確。')
    return {'cost': str(Decimal(raw) / 1000000), 'cost_micros': raw,
            'impressions': str(number(m.get('impressions', 0))), 'clicks': str(number(m.get('clicks', 0)))}


def _indexed(rows, allowed, network=None):
    out = {}
    for row in rows:
        cid = str(row.get('campaign', {}).get('id', ''))
        if cid not in allowed or cid in out:
            raise AppError('搜尋活動範圍或重複列尚未核對。')
        if network and row.get('segments', {}).get('adNetworkType') != network:
            raise AppError('搜尋聯播網口徑尚未核對。')
        _totals(row)
        out[cid] = row
    return out


def collect_account(provider, account, since, until):
    raw = _query(provider, account, '活動清單', "SELECT campaign.id, campaign.name FROM campaign WHERE campaign.advertising_channel_type = 'SEARCH' AND campaign.status IN ('ENABLED', 'PAUSED', 'REMOVED')")
    catalog = _indexed([{**r, 'metrics': {}} for r in raw], {str(r.get('campaign', {}).get('id', '')) for r in raw})
    chosen = {cid: (r['campaign'].get('name', ''), classify(r['campaign'].get('name', ''))) for cid, r in catalog.items() if classify(r['campaign'].get('name', ''))}
    excluded = [{'campaign_id': cid, 'campaign_name': r['campaign'].get('name', ''), 'reason': '非三類明確命名，未納入品牌搜尋加總。'} for cid, r in catalog.items() if cid not in chosen]
    info = _query(provider, account, '帳號口徑', 'SELECT customer.currency_code, customer.time_zone FROM customer LIMIT 1')
    if len(info) != 1 or not info[0].get('customer', {}).get('currencyCode') or not info[0]['customer'].get('timeZone'):
        raise AppError('搜尋承接幣別與時區未取得。')
    base = {'account_key': account['key'], 'currency': info[0]['customer']['currencyCode'],
            'timezone': info[0]['customer']['timeZone'], 'excluded': excluded}
    if not chosen:
        return {**base, 'rows': []}
    if any(not cid.isdigit() for cid in chosen):
        raise AppError('搜尋活動 ID 不正確。')
    clause = ','.join(sorted(chosen))
    where = f"campaign.id IN ({clause}) AND campaign.advertising_channel_type = 'SEARCH' AND segments.date BETWEEN '{since}' AND '{until}'"
    fields = 'campaign.id, campaign.name, ' + METRICS + ', ' + SHARES
    whole = _indexed(_query(provider, account, '活動整段實績', 'SELECT ' + fields + ' FROM campaign WHERE ' + where), chosen)
    search_where = where + " AND segments.ad_network_type = 'SEARCH'"
    search = _indexed(_query(provider, account, 'Google搜尋整段', 'SELECT segments.ad_network_type, ' + fields + ' FROM campaign WHERE ' + search_where), chosen, 'SEARCH')
    daily = _query(provider, account, '逐日對帳', 'SELECT campaign.id, segments.date, segments.ad_network_type, ' + METRICS + ' FROM campaign WHERE ' + search_where)
    try:
        keywords = _query(provider, account, '歷史關鍵字', 'SELECT campaign.id, ad_group_criterion.keyword.text, segments.ad_network_type, metrics.impressions FROM keyword_view WHERE ' + search_where + " AND campaign.status IN ('ENABLED', 'PAUSED', 'REMOVED') AND ad_group.status IN ('ENABLED', 'PAUSED', 'REMOVED') AND ad_group_criterion.status IN ('ENABLED', 'PAUSED', 'REMOVED') AND metrics.impressions > 0")
        keyword_error = None
    except AppError as exc:
        keywords, keyword_error = [], str(exc)
    words = {cid: [] for cid in chosen}
    keyword_impressions = {cid: Decimal(0) for cid in chosen}
    for r in keywords:
        cid = str(r.get('campaign', {}).get('id', ''))
        if cid not in chosen or r.get('segments', {}).get('adNetworkType') != 'SEARCH':
            raise AppError('歷史關鍵字範圍未核對。')
        words[cid].append(str(r.get('adGroupCriterion', {}).get('keyword', {}).get('text', '')))
        keyword_impressions[cid] += number(r.get('metrics', {}).get('impressions'))
    sums, days, seen = {}, {cid: set() for cid in chosen}, set()
    for row in daily:
        cid = str(row.get('campaign', {}).get('id', '')); day = row.get('segments', {}).get('date', '')
        if cid not in chosen or (cid, day) in seen or not since <= day <= until or row.get('segments', {}).get('adNetworkType') != 'SEARCH':
            raise AppError('搜尋每日資料範圍、聯播網或重複列未核對。')
        seen.add((cid, day)); t = _totals(row)
        values = tuple(Decimal(t[k]) for k in ('cost_micros', 'impressions', 'clicks'))
        sums[cid] = tuple(a+b for a, b in zip(sums.get(cid, (Decimal(0),)*3), values))
        if values[1] > 0:
            days[cid].add(day)
    output = []
    for cid, (name, (region, kind)) in chosen.items():
        r = {'campaign_id': cid, 'campaign_name': name, 'region': region, 'kind': kind,
             'account_key': account['key'], 'currency': base['currency'], 'timezone': base['timezone'],
             'since': since, 'until': until, 'status': 'unreported', 'scenario': None,
             'scenario_reason': '本期間未回傳活動實績；不能當作零需求。'}
        if cid in whole:
            t = _totals(whole[cid]); r.update({'historical': t, 'status': 'observed' if any(Decimal(t[k]) > 0 for k in ('cost', 'impressions', 'clicks')) else 'zero_delivery'})
            if r['status'] == 'zero_delivery':
                r['scenario_reason'] = 'API已回傳零投放實績；沒有可用的曝光比重，不推估零需求。'
        if cid in search:
            t = _totals(search[cid]); r['google_search'] = t
            if tuple(Decimal(t[k]) for k in ('cost_micros', 'impressions', 'clicks')) != sums.get(cid, (Decimal(0),)*3):
                raise AppError('Google 搜尋逐日與整段實績不一致，保留上次資料，暫不覆蓋。')
            if cid not in whole or any(Decimal(t[k]) > Decimal(r['historical'][k]) for k in ('cost_micros', 'impressions', 'clicks')):
                raise AppError('Google 搜尋實績超過活動總計，暫不覆蓋。')
            m = search[cid]['metrics']
            r['shares'] = {k: str(m[k]) if k in m else None for k in ('searchImpressionShare', 'searchBudgetLostImpressionShare', 'searchRankLostImpressionShare')}
            # Served historical keywords, not today's enabled keyword inventory.
            branded = bool(words[cid]) and keyword_impressions[cid] == Decimal(t['impressions']) and all(w and any(t in w.casefold() for t in ('森森', 'mori')) for w in words[cid])
            r['brand_scope'] = 'historical_keywords_verified' if branded else 'needs_review'
            nonbrand_count = sum(not w or not any(t in w.casefold() for t in ('森森', 'mori')) for w in words[cid])
            r['keyword_audit'] = {'observed_impressions': str(keyword_impressions[cid]), 'search_impressions': t['impressions'], 'nonbrand_keyword_count': nonbrand_count}
            try:
                if not branded:
                    raise AppError(keyword_error or ('歷史曝光關鍵字含 '+str(nonbrand_count)+' 項未辨識為品牌字；不推估純品牌量體。' if nonbrand_count else '歷史關鍵字曝光 '+str(keyword_impressions[cid])+'／搜尋曝光 '+t['impressions']+'，尚未完整對齊；保留活動實績，暫不推估純品牌量體。'))
                r['scenario'] = estimate(search[cid], since, until, len(days[cid])); r['scenario_reason'] = None
            except AppError as exc:
                r['scenario_reason'] = str(exc)
            r['observed_days'] = len(days[cid])
        elif cid in sums:
            raise AppError('有搜尋每日資料但未取得整段實績，暫不覆蓋。')
        output.append(r)
    return {**base, 'rows': output}


def refresh(store, settings, gid, factory, now=None):
    now = now or datetime.now(TAIPEI)
    s = scope(settings, gid, now.astimezone(TAIPEI).date())
    if s['until'] < s['since']:
        raise AppError('此專案尚未開始，暫無可讀取的歷史資料。')
    # Read the lease before collecting. A competing update must not be overwritten.
    _, sha = store.read(s['path'], {})
    accounts = [collect_account(factory(a), a, s['since'], s['until']) for a in s['accounts']]
    snapshot = {k: s[k] for k in ('id', 'name', 'since', 'until', 'planned_until', 'signature')}
    snapshot.update(version=VERSION, updated_at=now.isoformat(), accounts=accounts,
                    basis='campaign_window_all_ads', source='Google Ads API',
                    scope_note='專案期間內三類品牌搜尋活動的整體實績，包含同活動其他廣告；不是只歸案此專案的訂位成果。')
    store.write(s['path'], snapshot, sha, message='更新專案地區搜尋承接快照 [skip ci]')
    return snapshot


def selected_rows(snapshot, region='全部地區', kind='全部類型'):
    return [r for a in snapshot.get('accounts', []) for r in a.get('rows', [])
            if (region == '全部地區' or r['region'] == region) and (kind == '全部類型' or r['kind'] == kind)]


def matrix(snapshot):
    rows = selected_rows(snapshot)
    out = []
    for region in REGIONS:
        for kind in KINDS:
            part = [r for r in rows if r['region'] == region and r['kind'] == kind]
            status = '未找到此類活動' if not part else '實績已取得' if all(r['status'] in ('observed', 'zero_delivery') for r in part) else '本期未回傳投放資料'
            out.append({'地區': region, '類型': kind, '實績狀態': status,
                        '活動數': len(part), '可試算活動': sum(bool(r.get('scenario')) for r in part),
                        '花費': str(sum((Decimal(r['historical']['cost']) for r in part), Decimal(0))) if part and all('historical' in r for r in part) and len({r['currency'] for r in part}) == 1 else None})
    return out


def export_report(snapshot, rows):
    # Explicit allowlist; no settings, customer lists, credentials, keyword text or raw payload.
    output = []
    for r in rows:
        output.append({k: r.get(k) for k in ('account_key', 'campaign_id', 'campaign_name', 'region', 'kind', 'currency', 'timezone', 'since', 'until', 'status', 'brand_scope', 'observed_days', 'scenario_reason')}
                      | {'historical_' + k: r.get('historical', {}).get(k) for k in ('cost', 'cost_micros', 'impressions', 'clicks')}
                      | {'google_search_' + k: r.get('google_search', {}).get(k) for k in ('cost', 'cost_micros', 'impressions', 'clicks')}
                      | {'share_' + k: r.get('shares', {}).get(k) for k in ('searchImpressionShare', 'searchBudgetLostImpressionShare', 'searchRankLostImpressionShare')}
                      | {k: r.get('scenario', {}).get(k) if r.get('scenario') else None for k in ('budget_recovery_cost', 'full_eligibility_cost', 'eligible_impressions_estimate')})
    return {'metadata': {k: snapshot.get(k) for k in ('name', 'since', 'until', 'planned_until', 'updated_at', 'source', 'scope_note')}, 'tables': {'regional_brand_search': output}}
