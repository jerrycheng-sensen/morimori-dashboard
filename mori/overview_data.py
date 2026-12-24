"""Shared, snapshot-only project attribution and weighted overview metrics."""
from datetime import date
from decimal import Decimal, InvalidOperation
import re

from mori.project_matching import conditions, verified_match


META_OBJECTIVES = {
    'OUTCOME_AWARENESS': '曝光', 'BRAND_AWARENESS': '曝光', 'REACH': '曝光',
    'LOCAL_AWARENESS': '曝光', 'OUTCOME_TRAFFIC': '流量', 'LINK_CLICKS': '流量',
    'OUTCOME_ENGAGEMENT': '互動', 'POST_ENGAGEMENT': '互動', 'PAGE_LIKES': '互動',
    'EVENT_RESPONSES': '互動', 'VIDEO_VIEWS': '互動', 'OUTCOME_SALES': '轉換',
    'CONVERSIONS': '轉換', 'PRODUCT_CATALOG_SALES': '轉換',
    'OUTCOME_LEADS': '轉換', 'LEAD_GENERATION': '轉換',
}


def activity_type(row):
    if row.get('platform') == 'meta':
        kind = META_OBJECTIVES.get(row.get('campaign_objective'))
        if kind:
            return kind
        prefix = re.split(r'[|｜]', str(row.get('campaign_name') or ''))[0].strip()
        hits = [k for k in ('曝光', '流量', '互動', '轉換') if k in prefix]
        return hits[0] if len(hits) == 1 else '待分類'
    return {'SEARCH': '搜尋', 'PERFORMANCE_MAX': 'PMAX'}.get(row.get('channel'), '其他')


def strategy(row):
    text = ' '.join(str(row.get(k) or '') for k in ('campaign_name', 'adset_name'))
    kind = activity_type(row)
    if row.get('platform') == 'meta':
        if kind != '轉換':
            return kind
        return '再行銷' if '再行銷' in text else '新客' if '新客' in text else '未分類'
    if kind != '搜尋':
        return kind
    if '品牌' not in text:
        return '非品牌' if '非品牌' in text or '新客' in text else '未分類'
    if '非品牌' in text:
        return '非品牌'
    if any(t in text for t in ('門店', '地區')):
        return '品牌＋門店／地區'
    if '高意圖' in text:
        return '品牌＋高意圖'
    return '品牌核心' if '核心' in text else '品牌／待細分'


def reporting_end(plan, settings=None):
    """Observation end can outlive planned delivery; never edit budget dates."""
    from mori.observation import reporting_plan
    observed = reporting_plan(plan, settings)
    return max(plan['end'], observed.get('report_end') or plan['end'])


def project_groups(settings, keys=None):
    names = {g['id']: g for g in settings.get('project_groups', [])}
    result = {}
    for plan in settings.get('projects', []):
        if keys is not None and plan['account_key'] not in keys:
            continue
        gid = plan.get('group_id') or 'plan:' + plan['id']
        item = result.setdefault(gid, {'id': gid, 'name': names.get(gid, plan)['name'],
                                     'plans': [], 'group': names.get(gid, plan)})
        from mori.observation import reporting_plan
        item['plans'].append(reporting_plan(plan, settings))
    return result


