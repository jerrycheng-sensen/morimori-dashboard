"""Immutable private forecasts and like-for-like retrospective reconciliation."""
from datetime import datetime
from decimal import Decimal
import uuid
from mori.core import AppError,TAIPEI
from mori.investment_model import factor,config,json_safe,unit_economics


def make_record(point,label,cfg,begin,end,training_ids,source_at,target=''):
    from mori.festival_decision import VERSION
    return json_safe({'model_version':VERSION,'id':uuid.uuid4().hex,'created_at':datetime.now(TAIPEI).isoformat(),'since':str(begin),'until':str(end),
        'target_id':target,'decision':label,'training_ids':list(training_ids),'source_at':source_at,
        'assumptions':{k:cfg[k] for k in ('ticket','party_size','cancel_rate','margin','reference_cpa','meta_fee','google_fee','vat')},
        'customer_mix':cfg.get('customer_mix'), 'scenario_details':point.get('scenario_details'),
        'forecast':{k:point.get(k) for k in ('budget','bookings','revenue','profit_estimate','average_cpa','marginal_cpa','target_marginal_cpa','extrapolated','efficiency_scope','new_bookings_estimate','returning_bookings_estimate','new_share_estimate','planning_basis','mix_validated','target_new_groups','target_returning_groups','target_new_share')}})


def save_record(store,record):
    if not record.get('id') or not record.get('forecast'):raise AppError('預測尚未完整，未保存。')
    current,sha=store.read('festival-plans.json',{'records':[]})
    if any(r['id']==record['id'] for r in current.get('records',[])):return
    store.write('festival-plans.json',{'records':(current.get('records',[])+[record])[-80:]},sha,message='保存檔期預測與原始假設 [skip ci]')


def reconcile(record,projects,through):
    forecast=record['forecast'];row={'保存時間':record['created_at'],'開始':record['since'],'結束':record['until'],
        '採用方案':record['decision'],'預估公司支出':forecast['budget'],'預估訂位':forecast['bookings'],
        '預估利潤估值':forecast['profit_estimate'],'對帳狀態':'尚未指定檔期'}
    if forecast.get('planning_basis') == 'fixed_cost_sensitivity':
        return {**row,'對帳狀態':'新舊客成本情境，待同範圍分群實績核對'}
    target=next((p for p in projects if p['id']==record.get('target_id')),None)
    if not record.get('target_id'):return row
    if target is None:return {**row,'對帳狀態':'尚無對應檔期實績'}
    if target['ad_start']!=record['since'] or target['ad_end']!=record['until']:return {**row,'對帳狀態':'走期不同，未混合對帳'}
    if str(through)<record['until'] or target['read_through']<record['until']:return {**row,'對帳狀態':'尚待全檔資料成熟'}
    if target.get('observed_through',target['read_through'])>record['until']:
        return {**row,'對帳狀態':'觀察範圍較長，待取得同規劃走期的整段花費；不混入走期後資料'}
    components=target.get('components',[])
    if not components or any(c.get('bookings_valid',target.get('bookings_valid',False)) is not True for c in components):
        return {**row,'對帳狀態':'訂位事件待核對'}
    cfg=config(record['assumptions'])
    cash=sum((Decimal(str(c['spend']))*factor(c['platform'],cfg) for c in components),Decimal(0))
    bookings=sum((Decimal(str(c['bookings'])) for c in components),Decimal(0))
    profit=bookings*unit_economics(cfg)['contribution_per_booking']
    return {**row,'對帳狀態':'已核對平台實績','新舊客實績核對':'尚無顧客身分資料，未驗證目標比例' if record.get('customer_mix') else '原預測未設定新舊客目標','實績換算公司支出':float(cash),'平台實際訂位':float(bookings),
        '訂位預測差異':float(bookings)-float(forecast['bookings']),
        '原假設換算實績利潤估值':float(profit)}

