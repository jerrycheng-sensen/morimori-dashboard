"""Explicit synthetic all-days evidence for positive accounting UI tests only."""
from copy import deepcopy
from decimal import Decimal


def with_period_audit(report, period):
    result=deepcopy(report)
    rows=result.get('rows',[])
    if not rows or rows[0].get('platform')!='meta':return result
    result.setdefault('account_key',rows[0]['account_key'])
    result.setdefault('currency',rows[0]['currency'])
    result.setdefault('timezone','Asia/Taipei')
    grouped={}
    for row in rows:
        identifier=str(row['ad_id'])
        item=grouped.setdefault(identifier,{'ad_id':identifier,'ad_name':row.get('ad_name','人工測試'),
            'date':period[0],'date_stop':period[1],'spend_raw':Decimal(0)})
        item['spend_raw']+=Decimal(str(row.get('spend_raw') or row['spend']))
    for item in grouped.values():item['spend_raw']=str(item['spend_raw'])
    result['meta_spend_audits']=[{'since':period[0],'until':period[1],'status':'ready',
        'currency':result['currency'],'timezone':result['timezone'],'rows':list(grouped.values()),
        'source':'synthetic_test_only'}]
    return result
