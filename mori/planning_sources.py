"""Explicit-refresh source collection for conditional planning, not identity inference."""
from datetime import date
from decimal import Decimal
import json
import re

from mori.core import AppError, TAIPEI
from mori.project_matching import verified_match
from mori.retention_capacity import _pages
from mori.search_demand import number

VERSION = 2
AUDIENCE_PATH = 'model-evidence/meta-returning-audience-six-regions-2026-12-30.json'
GROWTH_PATH = 'model-evidence/taozhu-meta-growth-2026-11-03-2026-12-27.json'


def region(name):
    text = str(name).replace('臺', '台')
    found = [r for r in ('新北','桃園','新竹','台中','台南','高雄') if r in text]
    return found[0] if len(found) == 1 else None


def _read(store, path):
    try:
        value, _ = store.read(path, {})
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _report_rows(reports, key, since, until):
    """Reuse one covering cohort; never concatenate overlapping API batches."""
    candidates = [(k, r) for k, r in reports.items() if k[0] == key and str(k[1]) <= since and str(k[2]) >= until]
    if not candidates:
        return []
    _, chosen = min(candidates, key=lambda kr: (date.fromisoformat(str(kr[0][2]))-date.fromisoformat(str(kr[0][1]))).days)
    return [r for r in chosen.get('rows', []) if since <= str(r['date']) <= until]


def _insights(provider, account, identifiers, since, until, field='ad.id'):
    if not identifiers or any(not str(i).isdigit() for i in identifiers) or len(identifiers)>1000:
        raise AppError('規劃校準來源ID未完整核對。')
    action = account.get('meta_action_type')
    if not action:
        raise AppError('Meta購買事件尚未設定。')
    currency=provider._get('act_'+str(account['account_id']).removeprefix('act_'),{'fields':'currency'}).get('currency')
    if currency!='TWD':
        raise AppError('Meta校準來源幣別未確認為TWD，不換算公司支出。')
    params = {'level':'adset', 'time_increment':'all_days', 'limit':500,
              'fields':'adset_id,adset_name,campaign_name,date_start,date_stop,spend,impressions,reach,actions',
              'filtering':json.dumps([{'field':field,'operator':'IN','value':sorted(identifiers)}]),
              'time_range':json.dumps({'since':since,'until':until}),
              'action_report_time':'impression','use_unified_attribution_setting':'true'}
    rows = _pages(provider, 'act_'+str(account['account_id']).removeprefix('act_')+'/insights', params)
    seen, output = set(), []
    for raw in rows:
        aid = str(raw.get('adset_id', ''))
        if not aid.isdigit() or aid in seen or raw.get('date_start') != since or raw.get('date_stop') != until:
            raise AppError('Meta整段校準來源期間或重複列未核對。')
        seen.add(aid)
        purchases = next((a.get('value') for a in raw.get('actions', []) if a.get('action_type') == action), 0)
        output.append({'adset_id':aid, 'adset_name':str(raw.get('adset_name','')),
            'campaign_name':str(raw.get('campaign_name','')), 'since':since, 'until':until,
            'spend':str(number(raw.get('spend'))), 'impressions':str(number(raw.get('impressions'))),
            'reach':str(number(raw.get('reach'))), 'purchases':str(number(purchases)),
            'currency':currency})
    return output


