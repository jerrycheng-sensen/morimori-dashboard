"""Explicit refresh boundary; render/filter functions never call a provider."""
from decimal import Decimal
from datetime import datetime

from mori.core import AppError, TAIPEI
from mori.overview_data import activity_type, strategy, project_groups, project_slice, reporting_end


def fetch_overview_account(account, provider, start, end, settings, selected='all'):
    import pandas as pd
    read_started = datetime.now(TAIPEI).isoformat(timespec='seconds')
    report = {**provider.fetch_overview(account, start, end), 'account_key': account['key'], 'read_started_at': read_started}
    if account['platform'] == 'google':
        catalog = {str(e['id']): e.get('name', '') for e in report.get('event_catalog', [])}
        events = {}
        for item in report.get('event_rows', []):
            key = (str(item['campaign_id']), str(item['unit_id']), item['date'])
            events.setdefault(key, {})[item['event_id']] = item['value']
        for row in report['rows']:
            key = (str(row['campaign_id']), str(row.get('asset_group_id') or row.get('ad_id')), row['date'])
            row['event_counts'] = events.get(key, {})
            row['event_catalog_ids'] = list(catalog)
            row['events_audited'] = report.get('events_audited', False)
        return report
    frame = pd.DataFrame(report['rows'])
    if frame.empty:
        return report
    groups = project_groups(settings, [account['key']])
    from mori.meta_spend_audit import collect
    audit_windows = {(str(start), str(end))}
    if selected in groups:
        audit_windows.update((max(str(start), p['start']), min(str(end), reporting_end(p))) for p in groups[selected]['plans'])
    collect(report, account, provider, audit_windows)
    if selected != 'all' and selected in groups:
        group = groups[selected]
        # Exact reach is only valid for one shared account/date scope.
        windows = {(max(str(start), p['start']), min(str(end), reporting_end(p))) for p in group['plans']}
        if len(windows) != 1 or next(iter(windows)) != (str(start), str(end)):
            return report
        frame, issue = project_slice(frame, group['plans'], (start, end))
        if issue:
            return report
    if hasattr(provider,'fetch_selection_daily_reach'):
        try:
            daily=provider.fetch_selection_daily_reach(account,list(frame.ad_id),start,end)
            if daily:report.setdefault('daily_reach_metrics',[]).append(daily)
        except AppError:
            report.setdefault('overview_warnings',[]).append('每日去重觸及未取得；不相加廣告觸及代替。')
    selections = [frame]
    for kind in ('曝光', '流量', '互動', '轉換'):
        mask = [activity_type(r) == kind for r in frame.to_dict('records')]
        selections.append(frame.loc[mask])
    for kind in ('再行銷', '新客'):
        selections.append(frame.loc[[strategy(r) == kind for r in frame.to_dict('records')]])
    seen = set()
    for part in selections:
        if part.empty:
            continue
        ids = tuple(sorted(set(str(v) for v in part.ad_id)))
        if ids in seen:
            continue
        seen.add(ids)
        try:
            result = provider.fetch_selection_reach(account, ids, start, end)
            if result:
                report.setdefault('reach_metrics', []).append(result)
        except AppError:
            report.setdefault('overview_warnings', []).append('部分廣告類型的整段觸及未取得；不以人數相加替代。')
    return report


def daily_reach_for(frame,reports,period):
    if frame.empty or 'ad_id' not in frame or set(frame.platform)!={'meta'} or frame.account_key.nunique()!=1:return None
    ids=sorted(set(str(x) for x in frame.ad_id))
    signature=lambda rows:{(str(r['ad_id']),str(r['date'])) for r in rows}
    for report in reports:
        if report.get('account_key')!=frame.account_key.iloc[0]:continue
        whole=[r for r in report['rows'] if str(r['ad_id']) in ids]
        if signature(whole)!=signature(frame.to_dict('records')):continue
        for item in report.get('daily_reach_metrics',[]):
            if sorted(item['ad_ids'])==ids and (item['since'],item['until'])==tuple(map(str,period)):
                return item['values']
    return None
