"""Auditable festival investment economics and bounded observational scenarios.

Attributed conversions are never presented as unique incremental customers.
The model does not identify causal effects, forecast unobserved spend, or change ads.
"""
import calendar
import hashlib
import json
import math
import statistics
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING

from mori.core import AppError

DEFAULTS = {'ticket':'1250', 'party_size':'3', 'cancel_rate':'0.33', 'margin':'0.08',
            'meta_fee':'0.03', 'google_fee':'0', 'vat':'0.05',
            'margin_basis':'after_ads', 'budget_basis':'cash', 'reference_cpa':'201',
            'incremental_fraction':None, 'dedup_fraction':None,
            'allocation_mode':'historical', 'economic_cost_basis':'cash',
            'assumptions_confirmed':False}
META_MIX = {'曝光':Decimal('.20'),'流量':Decimal('.05'),'互動':Decimal('.05'),
            '轉換／新客':Decimal('.25'),'轉換／再行銷':Decimal('.45')}
SCENARIOS = (200000,400000,800000,160000)


def dec(value):
    try: result=Decimal(str(value))
    except Exception: raise AppError('投資模型參數必須是有效數值。') from None
    if not result.is_finite() or result<0: raise AppError('投資模型參數不可是負數或非有限值。')
    return result


def config(raw=None):
    if raw is not None and not isinstance(raw,dict): raise AppError('投資模型設定必須是物件。')
    result={**DEFAULTS,**(raw or {})}
    for key in ('ticket','party_size','cancel_rate','margin','meta_fee','google_fee','vat','reference_cpa'):
        result[key]=str(dec(result[key]))
    for key in ('cancel_rate','margin','meta_fee','google_fee','vat','incremental_fraction','dedup_fraction'):
        if result.get(key) is not None:
            n=dec(result[key])
            if n>1: raise AppError('比例必須介於 0 與 1。')
            result[key]=str(n)
    if dec(result['ticket'])<=0 or dec(result['party_size'])<=0 or dec(result['reference_cpa'])<=0: raise AppError('客單價、每組人數與管理參考 CPA 必須大於零。')
    if result['margin_basis'] not in ('unconfirmed','before_ads','after_ads'): raise AppError('利潤口徑不正確。')
    if result['budget_basis'] not in ('cash','media'): raise AppError('預算口徑不正確。')
    if result['allocation_mode'] not in ('specified','historical'): raise AppError('配置口徑不正確。')
    if result['economic_cost_basis'] not in ('cash','ex_vat'): raise AppError('成本口徑不正確。')
    if type(result['assumptions_confirmed']) is not bool: raise AppError('假設確認值不正確。')
    return result


def factor(platform,cfg,*,cash=True):
    fee=dec(cfg['meta_fee'] if platform=='meta' else cfg['google_fee'])
    include_tax=cash or cfg['economic_cost_basis']=='cash'
    return (1+fee)*(1+dec(cfg['vat']) if include_tax else 1)


def unit_economics(raw=None):
    cfg=config(raw)
    revenue=dec(cfg['ticket'])*dec(cfg['party_size'])*(1-dec(cfg['cancel_rate']))
    contribution=revenue*dec(cfg['margin'])
    return {'config':cfg,'expected_revenue':revenue,'contribution_per_booking':contribution,
            'cash_factors':{p:factor(p,cfg) for p in ('meta','google')},
            'economic_factors':{p:factor(p,cfg,cash=False) for p in ('meta','google')},
            'backend_break_even':{p:contribution/factor(p,cfg,cash=False) for p in ('meta','google')},
            'valid_for_profit':cfg['margin_basis']=='before_ads' and contribution>0}


def two_month_window(start):
    start=date.fromisoformat(str(start))
    month=start.month-1+2;year=start.year+month//12;month=month%12+1
    end_exclusive=date(year,month,min(start.day,calendar.monthrange(year,month)[1]))
    end=end_exclusive-timedelta(days=1)
    return start,end,(end-start).days+1