def collect(store, settings, projects, catalogs, reports, factory, now):
    """No calls on page/filter changes. Called only by the explicit model refresh."""
    audience, growth = _read(store, AUDIENCE_PATH), _read(store, GROWTH_PATH)
    result = {'version':VERSION, 'updated_at':now.isoformat(), 'audience_reference':audience,
              'retention_samples':[], 'growth':{}, 'search_snapshots':[], 'diagnostics':[]}
    from mori.customer_mix_scenarios import EVIDENCE_PATH
    result['customer_segments'] = _read(store, EVIDENCE_PATH)
    accounts = {a['key']:a for a in settings.get('accounts', [])}
    for p in projects:
        since, until = p['ad_start'], p['ad_end']
        for key in sorted({u['account_key'] for u in p.get('source_units',[]) if u['platform']=='meta'}):
            units = {u['adset_id']:u for u in p['source_units'] if u['platform']=='meta' and u['account_key']==key
                     and '轉換' in u.get('campaign_name','') and re.search('再行銷|暖受眾|舊客',u.get('campaign_name',''))}
            if not units:
                continue
            plans = [x for x in settings.get('projects',[]) if x.get('group_id')==p['id'] and x.get('account_key')==key]
            daily = [r for r in _report_rows(reports,key,since,until) if str(r.get('adset_id')) in units and any(verified_match(plan,r) is True for plan in plans)]
            ad_ids = {str(r['ad_id']) for r in daily if r.get('ad_id')}
            try:
                rows = _insights(factory(accounts[key]),accounts[key],ad_ids,since,until)
                expected={str(r['adset_id']) for r in daily if number(r.get('impressions',0))>0}
                if not expected <= {r['adset_id'] for r in rows}:
                    raise AppError('混投代理部分廣告組合未回傳，不以缺列當零成本。')
                if any(r['adset_id'] not in units for r in rows):
                    raise AppError('Meta代理校準回傳了範圍外組合。')
                for r in rows:
                    aid=r['adset_id']
                    if aid not in units:
                        raise AppError('Meta代理校準回傳了範圍外組合。')
                    r.update(project_id=p['id'],project_name=p['name'],account_key=key,
                        region=region(units[aid].get('adset_name','')), scope='project_matched_ads',
                        active_days=len({str(x['date']) for x in daily if str(x['adset_id'])==aid and number(x.get('impressions',0))>0}),
                        basis='mixed_retargeting_proxy',identity_verified=False,observed_at=now.isoformat())
                    result['retention_samples'].append(r)
            except Exception as exc:
                result['diagnostics'].append({'source':'retention','project_id':p['id'],
                    'reason':str(exc) if isinstance(exc,AppError) else 'Meta混投代理來源本次未完整取得。'})
        # Historical project windows, not the legacy last-complete-month source.
        try:
            from mori.regional_search import scope
            context=scope(settings,p['id'],now.astimezone(TAIPEI).date())
            cached=_read(store,context['path'])
            if cached.get('signature')==context['signature']:
                result['search_snapshots'].append(cached)
            else:
                result['diagnostics'].append({'source':'google','project_id':p['id'],'reason':'此檔尚無已保存的地區搜尋快照；到Google搜尋承接讀取後再更新模型。'})
        except AppError as exc:
            result['diagnostics'].append({'source':'google','project_id':p['id'],'reason':str(exc)})
    if growth.get('account_key') in accounts and growth.get('rows'):
        account=accounts[growth['account_key']]
        since,until=growth['since'],growth['until']
        plans=[p for p in settings.get('projects',[]) if p.get('group_id')==growth.get('project_group_id') and p.get('account_key')==account['key']]
        daily=[r for r in _report_rows(reports,account['key'],since,until) if any(verified_match(p,r) is True for p in plans)]
        selected={str(r['ad_id']) for r in daily if r.get('ad_id')}
        try:
            rows=_insights(factory(account),account,selected,since,until,'ad.id')
            returned={r['adset_id'] for r in rows}
            expected={str(r['adset_id']) for r in daily if number(r.get('impressions',0))>0} | {str(r['adset_id']) for r in growth['rows']}
            if not expected <= returned:
                raise AppError('桃竹直接轉換來源未完整回傳，不替缺少的組合填零。')
            for r in rows:
                name=r['campaign_name']
                r['stage']='mixed_retargeting' if re.search('再行銷|暖受眾|舊客',name) else 'awareness' if '曝光' in name else 'traffic' if '流量' in name else 'engagement' if '互動' in name else 'direct_conversion' if '轉換' in name else 'unclassified'
            result['growth']={'status':'observed','since':since,'until':until,'account_key':account['key'],
                'rows':rows,'identity_verified':False,'basis':'same_period_whole_adset_API_costs',
                'source_screenshot':growth.get('source_screenshot_library_file_id'),'observed_at':now.isoformat()}
        except Exception as exc:
            result['growth']={'status':'unavailable','reason':str(exc) if isinstance(exc,AppError) else '桃竹漏斗整段來源本次未完整取得。'}
    return result


def retain_sources(current, previous):
    """Preserve successful sources after isolated failures, with their old date."""
    import copy
    result=copy.deepcopy(current)
    old=previous.get('retention_samples',[])
    failed={d.get('project_id') for d in result['diagnostics'] if d.get('source')=='retention'}
    present={(r['project_id'],r['account_key']) for r in result['retention_samples']}
    for r in old:
        if r['project_id'] in failed and (r['project_id'],r['account_key']) not in present:
            result['retention_samples'].append({**r,'retained':True,'observed_at':r.get('observed_at') or previous.get('updated_at')})
    if result['growth'].get('status')!='observed' and previous.get('growth',{}).get('status')=='observed':
        error=result['growth'].get('reason','本次未取得完整來源。')
        result['growth']={**copy.deepcopy(previous['growth']),'retained':True,
            'observed_at':previous['growth'].get('observed_at') or previous.get('updated_at'),'last_error':error}
    for name in ('audience_reference','search_snapshots','customer_segments'):
        if not result.get(name) and previous.get(name):
            result[name]=copy.deepcopy(previous[name])
            result['diagnostics'].append({'source':name,'reason':'本次未完整取得，沿用上次來源日期。'})
    return result


