"""Planning references for mixed history; result targets never fabricate identities."""
from decimal import Decimal,ROUND_HALF_UP
from mori.customer_mix import policy, ready
from mori.festival_decision import FINANCE_SCOPE, VERSION, analyze, planning_config
from mori.investment_model import unit_economics
from mori.owner_decision import owner_answers, metrics, solve_answers


def display_groups(point):
    """Conserve the displayed integer total; retain all raw forecast precision."""
    total=int(Decimal(str(point['bookings'])).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    new=int(Decimal(str(point['target_new_groups'])).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    return total,new,total-new


def capture_targets(sources, days, cfg):
    """Conditional capture budgets, never a floor or the total investment ceiling."""
    from mori.festival_decision import capacity_constraints
    _, capacities = capacity_constraints(sources, days, cfg)
    for c in capacities:
        if c['stream'] == 'meta_retention':
            c['target'] = .8
            if c.get('lower_cash') is not None:
                c['lower_cash'] *= .8
                c['upper_cash'] *= .8
            c['basis'] = '母體 × 80% × 歷史每日頻次 × 規劃天數 × CPM ÷ 1,000；非保證觸及，非總預算上限'
    return capacities


def plan(projects, through, days, cfg=None, expected=None, sources=None):
    cfg = planning_config(cfg)
    p = policy(cfg.get('customer_mix'))
    cfg['customer_mix'] = p
    # Use the strict mix-constrained solver only with explicit per-stream rates.
    # Mixed historical outcomes remain usable references, without inventing rates.
    if ready(p):
        # A capture target is not a hard maximum on repeat exposure or spend.
        answer = analyze(projects, through, days, cfg, expected, None)
        return {**answer, 'capacities': capture_targets(sources or {}, days, cfg),
                'planning_basis': 'calibrated_mix', 'customer_mix': p}
    projects = [x for x in projects if x.get('category', '檔期') == '檔期']
    base = owner_answers(projects, through, days, cfg, expected)
    capacities = capture_targets(sources or {}, days, cfg)
    empty = {'version': VERSION, 'planning_basis': 'mixed_history_reference',
             'customer_mix': p, 'mix_validated': False, 'status': base['status'],
             'efficiency': None, 'efficiency_reference': None, 'ceiling': None,
             'scenarios': [], 'milestones': [], 'validation_start': None, 'curve': [], 'capacities': capacities,
             'fit': base.get('fit', {}), 'diagnostics': base.get('diagnostics', []),
             'flight_sensitivity': base.get('flight_sensitivity', {}),
             'days': days, 'through': str(through),
             'training_ids': [x['id'] for x in base.get('diagnostics', []) if x.get('included')],
             'basis': '歷史混投的雙平台總成效；未驗證3：7的達成成本，不能當成已滿足比例的投資建議。'}
    if base['status'] != 'estimated':
        return {**empty, 'reason': base.get('reason', '歷史曲線未通過校準。')}
    fit = base['fit']
    low, high = fit['ranges']['all']
    share = float(p['target_new_share'])
    revenue = float(unit_economics(cfg)['expected_revenue'])
    margin = float(cfg['margin'])

    def enrich(point):
        if not point: return None
        q = point['bookings']
        return {**point, 'allocations': {}, 'revenue': q * revenue,
                'profit_estimate': q * revenue * margin,
                'planning_basis': 'mixed_history_reference', 'mix_validated': False,
                'target_new_groups': q * share, 'target_returning_groups': q * (1-share),
                'target_new_share': share,
                'new_bookings_estimate': None, 'returning_bookings_estimate': None,
                'new_share_estimate': None}

    sweet = base.get('sweet')
    if sweet and (sweet.get('extrapolated') or sweet['budget'] > FINANCE_SCOPE):
        sweet = None
    # A support boundary is a reference, not an identified interior sweet spot.
    supported_high = min(high, FINANCE_SCOPE/days)
    candidates = []
    if supported_high >= low:
        candidates = [metrics(fit, low+(supported_high-low)*i/160, days) for i in range(161)]
    reference = min((x for x in candidates if x and x['average_cpa'] is not None),
                    key=lambda x: x['average_cpa'], default=None)
    if reference: reference = {**reference, 'extrapolated': False, 'efficiency_scope': 'boundary_reference'}
    ceiling = base.get('ceiling')
    reason = base.get('ceiling_reason')
    if ceiling and ceiling['budget'] > FINANCE_SCOPE:
        ceiling = None
        reason = '門檻交點超過200萬元財務假設範圍；尚不能把200萬元當成加碼上限。'
    curve = [enrich(x) for x in base['curve'] if x['budget'] <= FINANCE_SCOPE]
    milestones = []
    previous_tier = None
    for target in sorted({v for v in (50., 100., 150., float(cfg['reference_cpa'])) if v <= float(cfg['reference_cpa'])}):
        solved = solve_answers(fit, days, target)
        point = enrich(solved.get('ceiling'))
        if point and point['budget'] > FINANCE_SCOPE:
            point = None
        if point:
            point = {**point, 'target_marginal_cpa': target,
                'decision': '邊際CPA $'+format(target,'g'), 'efficiency_scope':'management_validation_tier',
                'additional_cash':point['budget']-previous_tier['budget'] if previous_tier else None,
                'additional_bookings':point['bookings']-previous_tier['bookings'] if previous_tier else None}
            point['interval_additional_cpa']=point['additional_cash']/point['additional_bookings'] if point.get('additional_bookings') and point['additional_bookings']>0 else None
            previous_tier = point
        milestones.append({'target_marginal_cpa':target,'point':point,
            'reason':None if point else solved.get('ceiling_reason') or '交點超出財務假設範圍，未用邊界代替。'})
    validation_start = milestones[0]['point'] if milestones else None
    points = [('歷史效率甜蜜點參考', enrich(sweet)) if sweet else
              ('歷史範圍效率參考', enrich(reference)), ('加碼上限情境', enrich(ceiling))]
    scenarios = []
    previous = None
    for label, point in sorted(((label, point) for label, point in points if point), key=lambda v: v[1]['budget']):
        point = {**point, 'decision': label,
                 'additional_cash': point['budget']-previous['budget'] if previous else None,
                 'additional_profit_estimate': point['profit_estimate']-previous['profit_estimate'] if previous else None}
        scenarios.append(point)
        previous = point
    answer = {**empty, 'status': 'estimated', 'efficiency': enrich(sweet),
            'efficiency_reference': None if sweet else enrich(reference), 'ceiling': enrich(ceiling),
            'ceiling_reason': reason, 'curve': curve, 'scenarios': scenarios,
            'validation_start': validation_start, 'milestones': milestones,
            'efficiency_range': [low*days, supported_high*days] if supported_high >= low else None,
            'efficiency_reason': None if sweet else '尚未辨識歷史強度範圍內的唯一最低點，先列範圍內的效率參考。',
            'training_ids': fit.get('eligible_ids', []),
            'reason': '可估整體預算參考；新舊客取得成本未校準，3：7僅列為待達成的組數目標。'}
    from mori.festival_recommendation import brief
    return {**answer,'decision_brief':brief(answer,projects,through,days,cfg)}
