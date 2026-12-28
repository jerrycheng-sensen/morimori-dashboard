"""Customer-result mix policies; ad targeting names never prove customer identity."""
import math
from itertools import product
from datetime import date
from decimal import Decimal
from mori.core import AppError

STREAMS = ('meta_retention', 'google_brand', 'growth')
REFERENCE = {
    'new_share': '0.3', 'returning_share': '0.7',
    'label': '前王品品牌總經理高端訓的店家經營參考',
    'source': 'https://podcasts.apple.com/tw/podcast/id1543142748?i=1000637364881',
    'published': '2023-12-03',
    'scope': '經營建議；非王品目前實績、廣告帶客比例或預算比例',
}


def fraction(value):
    try:
        n = Decimal(str(value))
        if not n.is_finite() or not 0 <= n <= 1: raise ValueError()
    except Exception:
        raise AppError('新舊客比例須介於 0 與 100%。') from None
    return str(n)


def policy(raw=None):
    if raw is not None and not isinstance(raw, dict):
        raise AppError('新舊客規劃設定格式不正確。')
    raw = raw or {}
    rates = raw.get('new_share_by_stream', {})
    if not isinstance(rates, dict): raise AppError('新舊客校準資料格式不正確。')
    kind = raw.get('calibration_kind', 'unavailable')
    if kind not in ('unavailable', 'assumption', 'measured'):
        raise AppError('新舊客校準來源類型不正確。')
    calibrated = {k: fraction(rates[k]) for k in STREAMS if rates.get(k) is not None}
    asof = raw.get('calibrated_at')
    if asof:
        try: date.fromisoformat(str(asof))
        except ValueError: raise AppError('新舊客校準日期不正確。') from None
    unit = raw.get('unit', 'booking_group')
    if unit not in ('booking_contact','booking_group'): raise AppError('目前新舊客規劃以轉換組數為單位。')
    unit = 'booking_group'  # migrate the earlier contact label without inventing identities
    return {'target_new_share': fraction(raw.get('target_new_share', '0.3')),
            'unit': unit, 'calibration_kind': kind,
            'new_share_by_stream': calibrated,
            'calibration_source': str(raw.get('calibration_source') or '').strip(),
            'calibrated_at': str(asof) if asof else None,
            'reference': dict(REFERENCE)}


def ready(p):
    return (p['calibration_kind'] in ('assumption', 'measured')
            and set(p['new_share_by_stream']) == set(STREAMS)
            and bool(p['calibration_source']) and bool(p['calibrated_at']))


def annotate(point, p):
    if not point: return None
    rates = p['new_share_by_stream']
    new = sum(v['bookings'] * float(rates[k]) for k, v in point['allocations'].items())
    total = point['bookings']
    if total <= 0 or abs(new / total - float(p['target_new_share'])) > 1e-6:
        raise AppError('方案未符合新舊客目標，未顯示為建議。')
    return {**point, 'customer_mix': p, 'new_bookings_estimate': new,
            'returning_bookings_estimate': total - new,
            'new_share_estimate': new / total}


