"""Project-scoped attributed-booking scenarios, never audited revenue or profit."""
from decimal import Decimal, InvalidOperation
import re

from mori.core import AppError
from mori.overview_data import project_groups, project_slice

DEFAULTS = {'ticket':'1250','party_size':'3','cancel_rate':'0.33','margin':'0.08',
            'margin_basis':'after_ads','meta_fee':'0.03','google_fee':'0','vat':'0.05'}


def finance_config(raw=None):
    if raw is not None and not isinstance(raw,dict): raise AppError('專案營收假設格式不正確。')
    cfg={**DEFAULTS,**(raw or {})}
    try:
        for key in DEFAULTS.keys()-{'margin_basis'}:
            value=Decimal(str(cfg[key]))
            if not value.is_finite(): raise ValueError()
            if key in ('ticket','party_size') and value<=0: raise ValueError()
            if key in ('cancel_rate','meta_fee','google_fee','vat') and not 0<=value<=1: raise ValueError()
            if key=='margin' and not -1<=value<=1: raise ValueError()
            cfg[key]=str(value)
    except (InvalidOperation,ValueError,TypeError,KeyError):
        raise AppError('營收假設需為有效數字；客單與人數大於零，比例需在有效範圍。') from None
    if cfg['margin_basis'] not in ('before_ads','after_ads','unconfirmed'):
        raise AppError('請指定廣告前或廣告後的利潤率口徑。')
    cfg.setdefault('margin_source','manual');cfg.setdefault('monthly_margins',{})
    if cfg['margin_source'] not in ('manual','monthly') or not isinstance(cfg['monthly_margins'],dict):
        raise AppError('月份淨利率設定不正確。')
    rates=[]
    for month,raw_rate in cfg['monthly_margins'].items():
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',str(month)):raise AppError('月份格式應為 YYYY-MM。')
        try:
            rate=Decimal(str(raw_rate))
            if not rate.is_finite() or not -1<=rate<=1:raise ValueError()
        except (InvalidOperation,ValueError):raise AppError('每月淨利率須介於 -100% 與 100%。') from None
        rates.append(rate)
    if cfg['margin_source']=='monthly':
        if not rates:raise AppError('請先填入納入平均的每月淨利率。')
        cfg['margin']=str(sum(rates)/len(rates))
    return cfg


def validate_finance_configs(settings):
    configs=settings.get('overview_economics',{})
    if not isinstance(configs,dict): raise AppError('專案營收設定格式不正確。')
    for key,value in configs.items():
        if not isinstance(key,str) or not key: raise AppError('專案營收設定缺少代號。')
        finance_config(value)


def project_config(settings,project_id):
    return finance_config(settings.get('overview_economics',{}).get(project_id or 'all'))


def scenario(spend,bookings,platform,cfg):
    cfg=finance_config(cfg);D=lambda key:Decimal(cfg[key])
    spend=None if spend is None else Decimal(str(spend))
    fee=None if spend is None else spend*D('meta_fee' if platform=='meta' else 'google_fee')
    tax=None if spend is None else (spend+fee)*D('vat');cost=None if spend is None else spend+fee+tax
    revenue=None if bookings is None else Decimal(str(bookings))*D('ticket')*D('party_size')*(1-D('cancel_rate'))
    profit=None
    if revenue is not None and cfg['margin_basis']!='unconfirmed':
        if cfg['margin_basis']=='after_ads':profit=revenue*D('margin')
        elif cost is not None:profit=revenue*D('margin')-cost
    return {'spend':spend,'bookings':None if bookings is None else Decimal(str(bookings)),
            'fee':fee,'tax':tax,'full_cost':cost,'revenue':revenue,'profit':profit}


def financial_summary(frame,settings,project_id=None,period=None,*,reports=None):
    # Settings validation also runs in the lean scheduler without pandas.
    from mori.overview_tables import numeric
    groups=project_groups(settings)
    owners={index:[] for index in frame.index}
    if project_id and project_id!='all':
        owners={index:[project_id] for index in frame.index}
    elif period:
        for gid,group in groups.items():
            part,issue=project_slice(frame,group['plans'],period,settings)
            if not issue:
                for index in part.index: owners[index].append(gid)
    records=[];used={};issues=set();period_groups={}
    for index,row in frame.iterrows():
        ids=owners[index]
        ambiguous=len(ids)>1
        key=ids[0] if len(ids)==1 else 'all'
        cfg=project_config(settings,key);used[key]=cfg
        spend=numeric(row.get('spend_raw'))
        if spend is None:spend=numeric(row['spend'])
        r=scenario(spend,numeric(row.get('conversions')),row.platform,cfg)
        if ambiguous:
            r['revenue']=r['profit']=None;issues.add('部分廣告同時符合多個專案，營收與獲利暫不加總。')
        if cfg['margin_basis']=='unconfirmed':issues.add('尚有專案未確認利潤率口徑。')
        records.append({**r,'date':str(row.date),'platform':row.platform,'project_id':key})
        period_groups.setdefault((key,row.platform,ambiguous),[]).append(index)
    def aggregate(items):
        return {key:(None if not items or any(r[key] is None for r in items) else sum((r[key] for r in items),Decimal(0)))
                for key in ('spend','bookings','fee','tax','full_cost','revenue','profit')}
    period_records=records
    if reports is not None and period is not None:
        from mori.overview_data import metrics
        period_records=[]
        for (key,platform,ambiguous),indices in period_groups.items():
            m=metrics(frame.loc[indices],reports=reports,period=period)
            r=scenario(m['spend'],m['bookings'],platform,used[key])
            if ambiguous:r['revenue']=r['profit']=None
            period_records.append({**r,'platform':platform,'project_id':key,'spend_basis':m['spend_basis']})
    return {'total':aggregate(period_records),'platforms':{p:aggregate([r for r in period_records if r['platform']==p]) for p in ('meta','google')},
            'rows':records,'period_rows':period_records,'configs':used,'issues':sorted(issues)}