def project_slice(frame, plans, period, settings=None):
    selected = set()
    overrides = {}
    for plan in plans:
        from mori.observation import reporting_plan, unit, has_delivery
        plan = reporting_plan(plan, settings)
        start, end = max(str(period[0]), plan['start']), min(str(period[1]), reporting_end(plan, settings))
        if start > end:
            continue
        rows = frame[(frame.account_key == plan['account_key']) &
                     (frame.date.astype(str) >= start) & (frame.date.astype(str) <= end)]
        flight_end = plan.get('flight_end') or end
        eligible = None
        # Meta project names are the user's attribution boundary. Do not add
        # delivery/old-ID restrictions that discard valid matching purchases.
        if end > flight_end and not (rows.platform == 'meta').all():
            anchors = frame[(frame.account_key == plan['account_key']) &
                            (frame.date.astype(str) >= plan['start']) & (frame.date.astype(str) <= flight_end)]
            eligible = {unit(r) for r in anchors.to_dict('records') if verified_match(plan,r) is True and unit(r) is not None}
            tail = rows[rows.date.astype(str) > flight_end]
            if any(unit(r) in eligible and has_delivery(r) for r in tail.to_dict('records')):
                return frame.iloc[:0], '檔期後原廣告仍有投放，無法把後續成果全部視為回補；請拆分專案或固定觀察期間。'
        for index, row in rows.iterrows():
            if str(row['date']) > flight_end and eligible is not None and unit(row) not in eligible:
                continue
            # A campaign total cannot substitute for a matched ad/asset-group.
            if row.platform == 'google' and (plan.get('assigned_units') or
                    any(c['field'] != 'campaign_name' for c in conditions(plan))):
                if row.get('attribution_detail', False) != True:
                    return frame.iloc[:0], 'Google 專案缺少廣告／素材群組明細，請更新資料。'
            if any(c['field'] not in row.index for c in conditions(plan)):
                return frame.iloc[:0], '缺少專案認列欄位，請更新資料。'
            matched = verified_match(plan, row.to_dict())
            if matched is None:
                return frame.iloc[:0], '部分廣告名稱尚未核對，暫不列出專案合計。'
            if matched:
                selected.add(index)
                if settings and row.platform == 'google' and row.get('booking_category') != 'BOOK_APPOINTMENT':
                    timelines = settings.get('festival_model', {}).get('booking_timelines', {}).get(plan['id'], [])
                    if timelines:
                        rules = [r for r in timelines if r['since'] <= str(row['date']) <= r['until']]
                        if len(rules) != 1:
                            return frame.iloc[:0], '歷史訂位事件期間有缺口或重疊，請核對事件設定。'
                        ids = rules[0].get('google_action_ids', [])
                        if not row.get('events_audited') or not set(ids) <= set(row.get('event_catalog_ids') or []):
                            return frame.iloc[:0], '歷史訂位事件未完整取得，請更新資料。'
                        count = sum((Decimal(str((row.get('event_counts') or {}).get(e, 0))) for e in ids), Decimal(0))
                        if index in overrides and overrides[index] != count:
                            return frame.iloc[:0], '同一廣告被指定不同訂位事件，請釐清歸案。'
                        overrides[index] = count
    result = frame.loc[sorted(selected)].copy()
    if overrides:
        result['conversions'] = result['conversions'].astype(float)
    for index, count in overrides.items():
        result.at[index, 'conversions'] = float(count)
        result.at[index, 'conversion_raw'] = str(count)
    return result, ''


def known_sum(frame, field):
    if field not in frame or frame[field].isna().any():
        return None
    return sum((Decimal(str(v)) for v in frame[field]), Decimal(0))