class MixCurve:
    """Minimize cash for a result count with an exact weighted customer mix.

    Outcomes per stream are reduced to one free variable by two linear
    constraints. Bounded grid search plus local refinement finds candidates;
    this is an observational scenario, never proof of a global causal optimum.
    """
    def __init__(self, fits, days, cfg, p, limits=None, supported=False):
        from mori.festival_decision import response, FINANCE_SCOPE
        self.fits, self.days, self.cfg, self.p = fits, days, cfg, p
        self.cache = {}
        self.rates = [float(p['new_share_by_stream'][k]) for k in STREAMS]
        self.target = float(p['target_new_share'])
        self.lo, self.hi = [], []
        self.xlo, self.xhi = [], []
        for k in STREAMS:
            floor = float(fits[k]['ranges']['all'][0]) if supported else 0.
            cap = min(FINANCE_SCOPE / days, (limits or {}).get(k, FINANCE_SCOPE / days))
            if supported: cap = min(cap, float(fits[k]['ranges']['all'][1]))
            self.xlo.append(floor); self.xhi.append(cap)
            self.lo.append(response(fits[k], floor)); self.hi.append(response(fits[k], cap))
        b, c = max(((a, b) for a in range(3) for b in range(a + 1, 3)),
                   key=lambda pair: abs(self.rates[pair[0]] - self.rates[pair[1]]))
        self.b, self.c = b, c
        self.a = next(i for i in range(3) if i not in (b, c))

    def domain(self):
        if any(a > b for a, b in zip(self.xlo, self.xhi)): return None
        coeff = [r - self.target for r in self.rates]
        vertices = []
        for free in range(3):
            others = [i for i in range(3) if i != free]
            for bounds in product((0, 1), repeat=2):
                q = [0., 0., 0.]
                for i, high in zip(others, bounds): q[i] = self.hi[i] if high else self.lo[i]
                if abs(coeff[free]) < 1e-12: continue
                q[free] = -sum(coeff[i] * q[i] for i in others) / coeff[free]
                if all(l - 1e-8 <= v <= h + 1e-8 for l, v, h in zip(self.lo, q, self.hi)):
                    vertices.append(sum(q))
        return (min(vertices), max(vertices)) if vertices else None

    def allocation(self, total):
        from mori.festival_decision import minimize
        if total in self.cache: return self.cache[total]
        a, b, c = self.a, self.b, self.c
        r = self.rates; denom = r[b] - r[c]
        if abs(denom) < 1e-12: return None
        alpha = (self.target - r[c]) * total / denom
        beta = -(r[a] - r[c]) / denom
        left, right = self.lo[a], self.hi[a]
        for offset, slope, low, high in ((alpha, beta, self.lo[b], self.hi[b]),
                                       (total - alpha, -1 - beta, self.lo[c], self.hi[c])):
            if abs(slope) < 1e-12:
                if offset < low - 1e-8 or offset > high + 1e-8: return None
            else:
                x, y = (low - offset) / slope, (high - offset) / slope
                left, right = max(left, min(x, y)), min(right, max(x, y))
        if right < left - 1e-8: return None
        right = max(left, right)
        def evaluate(value):
            q = [0., 0., 0.]; q[a] = value; q[b] = alpha + beta * value; q[c] = total - q[a] - q[b]
            cash = []
            for k, count in zip(STREAMS, q):
                fit = self.fits[k]; amplitude = float(fit['amplitudes']['all'])
                if count < -1e-7 or count >= amplitude: return (float('inf'), (), ())
                cash.append(0. if count <= 0 else float(fit['k']) * (count / (amplitude - count)) ** (1 / float(fit['slope'])))
            return (sum(cash), tuple(cash), tuple(q))
        grid = [left + (right - left) * i / 48 for i in range(49)]
        scored = [evaluate(v) for v in grid]
        candidates = list(scored)
        for i in range(1, len(grid) - 1):
            if scored[i][0] <= scored[i - 1][0] and scored[i][0] <= scored[i + 1][0]:
                x = minimize(lambda v: evaluate(v)[0], grid[i - 1], grid[i + 1])
                candidates.append(evaluate(x))
        best = min(candidates, key=lambda v: v[0])
        self.cache[total] = best if math.isfinite(best[0]) else None
        return self.cache[total]

    def point(self, total, domain):
        from mori.festival_decision import FINANCE_SCOPE
        from mori.investment_model import unit_economics
        result = self.allocation(total)
        if not result or total <= 0: return None
        cash, allocation, quantities = result
        if cash * self.days > FINANCE_SCOPE + 1e-4: return None
        delta = max(total * .0002, 1e-6)
        left, right = max(domain[0], total - delta), min(domain[1], total + delta)
        lo, hi = self.allocation(left), self.allocation(right)
        marginal = (hi[0] - lo[0]) / (right - left) if right > left and lo and hi else None
        bookings = total * self.days
        revenue = bookings * float(unit_economics(self.cfg)['expected_revenue'])
        point = {'budget': cash * self.days, 'bookings': bookings, 'average_cpa': cash / total,
                 'marginal_cpa': marginal, 'revenue': revenue,
                 'profit_estimate': revenue * float(self.cfg['margin']),
                 'extrapolated': any(v < float(self.fits[k]['ranges']['all'][0]) - 1e-7
                                      or v > float(self.fits[k]['ranges']['all'][1]) + 1e-7 for k, v in zip(STREAMS, allocation)),
                 'allocations': {k: {'cash': v * self.days, 'bookings': q * self.days}
                                 for k, v, q in zip(STREAMS, allocation, quantities)}}
        return annotate(point, self.p)


