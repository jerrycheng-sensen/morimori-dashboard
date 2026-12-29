"""An explicit management policy over observed flights and a validated response.

The historical cash-rate anchor uses all comparable completed flights, including
flights that failed the nonlinear-response holdout. That does not make their
response curves reliable. No customer identity or statistical optimum is inferred.
"""
from datetime import date
from decimal import Decimal
from mori.investment_model import dec,factor
from mori.owner_decision import metrics


def brief(answer, projects, through, days, cfg):
    rows=[]
    diagnostics={d['id']:d for d in answer.get('diagnostics',[])}
    for p in projects:
        since,until=p['ad_start'],p['ad_end']
        span=(date.fromisoformat(until)-date.fromisoformat(since)).days+1
        comps=p.get('components',[])
        reason=None
        if p.get('currency')!='TWD' or p.get('bookings_valid') is False or not comps:
            reason='幣別、事件或平台來源尚未核對。'
        elif str(through)<until or p.get('read_through','')<until:
            reason='尚未完成整檔成熟觀察，不混入完整走期基準。'
        elif any(c.get('bookings_valid') is False for c in comps):
            reason='部分平台訂位事件尚未核對。'
        elif any(dec(r['spend'])>0 for c in comps for r in c['rows'] if r['date']>until):
            reason='整段成本包含走期後投放，未挪為正式走期支出。'
        valid=reason is None
        # Existing authoritative component totals retain whole-period precision.
        # Older imports without totals use explicitly labelled daily observations.
        cash=sum((dec(c['spend'])*factor(c['platform'],cfg) if c.get('spend') is not None else
            sum((dec(r['spend']) for r in c['rows'] if since<=r['date']<=until),Decimal(0))*factor(c['platform'],cfg)
            for c in comps),Decimal(0)) if valid else None
        bookings=sum((dec(r['bookings']) for c in comps for r in c['rows'] if since<=r['date']<=until),Decimal(0)) if valid else None
        valid=valid and cash is not None and cash>0 and bookings is not None and bookings>0
        if not valid and reason is None:reason='本檔尚無可比較的正投入與訂位，不以零替代。'
        rows.append({'id':p['id'],'name':p['name'],'since':since,'until':until,'calendar_days':span,
            'observed_through':p.get('observed_through',p.get('read_through')),
            'cash':str(cash) if cash is not None else None,'bookings':str(bookings) if bookings is not None else None,
            'average_cpa':str(cash/bookings) if valid else None,
            'equivalent_budget':str(cash/span*days) if valid else None,
            'eligible_for_anchor':valid,'reason':reason,
            'cost_basis':'whole_period_api' if all(c.get('spend') is not None for c in comps) else 'daily_reference',
            'curve_status':diagnostics.get(p['id'],{}).get('status','unknown'),
            'curve_included':p['id'] in answer.get('training_ids',[])})
    used=[r for r in rows if r['eligible_for_anchor']]
    # Ratio of summed cash/days, not an average of per-flight CPAs.
    anchor=float(sum((dec(r['cash']) for r in used),Decimal(0))/sum(r['calendar_days'] for r in used)*days) if used else None
    initial=answer.get('validation_start')
    band=[anchor,initial['budget']] if anchor and initial and anchor<=initial['budget'] else None
    supported=None
    fit=answer.get('fit',{})
    if fit.get('status')=='estimated' and initial:
        high=fit['ranges']['all'][1]*days
        ceiling=answer.get('ceiling')
        high=min(high,float(ceiling['budget'])) if ceiling else high
        if initial['budget']<=high<=2_000_000:
            supported=metrics(fit,high/days,days)
    return {'status':'provisional_policy' if band else 'no_supported_band',
        'kind':'historical_anchor_and_marginal_guardrail_not_statistical_optimum',
        'historical_rows':rows,'anchor_project_ids':[r['id'] for r in used],
        'historical_anchor':anchor,'priority_budget_band':band,
        'initial_budget':initial['budget'] if initial else None,
        'historical_intensity_limit':supported,
        'mix_validated':False,'days':days,
        'basis':'合併兩檔已完成實績的公司支出÷日曆天數×規劃天數，作投入基準；至最低邊際CPA管理檔位交點為優先規劃帶。這是管理建議，非已辨識的數學最佳區間。',
        'scope_note':'沿用歷史混投結構、同需求與競價強度的條件情境；3:7是下一檔組數目標，尚未以新舊客成本約束重估。',
        'release_rule':'依成熟的同口徑新增訂位與追加成本逐段檢視；訂位未增加或追加成本超過所選門檻時停止升級。前後差異是管理觀察，不是因果增量證明。'}
