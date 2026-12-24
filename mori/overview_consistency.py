"""One immutable full-project daily cohort; requested dates are local projections."""
from copy import deepcopy
from datetime import date
import hashlib

from mori.overview_data import project_groups, reporting_end

VERSION = 'project_daily_cohort_v3_observation'


def project_period(settings, keys, selected, today):
    group = project_groups(settings, keys).get(selected) if selected != 'all' else None
    if not group or not group['plans']:
        return None
    start = min(p['start'] for p in group['plans'])
    end = (str(today) if group['group'].get('reporting', {}).get('mode') == 'rolling' else
           min(max(reporting_end(p) for p in group['plans']), str(today)))
    return (date.fromisoformat(start), date.fromisoformat(end)) if start <= end else None


def project_view(view, requested, source_period):
    result = deepcopy(view)
    result['period'] = tuple(map(str, requested))
    result['source_period'] = tuple(map(str, source_period))
    result['source_batch'] = hashlib.sha256(str(view['at']).encode()).hexdigest()[:12]
    result['booking_source_basis'] = VERSION
    return result


def cache_period(settings, keys, selected, source_period):
    """Rolling snapshots keep one stable key; only explicit refresh advances it."""
    group = project_groups(settings, keys).get(selected) if selected != 'all' else None
    if group and group['group'].get('reporting', {}).get('mode') == 'rolling':
        from mori.observation import policy
        return source_period[0], date.fromisoformat(policy(group['group'])['flight_end'])
    return source_period


def ensure_period_costs(view, settings, selected, accounts, provider_for, requested):
    """Explicit-read-only: cost requests never replace the cohort's booking rows."""
    from mori.meta_spend_audit import collect
    group = project_groups(settings).get(selected)
    if not group or not view.get('source_period'):
        return False
    changed = False
    for report in view['reports']:
        key = report['account_key']
        account = accounts[key]
        if account['platform'] != 'meta':
            continue
        plans = [p for p in group['plans'] if p['account_key'] == key]
        if not plans:
            continue
        windows = {(max(str(requested[0]), p['start'], view['source_period'][0]),
                    min(str(requested[1]), reporting_end(p), view['source_period'][1])) for p in plans}
        ready = {(a['since'], a['until']) for a in report.get('meta_spend_audits', [])
                 if a.get('status') == 'ready'}
        missing = {w for w in windows if w[0] <= w[1] and w not in ready}
        if not missing:
            continue
        # Drop failed duplicates, retaining successful audits from this same cohort.
        report['meta_spend_audits'] = [a for a in report.get('meta_spend_audits', [])
                                     if (a['since'], a['until']) not in missing]
        collect(report, account, provider_for(account), missing)
        changed = True
    return changed
