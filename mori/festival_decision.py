"""Data-derived, two-block festival planning; no preset investment tiers.

Fits three observational responses and searches their allocation frontier.
8% estimates are allocation valuations, not causal incremental financial profit.
"""
import math
from datetime import date, timedelta
from decimal import Decimal
from mori.core import AppError
from mori.investment_model import config, factor, unit_economics
from mori.owner_decision import joint_projects

VERSION = 8
FINANCE_SCOPE = 2_000_000.
STREAMS = ('meta_retention','google_brand','growth')
LABELS = {'meta_retention':'Meta 再行銷','google_brand':'Google 品牌搜尋','growth':'新客開發投放'}


def planning_config(raw=None):
    # Fixed after-ad margin convention, never deduct advertising for a second time.
    return config({**(raw or {}),'margin_basis':'after_ads','budget_basis':'cash','allocation_mode':'historical'})


def settings_config(settings):
    model=settings.get('festival_model',{})
    raw=model.get('planning_economics')
    if raw is None:
        old=model.get('economics',{})
        raw={k:old.get(k,default) for k,default in [('meta_fee','0.03'),('google_fee','0'),('vat','0.05')]}
    from mori.customer_mix import policy
    return planning_config({**raw, 'customer_mix': policy(model.get('customer_mix'))})


def split_projects(projects, through, cfg=None, expected=None):
    """Conserve all daily cash and outcomes; baseline and growth never overlap."""
    cfg=planning_config(cfg)
    projects=[p for p in projects if p.get('category','檔期')=='檔期']
    _,error=joint_projects(projects,cfg,expected)
    if error:raise AppError(error)
    output={key:[] for key in STREAMS}
    for p in projects:
        if 'baseline_components' not in p:
            raise AppError('保存資料尚未包含需求承接拆分，請按「更新模型」重新讀取檔期。')
        totals={};baseline={};seen=set()
        for c in p['components']:
            for r in c['rows']:
                if not p['ad_start']<=r['date']<=p['read_through']:continue
                day=str(r['date']);key=(c['platform'],day)
                spend,bookings=Decimal(str(r['spend'])),Decimal(str(r['bookings']))
                a,b=totals.get(key,(Decimal(0),Decimal(0)))
                totals[key]=(a+spend,b+bookings)
        for c in p['baseline_components']:
            if (c['platform'],c['kind']) not in {('meta','meta_retention'),('google','google_brand')}:
                raise AppError('需求承接分類與平台不一致，暫停推估。')
            for r in c['rows']:
                if not p['ad_start']<=r['date']<=p['read_through']:continue
                key=(c['platform'],str(r['date']))
                identity=(c['platform'],c['kind'],str(r['date']))
                if identity in seen:raise AppError('需求承接每日資料重複，暫停推估。')
                seen.add(identity)
                baseline[key]=(Decimal(str(r['spend'])),Decimal(str(r['bookings'])))
        if set(baseline)-set(totals):raise AppError('需求承接資料未包含在完整平台資料中。')
        days={key:{} for key in STREAMS}
        for (platform,day),(spend,bookings) in totals.items():
            bc,bq=baseline.get((platform,day),(Decimal(0),Decimal(0)))
            if bc>spend or bq>bookings:raise AppError('需求承接超過平台總量，不能以負數補齊成長投放。')
            key='meta_retention' if platform=='meta' else 'google_brand'
            days[key][day]=(bc*factor(platform,cfg),bq)
            old=days['growth'].get(day,(Decimal(0),Decimal(0)))
            days['growth'][day]=(old[0]+(spend-bc)*factor(platform,cfg),old[1]+bookings-bq)
        last=min(str(p['read_through']),str(through))
        for key in STREAMS:
            first=date.fromisoformat(p['ad_start']);end=date.fromisoformat(last);rows=[]
            while first<=end:
                cost,bookings=days[key].get(str(first),(Decimal(0),Decimal(0)))
                rows.append({'date':str(first),'spend':str(cost),'bookings':str(bookings)})
                first+=timedelta(days=1)
            if any(Decimal(r['spend'])>0 for r in rows):
                output[key].append({**p,'rows':rows,'bookings_valid':True,'read_through':last})
    return output