def context(inputs, days, cfg, project_ids=None):
    """Range endpoints are named assumptions, not confidence intervals or caps."""
    from mori.investment_model import factor
    cash_meta=factor('meta',cfg);cash_google=factor('google',cfg)
    selected=set(project_ids or [])
    samples=[s for s in inputs.get('retention_samples',[]) if not selected or s['project_id'] in selected]
    valid=[]
    for s in samples:
        span=(date.fromisoformat(s['until'])-date.fromisoformat(s['since'])).days+1
        cost,imps,reach=map(lambda k:number(s[k]),('spend','impressions','reach'))
        active=s.get('active_days',0)
        if not 0<active<=span or min(cost,imps,reach)<=0:
            continue
        valid.append({**s,'cpm':str(cost/imps*1000),'frequency':str(imps/reach),
            'calendar_cost_per_reach_day':cost/reach/span,'active_cost_per_reach_day':cost/reach/active})
    regions=[]
    for a in inputs.get('audience_reference',{}).get('rows',[]):
        local=[s for s in valid if s.get('region')==a['region']]
        basis=local or valid
        low=number(a['estimated_audience_lower'])*Decimal('.8')
        high=number(a['estimated_audience_upper'])*Decimal('.8')
        regions.append({'region':a['region'],'audience_lower':a['estimated_audience_lower'],
            'audience_upper':a['estimated_audience_upper'],'target_reach_lower':str(low),'target_reach_upper':str(high),
            'lower_cash':str(low*min(s['calendar_cost_per_reach_day'] for s in basis)*days*cash_meta) if basis else None,
            'upper_cash':str(high*max(s['active_cost_per_reach_day'] for s in basis)*days*cash_meta) if basis else None,
            'sample_count':len(basis),'local_proxy':bool(local),'identity_verified':False,
            'retained':any(s.get('retained') for s in basis),
            'basis':'本地歷史混投代理' if local else '其他地區歷史混投代理' if basis else '尚無可用混投代理'})
    growth=[]
    for stage in ('awareness','traffic','engagement','direct_conversion','mixed_retargeting','unclassified'):
        part=[r for r in inputs.get('growth',{}).get('rows',[]) if r['stage']==stage]
        if part:
            cost=sum((number(r['spend']) for r in part),Decimal(0));q=sum((number(r['purchases']) for r in part),Decimal(0))
            growth.append({'stage':stage,'media':str(cost),'cash':str(cost*cash_meta),
                'platform_purchases':str(q),'cash_cpa':str(cost*cash_meta/q) if q>0 else None,'identity_verified':False})
    searches=[]
    for snapshot in inputs.get('search_snapshots',[]):
        if selected and snapshot['id'] not in selected:
            continue
        for account in snapshot.get('accounts',[]):
            for r in account.get('rows',[]):
                sc=r.get('scenario')
                searches.append({'project_id':snapshot['id'],'project_name':snapshot['name'],
                    'region':r['region'],'kind':r['kind'],'since':r['since'],'until':r['until'],
                    'historical_media':r.get('historical',{}).get('cost'),
                    'calendar_recovery_cash':str(number(sc['budget_recovery_cost'])/number(sc['reference_days'])*days*cash_google) if sc else None,
                    'active_full_cash':str(number(sc['full_eligibility_cost'])/number(sc['observed_days'])*days*cash_google) if sc else None,
                    'observed_days':r.get('observed_days'),'reason':r.get('scenario_reason')})
    return {'version':VERSION,'source_updated_at':inputs.get('updated_at'),'days':days,
            'retention_regions':regions,'retention_samples':[{k:s.get(k) for k in ('project_id','project_name','region','since','until','spend','impressions','reach','active_days','cpm','frequency','retained','observed_at')} for s in valid],
            'growth':growth,'growth_status':inputs.get('growth',{}).get('status','missing'),
            'growth_since':inputs.get('growth',{}).get('since'),'growth_until':inputs.get('growth',{}).get('until'),
            'growth_reason':inputs.get('growth',{}).get('reason') or inputs.get('growth',{}).get('last_error'),
            'growth_retained':inputs.get('growth',{}).get('retained',False),
            'growth_observed_at':inputs.get('growth',{}).get('observed_at') or inputs.get('updated_at'),
            'audience_provided_on':inputs.get('audience_reference',{}).get('provided_on'),'searches':searches,
            'diagnostics':inputs.get('diagnostics',[]),'mix_validated':False,
            'basis':'歷史混投成本代理與明示強度換算；新舊客3:7仍為待驗證目標，未用承接預算修飾整體曲線上限。'}