def divide(a, b):
    # API reach is float; accounting uses Decimal. Normalize both before any
    # arithmetic, also rejecting NaN/infinity and zero denominators.
    try:
        a, b = Decimal(str(a)), Decimal(str(b))
        return a / b if a.is_finite() and b.is_finite() and b > 0 else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def metrics(frame, cash=False, cfg=None, *, reports=None, period=None):
    import pandas as pd
    from mori.investment_model import config, factor
    cfg = config(cfg)
    cost = sum((Decimal(str(r.get('spend_raw') if pd.notna(r.get('spend_raw')) else r['spend'])) *
                (factor(r['platform'], cfg) if cash else 1) for r in frame.to_dict('records')), Decimal(0))
    spend_basis = 'daily_api_sum'
    if reports is not None and not frame.empty and (frame.platform == 'meta').any():
        from mori.meta_spend_audit import reconcile
        audits, _ = reconcile(frame, reports, period) if period is not None and len(period) == 2 else ([], [])
        if audits and all(a['period_spend'] is not None for a in audits):
            meta_daily = sum((Decimal(a['daily_spend']) for a in audits), Decimal(0))
            meta_period = sum((Decimal(a['period_spend']) for a in audits), Decimal(0))
            multiplier = factor('meta', cfg) if cash else Decimal(1)
            cost = cost - meta_daily * multiplier + meta_period * multiplier
            spend_basis = 'meta_all_days; google_original_cost'
        else:
            cost = None
            spend_basis = 'period_cost_unavailable'
    bookings, clicks, impressions = (known_sum(frame, k) for k in ('conversions', 'clicks', 'impressions'))
    from mori.interaction_metrics import interaction_total
    landing, engagement = known_sum(frame, 'landing_views'), interaction_total(frame)
    outbound = known_sum(frame, 'outbound_clicks')
    all_clicks = known_sum(frame, 'all_clicks')
    return {'spend': cost, 'spend_basis': spend_basis, 'bookings': bookings, 'cpa': divide(cost, bookings),
            'clicks': clicks, 'impressions': impressions, 'landing': landing, 'engagement': engagement,
            'cpc': divide(cost, clicks), 'cpm': divide(None if cost is None else cost * 1000, impressions),
            'ctr': divide(clicks, impressions), 'landing_cost': divide(cost, landing),
            'outbound_clicks': outbound, 'outbound_ctr': divide(outbound, impressions),
            'landing_rate': divide(landing, clicks), 'cpe': divide(cost, engagement),
            'booking_click_rate': divide(bookings, clicks),
            'all_clicks': all_clicks, 'all_cpc': divide(cost, all_clicks),
            'outbound_cpc': divide(cost, outbound)}


def reach_for(frame, reports, period):
    """Use only API-returned exact sets; never add ad/day/campaign reach."""
    if frame.empty or set(frame.platform) != {'meta'} or frame.account_key.nunique() != 1:
        return None
    key = frame.account_key.iloc[0]
    ids = sorted(set(str(x) for x in frame.ad_id)) if 'ad_id' in frame else []
    for report in reports:
        if report.get('account_key') != key:
            continue
        # A project may clip the dates of an otherwise identical set of ads.
        # Whole-query reach cannot stand in for that partial date selection.
        whole = [r for r in report.get('rows', []) if str(r.get('ad_id')) in ids]
        signature = lambda rows: {(str(r.get('ad_id')), str(r.get('date'))) for r in rows}
        if signature(whole) != signature(frame.to_dict('records')):
            continue
        for item in report.get('reach_metrics', []):
            if (item.get('since'), item.get('until')) != tuple(map(str, period)):
                continue
            if item.get('scope') == 'selection' and sorted(item.get('ad_ids', [])) == ids:
                return item.get('reach')
            if item.get('scope') in ('ad', 'adset'):
                field = item['scope'] + '_id'
                if field in frame and frame[field].astype(str).nunique() == 1:
                    identifier = str(frame[field].iloc[0])
                    whole_scope = [r for r in report.get('rows', []) if str(r.get(field)) == identifier]
                    if (str(item.get(field)) == identifier and len(whole_scope) == len(frame)
                            and signature(whole_scope) == signature(frame.to_dict('records'))):
                        return item.get('reach')
            if item.get('scope') == 'campaign' and frame.campaign_id.nunique() == 1:
                cid = str(frame.campaign_id.iloc[0])
                whole = [r for r in report.get('rows', []) if str(r.get('campaign_id')) == cid]
                if len(whole) == len(frame) and str(item.get('campaign_id')) == cid:
                    return item.get('reach')
            if item.get('scope') == 'account' and len(report.get('rows', [])) == len(frame):
                return item.get('reach')
    return None


def adjusted_budget(plans, settings, through):
    from mori.budget_ledger import balance
    return sum((Decimal(str(balance(settings, p['id'], date.fromisoformat(str(through)))['adjusted']))
                for p in plans), Decimal(0))


def ownership_audit(frame, groups, period):
    owners = {}
    issues = []
    for gid, group in groups.items():
        part, issue = project_slice(frame, group['plans'], period)
        if issue:
            issues.append(group['name'] + '：' + issue)
            continue
        for index in part.index:
            owners.setdefault(index, set()).add(gid)
    conflicts = {i for i, ids in owners.items() if len(ids) > 1}
    return {'conflicts': conflicts, 'unassigned': set(frame.index) - set(owners), 'issues': issues}
