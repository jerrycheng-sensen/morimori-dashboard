"""Explicit project-category reads and comparable four-benefit benchmarks."""
from datetime import date
from decimal import Decimal
import hashlib
import json
import pandas as pd
from mori.core import AppError
from mori.dashboard import report_frame
from mori.overview_data import project_groups, project_slice, metrics, divide, activity_type
from mori.project_types import project_type
from mori.report_exports import bundle, project_metadata, ad_rows, metric_rows, precision_frame

CATEGORIES=('檔期','新店開幕','特殊專案','待分類')


# Increment when row identity policy changes; failed .74 snapshots need a new read.
IDENTITY_VERSION = 'daily-units-v2'


def _identifier(value):
    """DataFrame union fills platform-inapplicable fields with truthy NaN."""
    if value is None or isinstance(value,(dict,list,tuple)) or pd.isna(value):return ''
    value=str(value).strip()
    return '' if value.casefold() in ('nan','none','<na>','nat') else value


def daily_unit_key(row):
    account,platform,day,campaign=(_identifier(row.get(k)) for k in ('account_key','platform','date','campaign_id'))
    if not all((account,platform,day,campaign)):return None
    # Choose by the actual platform/resource, never by truthiness of a union column.
    asset=_identifier(row.get('asset_group_id')) if platform=='google' else ''
    if asset:
        kind,group,unit='asset_group','',asset
    else:
        kind='ad';unit=_identifier(row.get('ad_id'))
        group=_identifier(row.get('adset_id')) if platform=='google' else ''
    if not unit:return None
    return account,platform,day,campaign,kind,group,unit


def daily_identity_issues(frame):
    from collections import Counter
    records=frame.to_dict('records');keys=[daily_unit_key(r) for r in records]
    counts=Counter(key for key in keys if key is not None)
    output=[]
    seen=set()
    for row,key in zip(records,keys):
        if key is not None and counts[key]<2:continue
        signature=key or ('missing',str(row.get('account_key')),str(row.get('date')),str(row.get('campaign_id')))
        if signature in seen:continue
        seen.add(signature)
        output.append({'code':'missing_daily_identity' if key is None else 'duplicate_daily_units',
            'platform':_identifier(row.get('platform')),'date':_identifier(row.get('date')),
            'campaign_id':_identifier(row.get('campaign_id')),'campaign_name':_identifier(row.get('campaign_name')),
            'unit_kind':None if key is None else key[4],'adset_id':None if key is None else key[5],
            'unit_id':None if key is None else key[6],'row_count':None if key is None else counts[key]})
    return output


def diagnostic_rows(rows):
    """Readable diagnostics; exported codes and safe unit IDs remain available."""
    statuses={'ok':'已完成','no_matched_ads':'此走期沒有符合廣告','not_started':'尚未開始',
              'missing':'尚未取得完整資料','conflict':'明細需核對'}
    codes={'platform_read_failed':'平台讀取失敗','attribution_unconfirmed':'歸案尚未確認',
           'overlapping_project_attribution':'同一明細命中不同專案','duplicate_daily_units':'同一廣告／素材群組當日明細重複',
           'missing_daily_identity':'缺少必要的廣告辨識欄位'}
    labels={'project_name':'專案','status':'狀態','platform':'平台','query_start':'查詢起日','query_end':'查詢迄日',
            'timezone':'帳號時區','planned_start':'平台廣告開始','planned_end':'平台廣告結束',
            'observed_first_date':'首筆回報日期','observed_last_date':'末筆回報日期',
            'paid_first_date':'首次花費日期','paid_last_date':'最後花費日期','code':'問題原因',
            'date':'日期','campaign_name':'廣告活動','unit_kind':'明細類型','adset_id':'廣告群組 ID',
            'unit_id':'廣告／素材群組 ID','row_count':'同一明細筆數'}
    output=[]
    for row in rows:
        item={}
        for k,title in labels.items():
            if k not in row:continue
            value=row[k]
            if k=='status':value=statuses.get(value,value)
            if k=='code':value=codes.get(value,value)
            if k=='platform':value={'meta':'Meta','google':'Google Ads'}.get(value,value)
            if k=='unit_kind':value={'ad':'廣告','asset_group':'PMAX 素材群組'}.get(value,value)
            item[title]=value
        output.append(item)
    return output