def best_observed_week(projects,through,days,cfg=None,expected=None):
    series,error=joint_projects([p for p in projects if p.get('category','檔期')=='檔期'],cfg,expected)
    if error:return None
    best=None
    for p in series:
        rows=[r for r in p['rows'] if r['date']<=str(through)]
        for i in range(0,len(rows)-6,7):
            block=rows[i:i+7]
            if (date.fromisoformat(block[-1]['date'])-date.fromisoformat(block[0]['date'])).days!=6:continue
            cash=sum((Decimal(r['spend']) for r in block),Decimal(0));bookings=sum((Decimal(r['bookings']) for r in block),Decimal(0))
            if cash<=0 or bookings<=0:continue
            record={'project_id':p['id'],'since':block[0]['date'],'until':block[-1]['date'],
                'cash':float(cash),'bookings':float(bookings),'average_cpa':float(cash/bookings),
                'equivalent_budget':float(cash/7*days),'equivalent_bookings':float(bookings/7*days)}
            if best is None or record['average_cpa']<best['average_cpa']:best=record
    return best


def response(fit,x):
    if x<=0:return 0.
    z=float(fit['slope'])*(math.log(float(fit['k']))-math.log(x))
    h=0. if z>700 else 1. if z < -700 else 1/(1+math.exp(z))
    return float(fit['amplitudes']['all'])*h


def capacity_constraints(sources,days,cfg):
    """Theoretical 100% demand scope, not historical achieved coverage."""
    from mori.retention_capacity import capacity_projection
    cap=capacity_projection(sources or {},days)
    limits={};rows=[]
    for platform,key in [('meta','meta_retention'),('google','google_brand')]:
        item=cap['platforms'][platform]
        ready=item.get('status')=='estimated'
        if ready and item['source'].get('currency')!='TWD':
            ready=False;item={**item,'reason':'量體來源非台幣，暫不混算。'}
        lower=float(Decimal(item['lower'])*factor(platform,cfg)) if ready else None
        upper=float(Decimal(item['upper'])*factor(platform,cfg)) if ready else None
        if ready:limits[key]=upper/days
        source=item.get('source',{})
        rows.append({'stream':key,'status':'estimated' if ready else item.get('status','missing'),
            'lower_cash':lower,'upper_cash':upper,'target':1.,'historical_coverage':None,
            'reason':item.get('reason'),
            'basis':'目前母體 × 歷史頻次 × CPM，100% 為理論情境，非保證可達' if platform=='meta' else ('整段搜尋曝光比重：補預算流失及100%曝光分開試算；非硬性量體限制' if item.get('source',{}).get('method')=='search_impression_share' else '三類品牌字搜尋量 × 歷史 CTR × CPC，100% 承接情境'),
            'search_scenarios':item.get('source',{}).get('scenarios',[]),
            'measured_at':source.get('audience_measured_at'),'calibration_reach':source.get('calibration_reach'),
            'coverage_reason':'缺少同期間歷史母體，不以現在母體倒算歷史最高觸及率' if platform=='meta' else None})
    return limits,rows