def constrain(answer, fits, days, cfg, limits=None):
    """No unconditioned recommendations when the user requests an outcome mix."""
    from mori.festival_decision import minimize
    p = policy(cfg.get('customer_mix'))
    clear = {**answer, 'customer_mix': p, 'efficiency': None, 'efficiency_reference': None,
             'profit': None, 'ceiling': None, 'curve': [], 'scenarios': [],
             'efficiency_range': None, 'coincident': False,
             'unconstrained_reference': {k: answer.get(k) for k in ('efficiency', 'efficiency_reference', 'ceiling')}}
    share = float(p['target_new_share'])
    reason = f'已設定新客 {share:.0%}／舊客 {1-share:.0%} 的訂位人目標；待補三類投放的新客占比、來源與日期，未把廣告類型當成顧客身分。'
    if not ready(p):
        return {**clear, 'status': 'mix_needs_calibration', 'reason': reason,
                'efficiency_reason': '新舊客成本待校準', 'ceiling_reason': '新舊客成本待校準'}
    rates = [float(p['new_share_by_stream'][k]) for k in STREAMS]
    if max(rates) - min(rates) < 1e-12:
        if abs(rates[0] - float(p['target_new_share'])) > 1e-8:
            return {**clear, 'status': 'mix_infeasible', 'reason': '依目前校準資料，沒有符合新舊客目標的配置。'}
        result = dict(answer)
        for key in ('efficiency', 'efficiency_reference', 'profit', 'ceiling'): result[key] = annotate(answer.get(key), p)
        for key in ('curve', 'scenarios'): result[key] = [annotate(v, p) for v in answer.get(key, [])]
        return {**result, 'customer_mix': p}
    def samples(curve, n=65):
        domain = curve.domain()
        if not domain or domain[1] <= max(domain[0], 1e-8): return None, []
        low = max(domain[0], domain[1] * 1e-6)
        grid = [low + (domain[1] - low) * i / (n - 1) for i in range(n)]
        points = [(q, curve.point(q, domain)) for q in grid]
        return domain, [(q, v) for q, v in points if v]
    supported = MixCurve(fits, days, cfg, p, limits, supported=True)
    support_domain, sp = samples(supported)
    efficiency, reference = None, None
    if sp:
        i = min(range(len(sp)), key=lambda j: sp[j][1]['average_cpa'])
        reference = sp[i][1]
        eps = max(1e-7, reference['average_cpa'] * 1e-5)
        if (0 < i < len(sp) - 1 and reference['average_cpa'] + eps
                < min(sp[0][1]['average_cpa'], sp[-1][1]['average_cpa'])):
            q = minimize(lambda q: supported.point(q, support_domain)['average_cpa'], sp[i-1][0], sp[i+1][0])
            efficiency = supported.point(q, support_domain)
    curve = MixCurve(fits, days, cfg, p, limits)
    domain, points = samples(curve, 97)
    ceiling = None; target = float(cfg['reference_cpa'])
    for (qa, a), (qb, b) in zip(points, points[1:]):
        if a['marginal_cpa'] is None or b['marginal_cpa'] is None: continue
        if a['marginal_cpa'] <= target <= b['marginal_cpa']:
            for _ in range(32):
                mid = (qa + qb) / 2; point = curve.point(mid, domain)
                if point and point['marginal_cpa'] <= target: qa = mid
                else: qb = mid
            point = curve.point((qa + qb) / 2, domain)
            if point and point['average_cpa'] <= target: ceiling = point
    if not points:
        return {**clear, 'status': 'mix_infeasible', 'reason': '依目前校準資料與量體，沒有符合新舊客目標的配置。'}
    selected = [v for _, v in points[::max(1, len(points)//6)]]
    for label, point in (('效率甜蜜點', efficiency), ('歷史範圍效率參考', reference if not efficiency else None), ('建議加碼上限', ceiling)):
        if point: selected.append({**point, 'decision': label})
    scenarios = []; previous = None
    for point in sorted({round(v['budget'], 6): v for v in selected}.values(), key=lambda v: v['budget']):
        scenarios.append({**point, 'additional_cash': point['budget']-previous['budget'] if previous else None,
                          'additional_profit_estimate': point['profit_estimate']-previous['profit_estimate'] if previous else None})
        previous = point
    return {**clear, 'status': 'estimated', 'efficiency': efficiency,
            'efficiency_reference': reference if not efficiency else None, 'ceiling': ceiling, 'profit': ceiling,
            'efficiency_status': 'internal_minimum' if efficiency else 'mix_supported_reference',
            'efficiency_range': [min(v['budget'] for _, v in sp), max(v['budget'] for _, v in sp)] if sp else None,
            'efficiency_reason': '依新舊客校準比例搜尋歷史強度內的平均成本最低點。' if efficiency else '符合新舊客目標的歷史共同範圍尚無唯一最低點。',
            'ceiling_reason': None if ceiling else '符合新舊客目標的範圍內尚未找到邊際 CPA 門檻交點。',
            'curve': [v for _, v in points], 'scenarios': scenarios,
            'basis': '依各投放類別的新客占比校準，約束預估訂位人比例；非預算比例、非去重顧客實績。'}
