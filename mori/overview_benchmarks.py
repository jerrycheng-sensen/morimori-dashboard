"""Explicit-read historical festival benchmarks; no provider calls while rendering."""
from datetime import date
from decimal import Decimal
import pandas as pd
from mori.core import AppError
from mori.interaction_metrics import META_INTERACTION_BASIS
from mori.overview_data import project_groups,project_slice,metrics,divide
from mori.project_types import project_type
from mori.overview_finance import financial_summary,project_config,scenario

ADDITIVE=('spend','bookings','impressions','clicks','landing','engagement','outbound_clicks','all_clicks','video')
RATIOS={'cpa':('spend','bookings',1),'cpc':('spend','clicks',1),'ctr':('clicks','impressions',1),
        'cpe':('spend','engagement',1),'cpm':('spend','impressions',1000),'outbound_ctr':('outbound_clicks','impressions',1),
        'outbound_cpc':('spend','outbound_clicks',1),'all_cpc':('spend','all_clicks',1),'frequency':('impressions','reach',1)}


def collect_benchmarks(settings,keys,today,fetch):
    from mori.dashboard import report_frame
    accounts={a['key']:a for a in settings.get('accounts',[])}
    output=[];errors=[]
    for gid,group in project_groups(settings,keys).items():
        if project_type(group['group'])!='檔期':continue
        reports=[];windows={};failed=False
        for plan in group['plans']:
            start,end=plan['start'],min(plan['end'],str(today))
            if start>end:continue
            key=plan['account_key'];windows[key]=(start,end)
            try:reports.append(fetch(accounts[key],date.fromisoformat(start),date.fromisoformat(end),gid))
            except AppError as exc:errors.append(group['name']+'：'+str(exc));failed=True
        if failed or not reports:continue
        period=(min(w[0] for w in windows.values()),max(w[1] for w in windows.values()))
        frame=report_frame(reports)
        if frame.empty:continue
        frame,issue=project_slice(frame,group['plans'],period,settings)
        if issue:errors.append(group['name']+'：'+issue);continue
        if frame.empty:continue
        for (platform,currency),part in frame.groupby(['platform','currency']):
            # A platform-day is one project's planned calendar day; idle days count.
            days=set()
            for key in set(part.account_key):
                first,last=map(date.fromisoformat,windows[key])
                days.update(pd.date_range(first,last).strftime('%Y-%m-%d'))
            m=metrics(part)
            from mori.overview_data import known_sum
            m['video']=known_sum(part,'video_thruplays')
            from mori.overview_loading import daily_reach_for
            reach=daily_reach_for(part,reports,windows[next(iter(set(part.account_key)))]) if part.account_key.nunique()==1 else None
            m['reach']=None if reach is None else sum((Decimal(str(v)) for v in reach.values()),Decimal(0))
            fin=financial_summary(part,settings,gid,period)['total']
            def unit(r):
                for field in ('asset_group_id','ad_id','campaign_id'):
                    value=r.get(field)
                    if value is not None and pd.notna(value) and str(value):
                        return (r['account_key'],str(r['campaign_id']),field,str(value),str(r['date']))
            units=[unit(r) for r in part.to_dict('records')]
            output.append({'id':gid,'name':group['name'],'platform':platform,'currency':currency,'start':period[0],'end':period[1],
                           'days':len(days),'metrics':m,'revenue':fin['revenue'],'profit':fin['profit'],'units':units})
    return {'projects':output,'errors':errors,'meta_interaction_basis':META_INTERACTION_BASIS}


def benchmark_values(snapshot,currency,field,settings=None):
    if field in ('engagement','cpe') and snapshot.get('meta_interaction_basis') != META_INTERACTION_BASIS:return []
    result=[]
    for platform in ('meta','google'):
        if field in ('engagement','cpe') and platform != 'meta':continue
        entries=[e for e in snapshot.get('projects',[]) if e['currency']==currency and e['platform']==platform]
        units=[tuple(u) for e in entries for u in e.get('units',[])]
        if not entries or len(units)!=len(set(units)):continue
        def total(key):
            vals=[(scenario(e['metrics']['spend'],e['metrics']['bookings'],platform,project_config(settings,e['id']))[key] if settings is not None else e[key]) if key in ('revenue','profit') else e['metrics'].get(key) for e in entries]
            return None if any(v is None for v in vals) else sum((Decimal(str(v)) for v in vals),Decimal(0))
        if field in RATIOS:
            numerator,denominator,factor=RATIOS[field];a,b=total(numerator),total(denominator)
            value=divide(None if a is None else a*factor,b)
        else:value=divide(total(field),sum(e['days'] for e in entries))
        if value is not None:result.append({'平台':'Meta' if platform=='meta' else 'Google Ads','value':float(value),'count':len(entries)})
    return result