def scope_key(settings,category,keys):
    # Hash only relevant public configuration; no tokens or credentials.
    data=[IDENTITY_VERSION,category,sorted(keys),project_metadata(settings)]
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def collect_category(settings,category,keys,today,fetch):
    groups=project_groups(settings)
    eligible={gid:g for gid,g in groups.items() if project_type(g['group'])==category}
    accounts={a['key']:a for a in settings.get('accounts',[])}
    output=[];issues=[];windows=[];states=[]
    for gid,g in eligible.items():
        plans=[p for p in g['plans'] if p['account_key'] in keys]
        if not plans:continue
        reports=[];failed=False
        by_account={key:[p for p in plans if p['account_key']==key] for key in dict.fromkeys(p['account_key'] for p in plans)}
        for key,ps in by_account.items():
            start=min(p['start'] for p in ps);end=min(max(p['end'] for p in ps),str(today))
            if start>end:continue
            try:
                result=fetch(accounts[key],date.fromisoformat(start),date.fromisoformat(end),gid)
                result={**result,'account_key':key,'rows':[{**r,'account_key':key} for r in result['rows']]}
                reports.append(result)
                windows.append({'project_id':gid,'project_name':g['name'],'account_key':key,'platform':accounts[key]['platform'],
                    'query_start':start,'query_end':end,'timezone':result.get('timezone'),
                    'planned_start':start,'planned_end':max(p['end'] for p in ps),
                    'calendar_dates':sorted({str(d.date()) for p in ps for d in pd.date_range(p['start'],min(p['end'],str(today)))})})
            except AppError:
                issues.append({'project_id':gid,'project_name':g['name'],'code':'platform_read_failed'});failed=True
        if failed:
            states.append({'project_id':gid,'project_name':g['name'],'status':'missing'});continue
        if not reports:
            states.append({'project_id':gid,'project_name':g['name'],'status':'not_started'});continue
        period=(min(p['start'] for p in plans),min(max(p['end'] for p in plans),str(today)))
        raw=report_frame(reports);part,issue=project_slice(raw,plans,period,settings)
        if issue:
            issues.append({'project_id':gid,'project_name':g['name'],'code':'attribution_unconfirmed'})
            states.append({'project_id':gid,'project_name':g['name'],'status':'missing'});continue
        # Audit all configured categories, including excluded openings/special projects.
        conflict=False
        for other,og in groups.items():
            if other==gid:continue
            overlap,problem=project_slice(part,og['plans'],period,settings)
            if problem or not overlap.empty:
                conflict=True;break
        if conflict:
            issues.append({'project_id':gid,'project_name':g['name'],'code':'overlapping_project_attribution'})
            states.append({'project_id':gid,'project_name':g['name'],'status':'conflict'});continue
        part=part.copy()
        identity_issues=daily_identity_issues(part)
        if identity_issues:
            issues.extend({'project_id':gid,'project_name':g['name'],**item} for item in identity_issues)
            states.append({'project_id':gid,'project_name':g['name'],'status':'conflict'});continue
        part['project_id']=gid;part['project_name']=g['name']
        output.extend(part.to_dict('records'))
        states.append({'project_id':gid,'project_name':g['name'],'status':'ok' if not part.empty else 'no_matched_ads'})
        for w in windows:
            if w['project_id']!=gid:continue
            sub=part[part.account_key==w['account_key']];paid=sub[sub.spend>0]
            w.update(observed_first_date=None if sub.empty else str(sub.date.min()),observed_last_date=None if sub.empty else str(sub.date.max()),
                     paid_first_date=None if paid.empty else str(paid.date.min()),paid_last_date=None if paid.empty else str(paid.date.max()))
    return {'category':category,'keys':list(keys),'signature':scope_key(settings,category,keys),'through':str(today),
            'rows':output,'windows':windows,'states':states,'issues':issues,'project_ids':[s['project_id'] for s in states]}