def baseline_kind(platform,row):
    """User-defined acquisition buckets; naming is not proof of existing customers."""
    name=str(row.get('campaign_name') or '')
    if platform=='meta':
        conversion=(row.get('campaign_objective') in ('OUTCOME_SALES','CONVERSIONS') or '轉換' in name)
        return 'meta_retention' if '再行銷' in (name+' '+str(row.get('adset_name') or '')) and conversion else None
    if platform=='google' and row.get('channel')=='SEARCH':
        if row.get('brand_verified') is not None:return 'google_brand' if row['brand_verified'] is True else None
        if any(w in name.casefold() for w in ('非品牌','nonbrand','non-brand','non brand')):return None
        return 'google_brand' if any(w in name.casefold() for w in ('品牌','森森','mori')) else None
    return None


def baseline_reference(projects,days,through):
    """Calendar-day historical spending reference, NOT a mandatory/profitable floor."""
    out={};through=str(through)
    for platform,kind in [('meta','meta_retention'),('google','google_brand')]:
        records=[]
        for p in projects:
            comps=[c for c in p.get('baseline_components',[]) if c['kind']==kind]
            if not comps: continue
            win=p.get('platform_windows',{}).get(platform,{})
            first=max(win.get('start',p['ad_start']),p['ad_start'])
            last=min(win.get('end',p['ad_end']),p['read_through'],through)
            if first>last: continue
            count=(date.fromisoformat(last)-date.fromisoformat(first)).days+1
            if count<7: continue
            cost=sum((dec(r['spend']) for c in comps for r in c['rows'] if first<=r['date']<=last),Decimal(0))
            records.append({'id':p['id'],'name':p['name'],'days':count,'spend':str(cost),
                            'daily':str(cost/count),'horizon_media':str(cost/count*days)})
        if records:
            total_days=sum(r['days'] for r in records)
            rate=sum((dec(r['spend']) for r in records),Decimal(0))/total_days
            vals=sorted(dec(r['horizon_media']) for r in records)
            out[platform]={'status':'historical_reference','media':str(rate*days),'min':str(vals[0]),
                           'max':str(vals[-1]),'records':records,'days':days,
                           'basis':'實際具名來源花費 ÷ 已成熟曆日 × 推估天數；不是必投下限、量體上限或新增效益。'}
        else: out[platform]={'status':'missing','reason':'尚無完整七日的具名承接來源；缺資料不當成零。'}
    return out


def learned_mix(projects,through=None):
    totals={'meta':Decimal(0),'google':Decimal(0)};meta={};google={}
    for p in projects:
        if p.get('currency')!='TWD': continue
        for c in p.get('components',[]):
            platform=c['platform'];cost=dec(c['spend'])
            if through is not None and (p.get('ad_end','9999')>str(through) or p.get('read_through','')<p.get('ad_end','9999')):
                cost=sum((dec(r['spend']) for r in c.get('rows',[]) if r['date']<=str(through)),Decimal(0))
            if platform not in totals: continue
            totals[platform]+=cost
            target=meta if platform=='meta' else google
            target[c['kind']]=target.get(c['kind'],Decimal(0))+cost
    total=sum(totals.values())
    return {'meta_share':totals['meta']/total if total else None,'spend':totals,
            'meta':{k:v/totals['meta'] for k,v in meta.items()} if totals['meta'] else {},
            'google':{k:v/totals['google'] for k,v in google.items()} if totals['google'] else {},
            'basis':'合計歷史實際花費後計算比例；不是各檔占比的簡單平均，也不是最佳配置的證明。'}


def portfolio_projects(projects,platform):
    output=[]
    for p in projects:
        comps=[c for c in p.get('components',[]) if c['platform']==platform]
        if not comps: continue
        win=p.get('platform_windows',{}).get(platform,{})
        first=win.get('start',p['ad_start']);last=min(win.get('end',p['ad_end']),p['read_through'])
        bydate={}
        for c in comps:
            for r in c['rows']:
                values=bydate.setdefault(r['date'],[Decimal(0),Decimal(0)])
                values[0]+=dec(r['spend']);values[1]+=dec(r['bookings'])
        current=date.fromisoformat(first);end=date.fromisoformat(last);rows=[]
        while current<=end:
            values=bydate.get(str(current),[Decimal(0),Decimal(0)])
            rows.append({'date':str(current),'spend':str(values[0]),'bookings':str(values[1])});current+=timedelta(days=1)
        output.append({**p,'rows':rows,'components':comps,'ad_start':first,'read_through':last,
                       'spend':str(sum((dec(c['spend']) for c in comps),Decimal(0))),
                       'bookings':str(sum((dec(c['bookings']) for c in comps),Decimal(0))),
                       'bookings_valid':all(c.get('bookings_valid',p.get('bookings_valid',False)) for c in comps)})
    return output


