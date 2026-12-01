"""One Meta interaction definition shared by readers, tables, trends and models.

Ads Insights actions: reactions + comments + shares + saves.
No post/page engagement aggregates, clicks, photo views or video plays.
"""
from decimal import Decimal, InvalidOperation

META_INTERACTION_BASIS = 'meta_reactions_comments_shares_saves_v1'
PARTS = {
    'interaction_reactions': 'post_reaction',
    'interaction_comments': 'comment',
    'interaction_shares': 'post',
    'interaction_saves': 'onsite_conversion.post_save',
}
ACTION_TYPES = frozenset(PARTS.values())


def finite_count(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        count = Decimal(str(value))
        return count if count.is_finite() and count >= 0 else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def meta_interaction_fields(actions):
    """Absent actions in a successful response mean zero; malformed data stays unknown."""
    counts = {key: Decimal(0) for key in PARTS}
    if isinstance(actions, dict):
        items = list(actions.items()) if all(isinstance(key,str) for key in actions) else None
    elif isinstance(actions, list):
        if any(not isinstance(item, dict) or not isinstance(item.get('action_type'),str) for item in actions):
            items = None
        else:
            items = [(item['action_type'], item.get('value')) for item in actions]
    else:
        items = None
    if items is None:
        counts = dict.fromkeys(PARTS)
    else:
        seen = set()
        for action, value in items:
            if action not in ACTION_TYPES:
                continue
            key = next(key for key, name in PARTS.items() if name == action)
            counts[key] = None if action in seen else finite_count(value)
            seen.add(action)
    total = None if any(v is None for v in counts.values()) else sum(counts.values(), Decimal(0))
    return {**{k: None if v is None else float(v) for k, v in counts.items()},
            'meta_interactions': None if total is None else float(total),
            'meta_interaction_basis': META_INTERACTION_BASIS}


def interaction_value(row):
    if row.get('platform') != 'meta':
        return None
    if row.get('meta_interaction_basis') == META_INTERACTION_BASIS:
        return finite_count(row.get('meta_interactions'))
    raw = row.get('actions_raw')
    # Old snapshots can be recalculated only from original action components.
    if not isinstance(raw, (dict, list)):
        return None
    return finite_count(meta_interaction_fields(raw)['meta_interactions'])


def interaction_total(frame):
    if frame.empty or set(frame.platform) != {'meta'}:
        return None
    values = [interaction_value(row) for row in frame.to_dict('records')]
    return None if any(value is None for value in values) else sum(values, Decimal(0))


def normalize_interaction_row(source):
    row = dict(source)
    row.pop('engagements', None)
    row.pop('interactions', None)
    if row.get('platform') == 'meta':
        if row.get('meta_interaction_basis') != META_INTERACTION_BASIS:
            row.update(meta_interaction_fields(row.get('actions_raw')))
    else:
        for field in (*PARTS, 'meta_interactions', 'meta_interaction_basis', 'interaction_rate', 'cpe', 'cost_per_interaction'):
            row.pop(field, None)
    return row