def category_summary(snapshot,platform='all'):
    frame=precision_frame(report_frame([{'rows':snapshot['rows']}]))
    if platform!='all':frame=frame[frame.platform==platform]
    output=[]
    for currency,part in frame.groupby('currency'):
        m=metrics(part);meta=part[part.platform=='meta'];mm=metrics(meta)
        # Dual-platform engagement is explicitly Meta-only, with Meta-only cost.
        m['engagement']=mm['engagement'] if not meta.empty else None
        m['cpe']=mm['cpe'] if not meta.empty else None
        days={}
        for w in snapshot['windows']:
            if platform!='all' and w['platform']!=platform:continue
            if w['project_id'] not in set(part.project_id) or w['account_key'] not in set(part.account_key):continue
            days.setdefault(w['project_id'],set()).update(w['calendar_dates'])
        n=sum(map(len,days.values()))
        meta_days={}
        for w in snapshot['windows']:
            if w['platform']=='meta' and w['project_id'] in set(meta.project_id) and w['account_key'] in set(meta.account_key):
                meta_days.setdefault(w['project_id'],set()).update(w['calendar_dates'])
        daily_engagement=divide(mm['engagement'],sum(map(len,meta_days.values()))) if not meta.empty else None
        output.append({'currency':currency,'platform':platform,'project_count':part.project_id.nunique(),'project_calendar_days':n,
                       'complete':not snapshot['issues'],**m,'daily_engagement':daily_engagement,
                       **{'daily_'+k:divide(m[k],n) for k in ('spend','impressions','clicks','bookings')},
                       'engagement_basis':'Meta only' if platform!='google' else 'N/A'})
    return output


def category_bundle(snapshot,settings,platform='all'):
    frame=precision_frame(report_frame([{'rows':snapshot['rows']}]))
    if platform!='all':frame=frame[frame.platform==platform]
    rows=[]
    if not frame.empty:
        for gid,part in frame.groupby('project_id'):rows.extend(ad_rows(part,gid))
    work=frame.copy();work['activity_type']=[activity_type(r) for r in work.to_dict('records')]
    def grouped(keys):return [] if work.empty else metric_rows(work,keys)
    return bundle({'kind':'category_benchmarks','category':snapshot['category'],'platform':platform,'through':snapshot['through'],
        'read_complete':not snapshot['issues'],'loaded_at':snapshot.get('at'),
        'query_period':'each project/platform planned start through min(planned end,today)',
        'mean_basis':'cost ratios = sum numerator / sum denominator; daily mean includes zero-spend calendar days per project; engagement Meta only',
        'booking_basis':'platform attribution; not unique customers','number_encoding':'raw unrounded; decimal strings preserve precision; null=missing; N/A=not applicable'},
        {'project_settings':project_metadata(settings,snapshot['project_ids']),
         'platform_windows':[{k:v for k,v in w.items() if k!='calendar_dates'} for w in snapshot['windows']],
         'project_status':snapshot['states'],'read_issues':snapshot['issues'],
         'category_summary':category_summary(snapshot,platform),'daily_ads':rows,
         'daily_platform':grouped(('project_id','date','platform')),
         'activity_summary':grouped(('project_id','platform','activity_type')),
         'platform_summary':grouped(('platform',))})