class Frontier:
    """Global coarse allocation search plus continuous local refinement.

    The numerical candidate is not a claim of a proven global financial optimum.
    Three dimensions are small enough to enumerate a triangle and refine it.
    """
    def __init__(self,fits,days,limits=None,floors=None):
        self.fits=fits;self.days=days;self.cache={}
        self.caps=[min(FINANCE_SCOPE/days,(limits or {}).get(k,FINANCE_SCOPE/days)) for k in STREAMS]
        self.high=min(FINANCE_SCOPE/days,sum(self.caps))
        self.floors=[float((floors or {}).get(k,0.)) for k in STREAMS]
        self.low=sum(self.floors)
        self.anchors=[]
        for key in STREAMS:
            fit=fits[key];k=float(fit['k']);s=float(fit['slope'])
            self.anchors.append([0.,k,*map(float,fit['ranges']['all']),
                k*(s-1)**(1/s) if s>1 else 0.,k*((s-1)/(s+1))**(1/s) if s>1 else 0.])

    def allocate(self,x):
        x=min(max(self.low,float(x)),self.high);cachekey=round(x,9)
        if cachekey in self.cache:return self.cache[cachekey]
        if x<=0:return (0.,(0.,0.,0.))
        caps=self.caps;floors=self.floors
        def score(a,b):
            c=x-a-b
            if any(v<floor-1e-7 or v>cap+1e-7 for v,floor,cap in zip((a,b,c),floors,caps)):return -1.
            return sum(response(self.fits[key],max(0.,v)) for key,v in zip(STREAMS,(a,b,c)))
        lo=max(floors[0],x-caps[1]-caps[2]);hi=min(x-floors[1]-floors[2],caps[0]);best=(-1.,(0.,0.,0.))
        aa={lo+(hi-lo)*i/24 for i in range(25)}|{min(hi,max(lo,v)) for v in self.anchors[0]}
        aa|={min(hi,max(lo,x-v)) for v in self.anchors[1]+self.anchors[2]}
        for a in aa:
            low=max(floors[1],x-a-caps[2]);high=min(x-a-floors[2],caps[1])
            bb={low+(high-low)*j/24 for j in range(25)}|{min(high,max(low,v)) for v in self.anchors[1]}
            bb|={min(high,max(low,x-a-v)) for v in self.anchors[2]}
            for b in bb:
                value=score(a,b)
                if value>best[0]:best=(value,(a,b,max(0.,x-a-b)))
        step=x/24
        for _ in range(18):
            a,b,_=best[1]
            for da in (-step,0.,step):
                for db in (-step,0.,step):
                    value=score(a+da,b+db)
                    if value>best[0]:best=(value,(max(0.,a+da),max(0.,b+db),max(0.,x-a-da-b-db)))
            step/=2
        self.cache[cachekey]=best
        return best

    def point(self,budget,cfg):
        x=min(max(self.low,budget/self.days),self.high);q,allocation=self.allocate(x)
        delta=max(x*0.0002,0.01/self.days)
        low=max(self.low,x-delta);high=min(self.high,x+delta)
        derivative=(self.allocate(high)[0]-self.allocate(low)[0])/(high-low) if high>low else 0.
        bookings=q*self.days;cost=x*self.days
        economic=unit_economics(cfg)
        revenue=bookings*float(economic['expected_revenue']);profit=revenue*float(cfg['margin'])
        extrapolated=any(v<self.fits[k]['ranges']['all'][0]-1e-7 or v>self.fits[k]['ranges']['all'][1]+1e-7 for k,v in zip(STREAMS,allocation))
        return {'budget':cost,'bookings':bookings,'revenue':revenue,'profit_estimate':profit,
            'average_cpa':cost/bookings if bookings>0 else None,'marginal_cpa':1/derivative if derivative>1e-12 else None,
            'extrapolated':extrapolated,'allocations':{k:{'cash':v*self.days,'bookings':response(self.fits[k],v)*self.days} for k,v in zip(STREAMS,allocation)}}


def minimize(fn,left,right):
    ratio=(math.sqrt(5)-1)/2
    a=right-ratio*(right-left);b=left+ratio*(right-left);fa=fn(a);fb=fn(b)
    for _ in range(32):
        if fa<fb:right,b,fb=b,a,fa;a=right-ratio*(right-left);fa=fn(a)
        else:left,a,fa=a,b,fb;b=left+ratio*(right-left);fb=fn(b)
    return (left+right)/2


def efficiency_on_support(fits,days,cfg,limits=None):
    """Lowest average CPA conditional on all stream intensities seen in history.

    Never compare a plausible interior point with an unsupported near-zero
    extrapolation. Boundary and flat minima remain references, not fake optima.
    """
    floors={k:max(0.,float(f['ranges']['all'][0])) for k,f in fits.items()}
    upper={k:min(float(f['ranges']['all'][1]),(limits or {}).get(k,float('inf'))) for k,f in fits.items()}
    curves=Frontier(fits,days,upper,floors)
    low,high=curves.low*days,curves.high*days
    if low<=0 or high<=low or any(floors[k]>upper[k] for k in STREAMS):
        return {'point':None,'reference':None,'status':'no_supported_range','budget_range':[low,high],
            'reason':'成效資料可建模，但本次走期與量體／財務範圍內沒有共同歷史投放強度；不是缺少花費或訂位欄位。'}
    budgets={low+(high-low)*i/40 for i in range(41)}
    # Add simultaneous per-stream stationary points as deterministic candidates.
    stationary=sum(float(f['k'])*(float(f['slope'])-1)**(1/float(f['slope'])) if float(f['slope'])>1 else floors[k] for k,f in fits.items())*days
    budgets.add(min(high,max(low,stationary)))
    points=[curves.point(b,cfg) for b in sorted(budgets)]
    candidates=list(points)
    for i,p in enumerate(points[1:-1],1):
        if p['average_cpa'] is not None and p['average_cpa']<=points[i-1]['average_cpa'] and p['average_cpa']<=points[i+1]['average_cpa']:
            value=minimize(lambda b:curves.point(b,cfg)['average_cpa'],points[i-1]['budget'],points[i+1]['budget'])
            candidates.append(curves.point(value,cfg))
    best=min(candidates,key=lambda p:p['average_cpa'])
    eps=max(1e-7,abs(best['average_cpa'])*1e-5)
    left,right=points[0],points[-1]
    if max(p['average_cpa'] for p in points)-best['average_cpa']<=eps:
        status='flat';best=left
        reason='歷史範圍內平均 CPA 接近持平，尚無唯一最低點。先列範圍內最低投入作效率參考，不冒充甜蜜點。'
    elif left['average_cpa']<=best['average_cpa']+eps:
        status='lower_boundary';best=left
        reason='歷史範圍內，最低平均 CPA 出現在最低投放強度端，還沒看到更低投入後 CPA 回升。現有數據可給效率參考；要驗證更低預算，需相近條件的較低投放強度紀錄，不必重補相同欄位。'
    elif right['average_cpa']<=best['average_cpa']+eps:
        status='upper_boundary';best=right
        reason='歷史範圍內，平均 CPA 到最高投放強度端仍最低，尚未看到反轉。現有數據可給效率參考；更高投入需分段實投驗證，不先當成最佳點。'
    else:
        return {'point':{**best,'efficiency_scope':'historical_support'},'reference':best,'status':'internal_minimum',
                'budget_range':[low,high],'reason':'已在各區塊歷史投放強度範圍內，辨識平均 CPA 的內部最低點；仍屬模型估計。'}
    return {'point':None,'reference':{**best,'efficiency_scope':status},'status':status,'budget_range':[low,high],'reason':reason}


