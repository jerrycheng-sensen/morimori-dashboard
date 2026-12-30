"""Cost sensitivity, separate from identified identities and marginal response fits.

Audience segments classify attributed conversions inside mixed adsets. They do
not prove first-ever dining, full-funnel acquisition costs, or Google identity.
"""
import csv
import hashlib
import io
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from mori.core import AppError
from mori.investment_model import dec, factor, unit_economics

VERSION = 1
PRESETS = ('0.3', '0.4', '0.5')
EVIDENCE_PATH = 'model-evidence/meta-customer-segments-2026-11-01-2026-12-29.json'
LIMITATION = '固定代理CPA的成本敏感度；未辨識邊際遞減、飽和量體或最佳預算，不替代歷史加碼曲線。'


def display_totals(row):
    def whole(value):
        return int(Decimal(str(value)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    total, new = whole(row['bookings']), whole(row['new_bookings'])
    cash, new_cash = whole(row['budget']), whole(row['new_cash'])
    return {'bookings':total, 'new_bookings':new, 'returning_bookings':total-new,
            'budget':cash, 'new_cash':new_cash, 'returning_cash':cash-new_cash}


def parse_export(text, mapping, source_id, imported_at):
    """Exact catalog-name mapping supplied by the importer, never guess by name.

    Preserve missing purchases, exclude unrelated adsets, reject duplicate cells.
    Read purchases rather than goal-dependent Results. No customer records saved.
    """
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    required = {'分析報告開始', '分析報告結束', '廣告組合名稱', '受眾族群', '購買次數', '花費金額 (TWD)'}
    if not required <= set(reader.fieldnames or []):
        raise AppError('分群匯出缺少期間、購買次數或花費欄位。')
    rows, seen, periods, excluded = [], set(), set(), 0
    for raw in reader:
        name = raw['廣告組合名稱']
        if name not in mapping:
            excluded += 1
            continue
        meta = mapping[name]
        segment = raw['受眾族群'].strip()
        if segment not in ('existing', 'prospecting', 'unknown'):
            raise AppError('分群分類未核對，不推定為新客或舊客。')
        since, until = raw['分析報告開始'], raw['分析報告結束']
        try:
            if date.fromisoformat(since) > date.fromisoformat(until): raise ValueError()
        except ValueError:
            raise AppError('分群來源期間不正確。') from None
        key = (name, segment)
        if key in seen: raise AppError('分群來源有重複廣告組合與分類，不重複加總。')
        seen.add(key); periods.add((since, until))
        count = raw['購買次數'].strip()
        rows.append({**{k:meta[k] for k in ('cohort', 'region', 'adset_id')},
                     'segment':segment, 'media':str(dec(raw['花費金額 (TWD)'])),
                     'purchases':str(dec(count)) if count else None})
    if not rows or len(periods) != 1:
        raise AppError('分群來源須有同期間、已對應的廣告組合。')
    since, until = next(iter(periods))
    return {'version':VERSION, 'platform':'meta', 'currency':'TWD', 'since':since, 'until':until,
            'source_library_id':source_id, 'sha256':hashlib.sha256(text.encode()).hexdigest(),
            'imported_at':imported_at, 'mapping_basis':'unique_catalog_name_match',
            'returning_definition':'使用者確認：近兩年實際用餐名單，含會員及非會員；名單版本與生效日未由匯出檔獨立驗證。',
            'new_definition':'prospecting為非既有顧客分群代理，未證實首次到店；unknown另列。',
            'scope':'所選再行銷組合的分群，非完整檔期或完整新客漏斗。',
            'excluded_rows':excluded, 'rows':rows}


def summarize(evidence, cfg):
    if not evidence or evidence.get('platform') != 'meta' or evidence.get('currency') != 'TWD':
        return []
    grouped = {}
    for row in evidence.get('rows', []):
        key = (row['cohort'], row['segment'])
        group = grouped.setdefault(key, {'cohort':key[0], 'segment':key[1],
            'media':Decimal(0), 'known_purchases':Decimal(0), 'missing_purchase_rows':0, 'row_count':0})
        group['media'] += dec(row['media']); group['row_count'] += 1
        if row.get('purchases') is None: group['missing_purchase_rows'] += 1
        else: group['known_purchases'] += dec(row['purchases'])
    result = []
    for value in grouped.values():
        cash = value['media'] * factor('meta', cfg)
        q = value['known_purchases']
        result.append({**value, 'cash':cash,
            'cash_cpa':cash/q if q > 0 and not value['missing_purchase_rows'] else None})
    return result


def cost_cases(evidence, inputs, cfg):
    """Different scenarios, not statistical confidence bounds or measured CAC."""
    summary = summarize(evidence, cfg)
    groups = {(x['cohort'], x['segment']):x for x in summary}
    old = groups.get(('thanksgiving', 'existing'), {})
    new = groups.get(('thanksgiving', 'prospecting'), {})
    cases = []
    if old.get('cash_cpa') is not None and new.get('cash_cpa') is not None:
        cases.append({'id':'segmented_proxy', 'label':'再行銷分群成本代理（不含完整新客漏斗）',
            'new_cpa':str(new['cash_cpa']), 'returning_cpa':str(old['cash_cpa']),
            'source_since':evidence['since'], 'source_until':evidence['until'],
            'new_sample_bookings':str(new['known_purchases']), 'returning_sample_bookings':str(old['known_purchases']),
            'basis':'感謝祭所選五區再行銷組合；prospecting代理新客、existing依使用者定義認列舊客。非完整感謝祭走期。',
            'scope':'meta_proxy', 'measured_new_cac':False, 'google_calibrated':False})
    growth = inputs.get('growth', {})
    if old.get('cash_cpa') is not None and growth.get('status') == 'observed':
        stages = ('awareness', 'traffic', 'engagement', 'direct_conversion')
        rows = [r for r in growth.get('rows', []) if r.get('stage') in stages]
        direct = [r for r in rows if r.get('stage') == 'direct_conversion']
        complete = ({'awareness','traffic','direct_conversion'} <= {r.get('stage') for r in rows}
            and all(r.get('spend') is not None for r in rows)
            and all(r.get('purchases') is not None for r in direct)
            and not any(r.get('stage') == 'unclassified' and dec(r.get('spend',0)) > 0 for r in growth.get('rows',[])))
        if complete:
            spend = sum((dec(r['spend']) for r in rows), Decimal(0))
            q = sum((dec(r['purchases']) for r in direct), Decimal(0))
            if q > 0 and spend > 0:
                cases.append({'id':'funnel_burden', 'label':'完整漏斗費用負擔情境（跨案代理）',
                    'new_cpa':str(spend*factor('meta',cfg)/q), 'returning_cpa':str(old['cash_cpa']),
                    'source_since':growth.get('since'), 'source_until':growth.get('until'),
                    'new_sample_bookings':str(q), 'returning_sample_bookings':str(old['known_purchases']),
                    'basis':'桃竹曝光＋流量＋互動＋直接轉換全部費用÷直接轉換購買；舊客採感謝祭分群。跨地區、跨期間；新客分母未核實身分，非實測新客CPA。',
                    'returning_since':evidence['since'], 'returning_until':evidence['until'],
                    'scope':'meta_proxy', 'measured_new_cac':False, 'google_calibrated':False,
                    'retained':growth.get('retained',False), 'observed_at':growth.get('observed_at') or inputs.get('updated_at')})
    return cases


def compare(case, mode, amount, cfg, selected_share='0.3'):
    """Same cash or same outcome goal; exact cost-weighted budget allocations."""
    if mode not in ('budget', 'bookings'): raise AppError('新舊客比較方式不正確。')
    amount = dec(amount)
    if amount <= 0: raise AppError('預算或目標組數須大於零。')
    new_cpa, old_cpa = dec(case['new_cpa']), dec(case['returning_cpa'])
    if min(new_cpa, old_cpa) <= 0: raise AppError('新舊客CPA假設須大於零。')
    share = dec(selected_share)
    if share > 1: raise AppError('新客目標不可超過100%。')
    shares = sorted({*map(Decimal, PRESETS), share})
    economics = unit_economics(cfg)
    from mori.festival_decision import FINANCE_SCOPE
    result = []
    for r in shares:
        unit = r*new_cpa+(1-r)*old_cpa
        q = amount/unit if mode == 'budget' else amount
        nq, oq = q*r, q*(1-r)
        nc, oc = nq*new_cpa, oq*old_cpa
        result.append({'target_new_share':str(r), 'selected':r == share,
            'bookings':str(q), 'new_bookings':str(nq), 'returning_bookings':str(oq),
            'budget':str(nc+oc), 'new_cash':str(nc), 'returning_cash':str(oc),
            'new_budget_share':str(nc/(nc+oc)), 'average_cpa':str(unit),
            'profit_estimate':str(q*economics['contribution_per_booking']) if nc+oc <= Decimal(str(FINANCE_SCOPE)) else None,
            'finance_in_scope':nc+oc <= Decimal(str(FINANCE_SCOPE)),
            'new_scale_vs_sample':str(nq/dec(case['new_sample_bookings'])) if case.get('new_sample_bookings') and dec(case['new_sample_bookings']) > 0 else None,
            'returning_scale_vs_sample':str(oq/dec(case['returning_sample_bookings'])) if case.get('returning_sample_bookings') and dec(case['returning_sample_bookings']) > 0 else None,
            'cost_case':case['id'], 'mix_validated':False, 'marginal_cpa':None,
            'basis':'fixed_cost_sensitivity', 'scope':case['scope'], 'limitation':LIMITATION})
    return {'version':VERSION, 'mode':mode, 'amount':str(amount), 'selected_share':str(share),
            'cost_case':dict(case), 'rows':result, 'mix_validated':False, 'limitation':LIMITATION}