def render_category(settings,fetch):
    import streamlit as st
    from datetime import datetime
    from mori.core import TAIPEI
    from mori.design_system import page_header
    from mori.overview_presenter import kpi,whole_cash,whole
    from mori.overview_workspace import metric_table
    from mori.report_exports import render_downloads
    st.html(page_header('同類專案基準','檔期與開幕分開看，四大效益使用同一套算法。','MORI / BENCHMARKS'))
    a,b=st.columns([3,1],vertical_alignment='bottom')
    category=a.radio('專案類別',CATEGORIES,horizontal=True,key='category_choice')
    keys=[a['key'] for a in settings.get('accounts',[])]
    read=b.button('一鍵讀取同類專案',type='primary',width='stretch',key='category_read')
    members=[g for g in project_groups(settings).values() if project_type(g['group'])==category]
    st.caption('分類沿用「專案預算」設定；各平台依自身完整走期讀取，進行中計至今日；切換平台不重讀 API。')
    with st.expander('這次會納入哪些專案？'):
        st.dataframe(pd.DataFrame([{'專案':g['name'],'分類':project_type(g['group']),'平台計畫':len(g['plans'])} for g in members]),hide_index=True,width='stretch')
    if not members:st.info('此分類尚無專案，請到專案預算設定分類。');return
    if read:
        with st.spinner('依各專案實際平台走期讀取…'):
            snapshot=collect_category(settings,category,keys,datetime.now(TAIPEI).date(),fetch)
        snapshot['at']=datetime.now(TAIPEI).isoformat();st.session_state['category_snapshot']=snapshot
    snap=st.session_state.get('category_snapshot')
    if not snap or snap['signature']!=scope_key(settings,category,keys):
        st.info('按「一鍵讀取同類專案」取得此分類基準；新版會重新建立明細辨識結果。');return
    if snap['issues']:
        st.error('本次分類基準尚未完整；以下專案需核對，成功部分不當成完整平均。')
        for item in diagnostic_rows(snap['issues'])[:5]:
            detail=' · '.join(str(item[k]) for k in ('平台','日期','廣告／素材群組 ID') if item.get(k))
            st.warning(item['專案']+'：'+item['問題原因']+('（'+detail+'）' if detail else ''))
        if len(snap['issues'])>5:st.caption('其餘問題請展開來源清單查看。')
    platform=st.radio('成效範圍',['all','meta','google'],format_func=lambda k:{'all':'雙平台整體','meta':'Meta','google':'Google Ads'}[k],horizontal=True,key='category_platform')
    summary=category_summary(snap,platform)
    st.caption('資料更新 '+snap['at']+'；訂位可能跨平台重複歸因。今日數據尚未完整。')
    for m in summary:
        st.markdown('### '+category+'廣告｜'+m['currency']+' 基準均值')
        st.caption(f"本次成功資料 {m['project_count']} 個專案，合計 {m['project_calendar_days']} 個專案日；{'完整分類基準' if m['complete'] else '僅成功部分，非完整基準'}。")
        fields=[('曝光次數','impressions','cpm','CPM'),('互動次數（僅 Meta）','engagement','cpe','每次互動成本'),('點擊次數','clicks','cpc','CPC'),('訂位組數','bookings','cpa','CPA')]
        if platform=='google':fields=[f for f in fields if f[1]!='engagement']
        cards=[]
        for label,count,cost,hint in fields:
            value=None if not m['complete'] or (platform=='google' and count=='engagement') else m[count]
            price=None if not m['complete'] or (platform=='google' and count=='engagement') else m[cost]
            cards.append(kpi(label,value,hint+' '+whole_cash(price),integer=True))
        st.html('<div class="mori-stat-grid">'+''.join(cards)+'</div>')
        metric_table([{'指標':label,'累計成果':None if platform=='google' and count=='engagement' else m[count],
                       '加權平均成本':None if platform=='google' and count=='engagement' else m[cost],
                       '平均每日成果':m.get('daily_'+count),'口徑':'Meta 花費 ÷ Meta 互動' if count=='engagement' else '全案花費 ÷ 全案成果（CPM × 1000）'} for label,count,cost,hint in fields if not(platform=='google' and count=='engagement')])
    report=category_bundle(snap,settings,platform)
    render_downloads(report,'category_export')
    with st.expander('來源清單、分類明細與算法'):
        metric_table(diagnostic_rows(report['tables']['project_status']));metric_table(diagnostic_rows(report['tables']['platform_windows']))
        metric_table(diagnostic_rows(report['tables']['read_issues']));metric_table(report['tables']['activity_summary'])
        st.caption('四大效益是同一批廣告的四個觀察面向；不是只取同名行銷目標。各類型廣告都可能有曝光、互動、點擊與訂位。缺值保留，Google 互動不適用；觸及不跨日／專案相加。')
