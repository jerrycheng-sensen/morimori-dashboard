"""The owner's two questions: marginal-CPA ceiling and minimum average CPA.

Solves the fitted curve rather than substituting an observed boundary. Points
outside training support are explicitly extrapolations, never verified budgets.
Joint cost uses both platforms; the conservative booking standard uses only the
previously confirmed Meta event, avoiding addition of overlapping platform counts.
"""
import math
from datetime import date,timedelta
from decimal import Decimal

from mori.investment_model import config,dec,factor,learned_mix,META_MIX


def metrics(fit,x,days,identifier='all'):
    k,s,a=float(fit['k']),float(fit['slope']),float(fit['amplitudes'][identifier])
    if x<=0 or k<=0 or s<=0 or a<=0: return None
    z=s*(math.log(k)-math.log(x))
    h=1/(1+math.exp(z)) if z<700 else 0.
    y=a*h;derivative=a*s*h*(1-h)/x
    return {'daily_cash':x,'budget':x*days,'bookings':y*days,
            'average_cpa':x/y if y>0 else None,'marginal_cpa':1/derivative if derivative>0 else None}


def solve_answers(fit,days,target=201,identifier='all'):
    empty={'ceiling':None,'sweet':None,'curve':[],'status':fit.get('status','missing')}
    if fit.get('status')!='estimated': return {**empty,'reason':fit.get('reason','模型尚未可用。')}
    k,s,a=float(fit['k']),float(fit['slope']),float(fit['amplitudes'][identifier])
    if not all(math.isfinite(v) and v>0 for v in (k,s,a,float(target))) or days<1:
        return {**empty,'status':'invalid','reason':'反應曲線參數不完整。'}
    low,high=fit['ranges'][identifier]
    def point(x):
        result=metrics(fit,x,days,identifier)
        if result:
            result['extrapolated']=not (low<=x<=high)
            result['strength_multiple']=x/high if x>high else x/low if x<low else 1.
        return result
    # Average CPA stationary point only exists for a sigmoid (s > 1).
    sweet=point(k*(s-1)**(1/s)) if s>1 else None
    sweet_reason=None if sweet else '目前推估中，預算越小平均 CPA 越低，沒有出現明確的最低點；不能拿最低投放額冒充甜蜜點。'
    # On the declining marginal-response branch, solve dBookings/dCash = 1 / target.
    inflection=k*((s-1)/(s+1))**(1/s) if s>1 else k*1e-12
    left=max(inflection,k*1e-12);initial=point(left)
    ceiling=None;reason=None
    if not initial or initial['marginal_cpa'] is None or initial['marginal_cpa']>target:
        reason='曲線沒有任何邊際 CPA 符合門檻的區間。'
    else:
        right=max(high,k,left*2)
        for _ in range(100):
            p=point(right)
            if p is None or p['marginal_cpa'] is None or p['marginal_cpa']>=target: break
            right*=2
        else: return {**empty,'status':'unbounded_numerically','reason':'尚未找到可用的門檻交點。'}
        for _ in range(100):
            middle=(left+right)/2;p=point(middle)
            if p and p['marginal_cpa'] is not None and p['marginal_cpa']<=target: left=middle
            else: right=middle
        crossing=point((left+right)/2)
        if crossing and crossing['average_cpa'] is not None and crossing['average_cpa']<=target:
            ceiling=crossing
        else: reason='邊際交點存在，但整體平均 CPA 已超門檻，不列為可投上限。'
    maximum=max([high]+[p['daily_cash'] for p in (sweet,ceiling) if p])
    minimum=min([low]+[p['daily_cash'] for p in (sweet,ceiling) if p])
    curve=[]
    for i in range(161):
        x=math.exp(math.log(minimum)+(math.log(maximum)-math.log(minimum))*i/160)
        p=point(x)
        if p and p['average_cpa'] is not None and p['marginal_cpa'] is not None: curve.append(p)
    return {'status':'estimated','ceiling':ceiling,'sweet':sweet,'ceiling_reason':reason,
            'sweet_reason':sweet_reason,'curve':curve,'target':target,
            'observed_budget_range':[low*days,high*days],
            'basis':'最高採邊際 CPA 觸及指定門檻；甜蜜點採整檔平均 CPA 的內部最小值。'}