def fit_portfolios(projects,through,cfg=None):
    """Fit entire platform portfolios, avoiding zero-booking upper-funnel deadlock."""
    from mori.festival_model import build_models
    cfg=config(cfg);mix=learned_mix(projects,through);models={}
    for platform in ('meta','google'):
        parts=portfolio_projects(projects,platform)
        if not parts:
            models[platform]={'status':'missing','reason':'尚無此平台的檔期明細。'};continue
        if any(p.get('currency')!='TWD' for p in parts):
            models[platform]={'status':'needs_review','reason':'模型只合併台幣檔期。'};continue
        if cfg['allocation_mode']=='specified' and any(c['kind']=='其他／待分類' and dec(c['spend'])>0 for p in parts for c in p['components']):
            models[platform]={'status':'needs_review','reason':'仍有未分類花費，不能當作指定配置。'};continue
        if platform=='meta' and cfg['allocation_mode']=='specified':
            actual=mix['meta'];deviations={k:abs(actual.get(k,Decimal(0))-v) for k,v in META_MIX.items()}
            if not actual or max(deviations.values())>Decimal('.10') or any(k not in META_MIX and v>0 for k,v in actual.items()):
                models[platform]={'status':'mix_mismatch','reason':'指定 Meta 配置與歷史組合差異超過任一類型 10 個百分點；此為操作護欄，非統計證明。可切換歷史配置情境或累積新配置樣本。'};continue
        result=build_models(parts,through)
        fit=result['aggregate']['fit']
        # Strict future support: use intersection of mature daily ranges from eligible flights.
        # An equal-flight median range can include a daily dose unsupported in one flight.
        if fit.get('status')=='estimated':
            eligible=set(result['aggregate']['included_ids']);ranges=[]
            for p in parts:
                xs=[float(dec(r['spend'])) for r in p['rows'] if r['date']<=str(through) and dec(r['spend'])>0]
                if p['id'] in eligible and xs: ranges.append((min(xs),max(xs)))
            if not ranges or max(a for a,b in ranges)>=min(b for a,b in ranges):
                fit={'status':'unsupported','reason':'各檔成熟日花費沒有共同觀察範圍，暫不外推。'}
            else:
                fit={**fit,'ranges':{'all':[max(a for a,b in ranges),min(b for a,b in ranges)]}}
        models[platform]=fit
    return {'models':models,'mix':mix}


def predict(cash_budget,days,meta_share,fitted,cfg=None):
    cfg=config(cfg);econ=unit_economics(cfg);cash_budget=dec(cash_budget)
    if days<1: return {'status':'closed','reason':'沒有剩餘投放日。'}
    if meta_share is None: return {'status':'missing','reason':'尚無可核對的雙平台配置。'}
    share=dec(meta_share)
    if share>1: raise AppError('Meta 占比不正確。')
    weights={'meta':share,'google':1-share}
    cash_factor=sum((w*econ['cash_factors'][p] for p,w in weights.items()),Decimal(0))
    media=cash_budget/cash_factor;out={};derivative=0.;raw_total=0.
    for platform,weight in weights.items():
        if not weight: continue
        fit=fitted.get(platform,{})
        if fit.get('status')!='estimated': return {'status':'unsupported','reason':platform+'：'+fit.get('reason','模型尚未通過驗證。')}
        x=float(media*weight/days);low,high=fit['ranges']['all']
        if x<low-1e-8 or x>high+1e-8: return {'status':'outside_support','reason':platform+'：超出成熟歷史日花費的共同範圍；不外推。'}
        k,s,a=fit['k'],fit['slope'],fit['amplitudes']['all'];h=1/(1+(k/x)**s)
        y=a*h;count=y*days
        out[platform]={'media':float(media*weight),'cash':float(media*weight*econ['cash_factors'][platform]),'bookings':count}
        raw_total+=count
        derivative+=a*s*h*(1-h)/x*float(weight/cash_factor)
    economic_cost=media*sum((w*econ['economic_factors'][p] for p,w in weights.items()),Decimal(0))
    result={'status':'estimated','cash':float(cash_budget),'media':float(media),'economic_cost':float(economic_cost),
            'platforms':out,'attributed_sum':raw_total,'scenario_incremental_bookings':None,
            'scenario_profit':None,'marginal_cpa':None,'stress_profit':None}
    q=cfg.get('incremental_fraction');d=cfg.get('dedup_fraction')
    if q is not None and d is not None and econ['valid_for_profit']:
        coefficient=float(dec(q)*dec(d));incremental=raw_total*coefficient
        contribution=float(econ['contribution_per_booking'])
        costslope=float(economic_cost/cash_budget) if cash_budget else 1.
        result.update(scenario_incremental_bookings=incremental,scenario_profit=incremental*contribution-float(economic_cost),
                      marginal_cpa=costslope/(derivative*coefficient) if derivative*coefficient>0 else None)
        # Empirical normalized holdout error is a stress factor, not a confidence interval.
        error=max((c.get('normalized_rmse',0) for f in fitted.values() for c in f.get('checks',[])),default=0.)
        result['stress_profit']=incremental*max(0,1-error)*contribution-float(economic_cost)
        result['stress_error']=error
    return result