def decision_items(answer):
    """One public point per distinct decision; profit estimate lives on ceiling."""
    items=[]
    if answer.get('validation_start'):items.append(('validation_start','效率驗證起點',answer['validation_start']))
    elif answer.get('efficiency'):items.append(('efficiency','效率甜蜜點',answer['efficiency']))
    elif answer.get('efficiency_reference'):items.append(('efficiency_reference','歷史範圍效率參考',answer['efficiency_reference']))
    if answer.get('ceiling'):items.append(('ceiling','加碼上限情境' if answer.get('planning_basis')=='mixed_history_reference' else '建議加碼上限',answer['ceiling']))
    return items


def solve_frontier(fits,days,cfg=None,limits=None):
    cfg=planning_config(cfg);frontier=Frontier(fits,days,limits);target=float(cfg['reference_cpa'])
    high=frontier.high*days
    low=max(.01,min(float(f['k']) for f in fits.values())*days*1e-6)
    if high<=low:return {'status':'missing','reason':'量體範圍不足以搜尋決策點。','curve':[],'efficiency':None,'profit':None,'ceiling':None}
    budgets={math.exp(math.log(low)+(math.log(high)-math.log(low))*i/80) for i in range(81)}|{high}
    for anchors in frontier.anchors:
        budgets|={min(high,max(low,v*days)) for v in anchors if v>0}
    points=[frontier.point(x,cfg) for x in sorted(budgets)]
    valid=[p for p in points if p['average_cpa'] is not None]
    efficiency=efficiency_on_support(fits,days,cfg,limits)
    sweet=efficiency['point']
    crossings=[]
    for a,b in zip(points,points[1:]):
        if a['marginal_cpa'] is not None and a['marginal_cpa']<=target and (b['marginal_cpa'] is None or b['marginal_cpa']>=target):
            left,right=a['budget'],b['budget']
            for _ in range(32):
                mid=(left+right)/2;p=frontier.point(mid,cfg)
                if p['marginal_cpa'] is not None and p['marginal_cpa']<=target:left=mid
                else:right=mid
            p=frontier.point((left+right)/2,cfg)
            if p['average_cpa'] is not None and p['average_cpa']<=target:crossings.append(p)
    ceiling=max(crossings,key=lambda p:p['budget'],default=None)
    admissible=[p for p in points if p['average_cpa'] is not None and p['average_cpa']<=target and p['marginal_cpa'] is not None and p['marginal_cpa']<=target]
    if ceiling:admissible.append(ceiling)
    profit=max(admissible,key=lambda p:p['profit_estimate'],default=None)
    if profit:profit={**profit,'at_boundary':not bool(ceiling) and abs(profit['budget']-high)<1.}
    chosen=[(label,p) for _,label,p in decision_items({'efficiency':sweet,'efficiency_reference':efficiency['reference'] if not sweet else None,'ceiling':ceiling})]
    # Decision markers have their own data. A support-constrained efficiency
    # point must not be inserted into the unrestricted allocation frontier.
    points=sorted(points,key=lambda p:p['budget'])
    # A compact, data-derived table: seven log-spaced points plus actual solved decisions.
    table=[]
    if valid:
        display_low=max(1.,min(float(f['ranges']['all'][0]) for f in fits.values())*days)
        display=[p for p in valid if p['budget']>=display_low] or valid[-1:]
        selected={round(p['budget'],6):p for p in display[::max(1,len(display)//6)]}
        selected[round(valid[-1]['budget'],6)]=valid[-1]
        for label,p in chosen:
            if p:selected[round(p['budget'],6)]={**p,'decision':label}
        previous=None
        for p in sorted(selected.values(),key=lambda p:p['budget']):
            table.append({**p,'additional_cash':p['budget']-previous['budget'] if previous else None,
                          'additional_profit_estimate':p['profit_estimate']-previous['profit_estimate'] if previous else None})
            previous=p
    return {'status':'estimated','efficiency':sweet,'profit':profit,'ceiling':ceiling,'curve':points,'scenarios':table,
        'finance_scope':FINANCE_SCOPE,'search_high':high,'coincident':bool(profit and ceiling and abs(profit['budget']-ceiling['budget'])<1.),
        'efficiency_reference':efficiency['reference'] if not sweet else None,'efficiency_status':efficiency['status'],
        'efficiency_range':efficiency['budget_range'],'efficiency_reason':efficiency['reason'],
        'ceiling_reason':None if ceiling else ('目前試算範圍尚未觸及 $'+str(int(target))+' 邊際 CPA；真正上限尚未辨識。' if admissible else '目前沒有同時符合平均與邊際 CPA 管理門檻的方案。')}


def analyze(projects,through,days,cfg=None,expected=None,sources=None):
    from mori.festival_model import build_models
    cfg=planning_config(cfg)
    empty={'version':VERSION,'status':'missing','efficiency':None,'profit':None,'ceiling':None,'curve':[],'scenarios':[],'models':{},'capacities':[]}
    try:
        if not projects:return {**empty,'reason':'尚無可用檔期資料。'}
        streams=split_projects(projects,through,cfg,expected)
        models={};fits={}
        for key in STREAMS:
            result=build_models(streams[key],through)
            fit=result['aggregate']['fit'];models[key]={'fit':fit,'diagnostics':result['aggregate']['diagnostics'],'project_ids':result['aggregate']['included_ids']}
            if fit.get('status')=='estimated':fits[key]=fit
        limits,capacities=capacity_constraints(sources,days,cfg)
        if len(fits)==len(STREAMS):
            common=set.intersection(*(set(models[k]['project_ids']) for k in STREAMS))
            if not common:
                return {**empty,'reason':'三個區塊沒有共同通過校準的檔期，未拼接不同條件的曲線。','models':models,'capacities':capacities}
            if any(set(models[k]['project_ids'])!=common for k in STREAMS):
                fits={}
                for key in STREAMS:
                    result=build_models([p for p in streams[key] if p['id'] in common],through)
                    fit=result['aggregate']['fit'];models[key]={'fit':fit,'diagnostics':result['aggregate']['diagnostics'],'project_ids':result['aggregate']['included_ids']}
                    if fit.get('status')=='estimated':fits[key]=fit
        if len(fits)!=len(STREAMS):
            return {**empty,'reason':'部分區塊尚無足夠且通過回測的每日資料；下方列出各區塊原因，不沿用舊整體曲線。','models':models,'capacities':capacities}
        warnings=[]
        for key,cap in list(limits.items()):
            if cap<float(fits[key]['ranges']['all'][0]):
                warnings.append(LABELS[key]+' 量體估值低於歷史投放強度，暫不套用此量體限制。')
                limits.pop(key)
        answer=solve_frontier(fits,days,cfg,limits)
        if cfg.get('customer_mix') is not None:
            from mori.customer_mix import constrain
            answer=constrain(answer,fits,days,cfg,limits)
        historical=best_observed_week([p for p in projects if p['id'] in common],through,days,cfg,expected)
        return {**empty,**answer,'models':models,'capacities':capacities,'warnings':warnings,
            'historical_best':historical,'capacity_complete':len(limits)==2,'days':days,'through':str(through),
            'basis':'兩區塊三條觀察曲線，數值搜尋配置與決策點；8% 為費用後利潤估值，不再扣廣告費。'}
    except (AppError,KeyError,ValueError,TypeError,OverflowError) as exc:
        return {**empty,'reason':str(exc) if isinstance(exc,AppError) else '模型資料或參數尚未完整核對，未產生替代數字。'}

