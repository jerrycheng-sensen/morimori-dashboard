"""Meta giveaway policy: ONLY the verified ad name containing 抽獎 qualifies."""
from decimal import Decimal
import pandas as pd
from mori.overview_data import metrics,divide

RULE = 'meta_ad_name_contains_抽獎_v1'
GROUPS = {'all':'全案含抽獎','without':'排除抽獎','only':'僅抽獎廣告','unknown':'名稱待核對'}


def giveaway_status(row):
    if row.get('platform')!='meta':return 'N/A'
    name=row.get('ad_name')
    if not isinstance(name,str) or not name.strip():return 'unknown'
    verified=row.get('names_verified')
    fields=row.get('verified_name_fields')
    fields=fields if isinstance(fields,(list,tuple,set)) else []
    if verified is not None and pd.notna(verified) and not verified and 'ad_name' not in fields:return 'unknown'
    return 'only' if '抽獎' in name else 'without'


def giveaway_frame(frame):
    part=frame[frame.platform=='meta'].copy()
    part['_giveaway']=[giveaway_status(r) for r in part.to_dict('records')]
    return part


def giveaway_summary(frame, *, reports=None, period=None):
    """Matched spend / matched interactions. Unknown ad names cannot become non-giveaways."""
    part=giveaway_frame(frame);output=[]
    for currency,whole in part.groupby('currency'):
        unknown=whole[whole['_giveaway']=='unknown'];unknown_names=not unknown.empty
        overall=metrics(whole,reports=reports,period=period)
        for key,label in GROUPS.items():
            scope=whole if key=='all' else whole[whole['_giveaway']==key]
            m=metrics(scope,reports=reports,period=period);empty=scope.empty
            interactions=Decimal(0) if empty else m['engagement']
            ids={(str(r.get('account_key','')),str(r.get('ad_id',''))) for r in scope.to_dict('records')}
            complete=key in ('all','unknown') or not unknown_names
            status='name_unconfirmed' if not complete else 'no_ads' if empty else 'metric_missing' if interactions is None else 'zero_interactions' if interactions==0 else 'ok'
            output.append({'currency':currency,'group':key,'label':label,'spend':m['spend'],
                'interactions':interactions,'ad_count':len(ids),'ad_days':len(scope),'project_count':int(scope.project_id.nunique()) if 'project_id' in scope else None,
                'cpe':divide(m['spend'],interactions) if complete else None,
                'spend_share':divide(m['spend'],overall['spend']),
                'interaction_share':divide(interactions,overall['engagement']),
                'classification_complete':complete,'unknown_ad_days':len(unknown),'status':status,'rule':RULE})
    return output


def project_giveaway_rows(frame,names=None):
    if frame.empty or 'project_id' not in frame:return []
    output=[]
    for gid,part in frame.groupby('project_id'):
        for row in giveaway_summary(part):output.append({'project_id':gid,'project_name':(names or {}).get(gid,gid),**row})
    return output