def observed_support(days,meta_share,fitted,cfg=None):
    if meta_share is None or days<1: return None
    cfg=config(cfg);share=dec(meta_share);weights={'meta':share,'google':1-share}
    if share>1: raise AppError('Meta 占比不正確。')
    low=Decimal(0);high=None
    for p,w in weights.items():
        if not w: continue
        f=fitted.get(p,{})
        if f.get('status')!='estimated': return None
        a,b=map(lambda x:Decimal(str(x)),f['ranges']['all'])
        low=max(low,a/w);high=min(high,b/w) if high is not None else b/w
    if high is None or low>=high: return None
    charge=sum((w*factor(p,cfg) for p,w in weights.items()),Decimal(0))
    return {'cash_lower':float(low*days*charge),'cash_upper':float(high*days*charge),
            'media_lower':float(low*days),'media_upper':float(high*days)}


def decision_curve(days,meta_share,fitted,cfg=None):
    cfg=config(cfg);support=observed_support(days,meta_share,fitted,cfg)
    if not support: return {'support':None,'points':[],'conditional_optimum':None,'profit_ceiling':None,'ceiling_status':'unidentified'}
    lo,hi=support['cash_lower'],support['cash_upper']
    points=[predict(lo+(hi-lo)*i/100,days,meta_share,fitted,cfg) for i in range(101)]
    points=[p for p in points if p['status']=='estimated']
    eligible=[p for p in points if p.get('scenario_profit') is not None]
    best=max(eligible,key=lambda p:p['scenario_profit'],default=None)
    if best and best['scenario_profit']<=0: best=None
    profitable=[p for p in eligible if p.get('marginal_cpa') is not None and p['marginal_cpa']<=float(unit_economics(cfg)['contribution_per_booking']) and p['scenario_profit']>0]
    upper=max(profitable,key=lambda p:p['cash'],default=None)
    boundary=bool(upper and upper==points[-1])
    return {'support':support,'points':points,'conditional_optimum':best,
            'optimum_at_boundary':bool(best and (best==points[0] or best==points[-1])),
            'profit_ceiling':None if boundary else upper,
            'ceiling_status':'beyond_observed_range' if boundary else 'scenario_crossing' if upper else 'unidentified',
            'decision_basis':'觀察模型與自訂新增／去重比例情境；不是因果證明或獲利保證。'}