def joint_projects(projects,cfg=None,expected_platforms=None):
    cfg=config(cfg);output=[];expected_platforms=expected_platforms or {}
    for p in projects:
        comps=p.get('components',[]);actual={c['platform'] for c in comps}
        required=set(expected_platforms.get(p['id'],actual))
        if not required<=actual: return None,'部分平台花費未完整取得，不能把缺少的成本當成零。'
        meta=[c for c in comps if c['platform']=='meta']
        if not meta: return None,'尚無已確認的 Meta 訂位標準。'
        if any(c.get('bookings_valid',p.get('bookings_valid',False)) is False for c in meta):
            return None,'Meta 訂位事件尚未核對，暫不推估。'
        if p.get('currency')!='TWD': return None,'檔期幣別需為 TWD。'
        daily={}
        for c in comps:
            for r in c['rows']:
                values=daily.setdefault(r['date'],[Decimal(0),Decimal(0)])
                values[0]+=dec(r['spend'])*factor(c['platform'],cfg)
                if c['platform']=='meta':values[1]+=dec(r['bookings'])
        current=date.fromisoformat(p['ad_start']);stop=date.fromisoformat(p['read_through']);rows=[]
        while current<=stop:
            cost,bookings=daily.get(str(current),[Decimal(0),Decimal(0)])
            rows.append({'date':str(current),'spend':str(cost),'bookings':str(bookings)})
            current+=timedelta(days=1)
        output.append({**p,'rows':rows,'bookings_valid':True})
    return output,None


def owner_answers(projects,through,days,cfg=None,expected_platforms=None):
    from mori.festival_model import build_models
    cfg=config(cfg);series,reason=joint_projects(projects,cfg,expected_platforms)
    if series is None: return {'status':'missing','reason':reason,'ceiling':None,'sweet':None,'curve':[]}
    if cfg['allocation_mode']=='specified':
        mix=learned_mix(projects,through)['meta']
        if not mix or any(k not in META_MIX and v>0 for k,v in mix.items()) or max(abs(mix.get(k,Decimal(0))-v) for k,v in META_MIX.items())>Decimal('.10'):
            return {'status':'mix_mismatch','reason':'指定 Meta 配置與歷史不一致，沒有足夠樣本估計這組配置；可先使用歷史配置情境。','ceiling':None,'sweet':None,'curve':[]}
    fitted=build_models(series,through);fit=fitted['aggregate']['fit']
    if fit.get('status')=='estimated':
        eligible=set(fitted['aggregate']['included_ids']);ranges=[]
        for p in series:
            xs=[float(dec(r['spend'])) for r in p['rows'] if r['date']<=str(through) and dec(r['spend'])>0]
            if p['id'] in eligible and xs:ranges.append((min(xs),max(xs)))
        if ranges:
            low=max(a for a,b in ranges);high=min(b for a,b in ranges)
            if low>=high:fit={'status':'unsupported','reason':'歷史檔期沒有共同投放強度可校準。'}
            else:fit={**fit,'ranges':{'all':[low,high]}}
    answers=solve_answers(fit,days,float(cfg['reference_cpa']))
    answers['booking_basis']='沿用已確認的 Meta 購買事件；Google 花費完整計入、未核對的 Google 訂位效果不列入。這是整檔保守成本情境，不稱為 Meta CPA，也不是雙平台實際去重總訂位。'
    answers['diagnostics']=fitted['aggregate'].get('diagnostics',[])
    answers['fit']=fit
    # Per-flight differences are empirical sensitivity, not a confidence interval.
    ranges={'ceiling':[],'sweet':[]}
    for p in series:
        f=fitted['individual'].get(p['id'],{})
        if f.get('status')!='estimated':continue
        r=solve_answers(f,days,float(cfg['reference_cpa']),p['id'])
        for key in ranges:
            if r.get(key):ranges[key].append(r[key]['budget'])
    answers['flight_sensitivity']={key:[min(v),max(v)] if len(v)>=2 else None for key,v in ranges.items()}
    return answers
