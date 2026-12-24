"""Session-local optional history refresh and deterministic export invalidation."""
import hashlib
import json
from datetime import datetime
from mori.core import TAIPEI


def source_signature(settings, keys, context=''):
    payload = [settings, sorted(keys), context]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def optional_benchmarks(state, settings, keys, today, fetch, refresh=False, context=''):
    from mori.overview_benchmarks import collect_benchmarks
    signature = source_signature(settings, keys, context)
    cached = state.get('overview_history_snapshot')
    if refresh:
        result = collect_benchmarks(settings, keys, today, fetch)
        result['updated_at'] = datetime.now(TAIPEI).isoformat()
        state['overview_history_snapshot'] = (signature, result)
        return result
    if cached and cached[0] == signature:
        return cached[1]
    return {'projects': [], 'errors': [], 'not_loaded': True}


def export_signature(settings, selected, period, view, extra=None):
    # A read creates a new immutable session snapshot at view['at']; filters and
    # all settings still participate, including changed finance assumptions.
    return source_signature(settings, view.get('keys', []),
        json.dumps(['project_daily_cohort_v3_observation|meta_zero_cost_actions_v1', selected, list(map(str, period)), view.get('at'), view.get('errors', []), extra],
                   sort_keys=True, default=str))