def scenario_table(days,meta_share,fitted,cfg=None,budgets=SCENARIOS):
    cfg=config(cfg);econ=unit_economics(cfg);result=[];previous=None
    for amount in budgets:
        budget=dec(amount);media=None;cash=None
        if cfg['budget_basis']=='cash': cash=budget
        elif meta_share is not None:
            w=dec(meta_share);media=budget;cash=budget*(w*factor('meta',cfg)+(1-w)*factor('google',cfg))
        item={'budget':str(budget),'budget_basis':cfg['budget_basis'],'cash':str(cash) if cash is not None else None,
              'scenario_profit':None,'scenario_incremental_bookings':None}
        if cash is None:
            item.update(status='missing_mix',reason='後台花費需先確認平台占比，才能換算總支出。');result.append(item);continue
        p=predict(cash,days,meta_share,fitted,cfg)
        if meta_share is not None:
            w=dec(meta_share);media=cash/(w*factor('meta',cfg)+(1-w)*factor('google',cfg))
            cost=media*(w*factor('meta',cfg,cash=False)+(1-w)*factor('google',cfg,cash=False))
        else: cost=cash if cfg['economic_cost_basis']=='cash' else None
        required=(cost/econ['contribution_per_booking']).to_integral_value(rounding=ROUND_CEILING) if cost is not None and econ['valid_for_profit'] else None
        item.update(p);item.update(budget=str(budget),cash=str(cash),required_incremental_bookings=str(required) if required is not None else None,
                                  management_required_bookings=str((cash/dec(cfg['reference_cpa'])).to_integral_value(rounding=ROUND_CEILING)),
                                  minimum_fraction=None,additional_cash=None,additional_bookings=None,additional_profit=None,block_cpa=None)
        # Keep valid platform forecasts visible when the other platform needs event review.
        # Partial results are never summed into a joint profit or marginal-CPA claim.
        if p['status']!='estimated' and meta_share is not None:
            w=dec(meta_share);charge=w*factor('meta',cfg)+(1-w)*factor('google',cfg)
            partial={}
            for plat,weight in [('meta',w),('google',1-w)]:
                if not weight: continue
                own_cash=cash/charge*weight*factor(plat,cfg)
                own=predict(own_cash,days,Decimal(1) if plat=='meta' else Decimal(0),fitted,cfg)
                if own['status']=='estimated': partial[plat]=own['platforms'][plat]
            if partial: item['platforms']=partial
        if previous:
            extra_cash=cash-dec(previous['cash']);item['additional_cash']=float(extra_cash)
            item['management_required_extra']=str((extra_cash/dec(cfg['reference_cpa'])).to_integral_value(rounding=ROUND_CEILING))
        if p.get('attributed_sum') and required is not None: item['minimum_fraction']=float(cost)/(p['attributed_sum']*float(econ['contribution_per_booking']))
        if previous and p['status']=='estimated' and previous.get('status')=='estimated':
            extra=float(cash)-float(previous['cash'])
            new=p.get('scenario_incremental_bookings');old=previous.get('scenario_incremental_bookings')
            item['additional_cash']=extra
            if new is not None and old is not None:
                delta=new-old;item['additional_bookings']=delta
                item['additional_profit']=p['scenario_profit']-previous['scenario_profit']
                dc=p['economic_cost']-previous['economic_cost']
                item['block_cpa']=dc/delta if delta>0 else None
        result.append(item);previous=item
    return result


def active_pace(projects,as_of,meta_share,fitted,cfg=None):
    as_of=date.fromisoformat(str(as_of));cfg=config(cfg);rows=[]
    for p in projects:
        start=date.fromisoformat(p['ad_start']);end=date.fromisoformat(p['ad_end'])
        if end<as_of:
            rows.append({'id':p['id'],'status':'closed','remaining_days':0,'remaining_cash':0,'daily_cash':0});continue
        days=(end-max(start,as_of)).days+1
        result=decision_curve(days,meta_share,fitted,cfg);best=result['conditional_optimum']
        rows.append({'id':p['id'],'name':p['name'],'status':'conditional' if best else 'needs_evidence',
                     'remaining_days':days,'remaining_cash':best['cash'] if best else None,
                     'daily_cash':best['cash']/days if best else None,
                     'basis':'只優化剩餘投放；已花費為沉沒成本，不從全檔最適額度直接相減。'})
    return rows


def planning_budgets(projects,through,cfg=None):
    """No arbitrary maximum: observed equal-intensity anchor and test doses.

    These amounts are trial scenarios, not a claim that 10% or 25% is safe.
    Projection still refuses any point beyond actual dose support.
    """
    cfg=config(cfg);cost=Decimal(0);count=0
    for p in projects:
        if p.get('currency')!='TWD': continue
        last=min(p['read_through'],str(through));first=p['ad_start']
        if first>last: continue
        n=(date.fromisoformat(last)-date.fromisoformat(first)).days+1
        if n<7: continue
        flight_cost=Decimal(0)
        for c in p.get('components',[]):
            flight_cost+=sum((dec(r['spend']) for r in c['rows'] if first<=r['date']<=last),Decimal(0))*factor(c['platform'],cfg)
        if flight_cost>0: cost+=flight_cost;count+=n
    return cost/count if count else None


