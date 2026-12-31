"""Keep one complete, compatible decision cohort during partial API failures.

Never join fresh Meta with retained Google or relabel retained history as new.
"""
import copy
from mori.core import AppError
from mori.owner_decision import joint_projects
from mori.project_types import festival_groups


def expected_platforms(settings, projects):
    accounts = {a['key']:a for a in settings.get('accounts',[])}
    return {p['id']:{accounts[x['account_key']]['platform'] for x in settings.get('projects',[])
                    if x.get('group_id') == p['id'] and x.get('account_key') in accounts} for p in projects}


def source(snapshot):
    return {k:copy.deepcopy(snapshot.get(k)) for k in ('source_signature','updated_at','mature_through','projects')}


def valid(candidate, signature, settings):
    if not isinstance(candidate,dict) or candidate.get('source_signature') != signature:
        return False
    if not all(candidate.get(k) for k in ('updated_at','mature_through','projects')):
        return False
    projects = candidate['projects']
    if any(c.get('bookings_valid',p.get('bookings_valid')) is not True
           for p in projects for c in p.get('components',[])):
        return False
    cutoff = str(candidate['updated_at'])[:10]
    required = {g['id'] for g in festival_groups(settings) if any(
        p.get('group_id') == g['id'] and p.get('start','9999') <= cutoff for p in settings.get('projects',[]))}
    if {p['id'] for p in projects} != required:
        return False
    try:
        _, reason = joint_projects(projects, expected_platforms=expected_platforms(settings,projects))
        return reason is None
    except (AppError,KeyError,TypeError,ValueError):
        return False


def retain(current, previous, settings):
    signature = current.get('source_signature')
    candidates = [source(current),previous.get('decision_source'),source(previous)]
    for index, candidate in enumerate(candidates):
        if valid(candidate,signature,settings):
            return {**copy.deepcopy(candidate), 'retained':index != 0,
                    'last_attempt':current.get('updated_at'),
                    'diagnostics':copy.deepcopy(current.get('source_diagnostics',[])) if index != 0 else []}
    return None


def view(snapshot, settings):
    """Only decision rendering uses this cohort; current Meta stays intact."""
    retained = snapshot.get('decision_source')
    if not valid(retained,snapshot.get('source_signature'),settings):
        return snapshot, None
    if retained.get('updated_at') == snapshot.get('updated_at') and not snapshot.get('last_error'):
        return snapshot, None
    diagnostics=copy.deepcopy(retained.get('diagnostics',[]))
    if snapshot.get('last_error'):
        diagnostics.append({'platform':'refresh','reason':snapshot['last_error'],
                            'attempted_at':snapshot.get('last_attempt')})
    provenance = {'retained':True,'updated_at':retained['updated_at'],
        'mature_through':retained['mature_through'],
        'last_attempt':snapshot.get('last_attempt') or retained.get('last_attempt') or snapshot.get('updated_at'),
        'diagnostics':diagnostics}
    return {**snapshot, **{k:retained[k] for k in ('projects','updated_at','mature_through')},
            'decision_source_status':provenance}, provenance