def policy_frontiers(days,fitted,cfg=None):
    """Per-platform decisions against the user's CPA policy, not company profit.

    This objective is a CPA safety score. It must never be called actual profit,
    and cross-platform attributed counts/scores are intentionally not summed.
    """
    cfg=config(cfg);target=float(dec(cfg['reference_cpa']));out={}
    for platform in ('meta','google'):
        fit=fitted.get(platform,{})
        if days<1:
            out[platform]={'status':'closed','candidate':None};continue
        if fit.get('status')!='estimated':
            out[platform]={'status':fit.get('status','missing'),'reason':fit.get('reason','尚無模型。'),'candidate':None};continue
        low,high=fit['ranges']['all'];charge=float(factor(platform,cfg));economic=float(factor(platform,cfg,cash=False));points=[]
        for i in range(201):
            x=low+(high-low)*i/200;k,s,a=fit['k'],fit['slope'],fit['amplitudes']['all']
            h=1/(1+(k/x)**s);y=a*h;dy=a*s*h*(1-h)/x
            if y<=0: continue
            points.append({'media':x*days,'cash':x*days*charge,'daily_cash':x*charge,'bookings':y*days,
                           'average_cpa':x*economic/y,'marginal_cpa':economic/dy if dy>0 else None,
                           'policy_surplus':(y*target-x*economic)*days})
        admissible=[p for p in points if p['average_cpa']<=target and p['marginal_cpa'] is not None and p['marginal_cpa']<=target]
        best=max(admissible,key=lambda p:p['policy_surplus'],default=None)
        at_boundary=bool(best and (best==points[0] or best==points[-1]))
        out[platform]={'status':'observational_candidate' if best else 'above_policy','candidate':best,
                       'points':points,'at_boundary':at_boundary,'ceiling_identified':bool(best and best!=points[-1]),
                       'media_upper':high*days,'cash_upper':high*days*charge,'target_cpa':target,
                       'basis':'以平台回報訂位及 CPA 管理門檻計算；安全餘額不是公司實際淨利，不保證因果增量。'}
    return out


def investment_snapshot(projects,through,days=60,cfg=None,as_of=None):
    cfg=config(cfg);portfolio=fit_portfolios(projects,through,cfg);mix=portfolio['mix'];fitted=portfolio['models']
    curve=decision_curve(days,mix['meta_share'],fitted,cfg)
    anchor_daily=planning_budgets(projects,through,cfg)
    cash_levels=[anchor_daily*days*r for r in map(Decimal,('0.75','1','1.1','1.25','1.5','2'))] if anchor_daily else list(SCENARIOS)
    if cfg['budget_basis']=='media' and mix['meta_share'] is not None:
        w=mix['meta_share'];charge=w*factor('meta',cfg)+(1-w)*factor('google',cfg)
        levels=[c/charge for c in cash_levels]
    else: levels=cash_levels
    return {'schema':1,'config':cfg,'days':days,'through':str(through),'mix':mix,
            'models':fitted,'baseline':baseline_reference(projects,days,through),
            'scenario_rows':scenario_table(days,mix['meta_share'],fitted,cfg,budgets=levels),'curve':curve,
            'anchor_cash':str(anchor_daily*days) if anchor_daily else None,
            'policy_frontiers':policy_frontiers(days,fitted,cfg),
            'daily':active_pace(projects,as_of or date.today(),mix['meta_share'],fitted,cfg),
            'profit_status':'conditional_scenario' if unit_economics(cfg)['valid_for_profit'] and cfg['incremental_fraction'] is not None and cfg['dedup_fraction'] is not None else 'not_identified',
            'assumptions_confirmed':cfg['assumptions_confirmed']}


def json_safe(value):
    if isinstance(value,Decimal): return str(value)
    if isinstance(value,dict): return {k:json_safe(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [json_safe(v) for v in value]
    return value


def history_record(result,updated_at):
    best=result['curve'].get('conditional_optimum')
    digest=hashlib.sha256(json.dumps(result['config'],sort_keys=True).encode()).hexdigest()[:12]
    return {'at':updated_at,'through':result['through'],'config_hash':digest,
            'profit_status':result['profit_status'],'support':result['curve'].get('support'),
            'conditional_budget':best['cash'] if best else None,
            'policy_candidates':{p:f['candidate']['cash'] if f.get('candidate') else None for p,f in result.get('policy_frontiers',{}).items()},
            'model_status':{p:f.get('status') for p,f in result['models'].items()}}
