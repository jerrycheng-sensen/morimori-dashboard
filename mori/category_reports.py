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
    from mori.giveaway_metrics import giveaway_summary,project_giveaway_rows,RULE as GIVEAWAY_RULE
    names={gid:g['name'] for gid,g in project_groups(settings).items()}
    return bundle({'kind':'category_benchmarks','category':snapshot['category'],'platform':platform,'through':snapshot['through'],
        'read_complete':not snapshot['issues'],'loaded_at':snapshot.get('at'),'giveaway_rule':GIVEAWAY_RULE,
        'query_period':'each project/platform planned start through min(planned end,today)',
        'mean_basis':'cost ratios = sum numerator / sum denominator; daily mean includes zero-spend calendar days per project; engagement Meta only',
        'booking_basis':'platform attribution; not unique customers','number_encoding':'raw unrounded; decimal strings preserve precision; null=missing; N/A=not applicable'},
        {'project_settings':project_metadata(settings,snapshot['project_ids']),
         'platform_windows':[{k:v for k,v in w.items() if k!='calendar_dates'} for w in snapshot['windows']],
         'project_status':snapshot['states'],'read_issues':snapshot['issues'],
         'category_summary':category_summary(snapshot,platform),'daily_ads':rows,
         'daily_platform':grouped(('project_id','date','platform')),
         'activity_summary':grouped(('project_id','platform','activity_type')),
         'platform_summary':grouped(('platform',)),'giveaway_cpe':giveaway_summary(frame),'project_giveaway_cpe':project_giveaway_rows(frame,names)})


def render_category(settings,fetch):
    import streamlit as st
    from datetime import datetime
    from mori.core import TAIPEI
    from mori.design_system import page_header,empty_state
    from mori.overview_workspace import metric_table
    from mori.report_exports import render_downloads
    from mori.giveaway_metrics import giveaway_summary,project_giveaway_rows
    from mori.giveaway_ui import render_giveaway_panel
    from mori.category_presenter import context_html,project_chips,benefit_cards,project_table,LABELS
    with st.container(key='category_workspace'):
        st.html(page_header('同類專案基準','把相同類型的投放放在一起，找到適合比較的成本。','MORI / BENCHMARKS'))
        with st.container(key='category_controls'):
            a,b=st.columns([4,1],vertical_alignment='bottom')
            category=a.radio('專案類別',CATEGORIES,horizontal=True,key='category_choice')
            read=b.button('更新分類基準',type='primary',width='stretch',key='category_read',icon=':material/refresh:')
            platform=st.radio('成效範圍',['all','meta','google'],format_func=lambda k:{'all':'雙平台整體','meta':'Meta','google':'Google Ads'}[k],horizontal=True,key='category_platform')
        keys=[a['key'] for a in settings.get('accounts',[])]
        members=[g for g in project_groups(settings).values() if project_type(g['group'])==category]
        st.html(project_chips(members))
        if not members:
            st.html(empty_state('此分類尚無專案','請到專案預算設定分類，再回來更新基準。'));return
        if read:
            with st.spinner('依各專案實際平台走期讀取…'):
                snapshot=collect_category(settings,category,keys,datetime.now(TAIPEI).date(),fetch)
            snapshot['at']=datetime.now(TAIPEI).isoformat();st.session_state['category_snapshot']=snapshot
        snap=st.session_state.get('category_snapshot')
        if not snap or snap['signature']!=scope_key(settings,category,keys):
            st.html(empty_state('選好分類，更新一次就能比較','各專案沿用自身走期與歸案規則；切換平台不重讀 API。'));return
        if snap['issues']:
            st.error('本次分類基準尚未完整；成功部分不當成完整平均。')
            for item in diagnostic_rows(snap['issues'])[:5]:
                detail=' · '.join(str(item[k]) for k in ('平台','日期','廣告／素材群組 ID') if item.get(k))
                st.warning(item['專案']+'：'+item['問題原因']+('（'+detail+'）' if detail else ''))
        summary=category_summary(snap,platform)
        frame=precision_frame(report_frame([{'rows':snap['rows']}]))
        names={gid:g['name'] for gid,g in project_groups(settings).items()}
        meta_cpe=giveaway_summary(frame)
        scope='all'
        if platform!='google' and meta_cpe:
            with st.popover('互動對標設定',icon=':material/tune:'):
                scope=st.radio('CPE 比較口徑',['all','without','only'],format_func=LABELS.get,horizontal=True,key='category_cpe_scope')
                st.caption('只切換互動對標；曝光、點擊與訂位維持全案。排除抽獎可用於比較沒有抽獎文的專案。')
        for m in summary:
            stamp=datetime.fromisoformat(snap['at']).astimezone(TAIPEI).strftime('%m/%d %H:%M')
            st.html(context_html(category,m['project_count'],m['project_calendar_days'],stamp,m['complete']))
            if len(summary)>1:st.markdown('#### '+m['currency'])
            cpe=next((r for r in meta_cpe if r['currency']==m['currency'] and r['group']==scope),None)
            st.html(benefit_cards(m,cpe,scope))
        if not summary:st.info('目前沒有符合此平台的已完成資料；請查看來源清單。')
        st.caption('成本採相同範圍的總花費 ÷ 總成果；訂位是平台歸因數，雙平台可能重複。進行中專案計至今日，今日數據尚未完整。')
        if platform!='google':
            render_giveaway_panel(frame,scope,not snap['issues'],key='category_giveaway_panel')
            project_rows=project_giveaway_rows(frame,names)
            if project_rows:
                st.html('<div class="mori-bench-section-head"><h3>各檔 CPE，分開核對</h3><p>依各檔自身投放內容比較</p></div>')
                st.html(project_table(project_rows))
        report=category_bundle(snap,settings,platform)
        report['metadata']['selected_cpe_scope']=scope if platform!='google' else 'N/A'
        render_downloads(report,'category_export','匯出本次基準 CSV／Excel／JSON')
        with st.expander('專案來源、期間與完整明細'):
            metric_table(diagnostic_rows(report['tables']['project_status']));metric_table(diagnostic_rows(report['tables']['platform_windows']))
            metric_table(diagnostic_rows(report['tables']['read_issues']));metric_table(report['tables']['activity_summary'])
            metric_table(report['tables']['giveaway_cpe'])
        with st.expander('四大效益與抽獎 CPE 怎麼算？'):
            st.write('CPM＝花費 ÷ 曝光 × 1,000；CPC＝花費 ÷ 點擊；CPA＝花費 ÷ 訂位；CPE＝Meta 花費 ÷ Meta 互動。')
            st.write('抽獎只依 Meta 廣告名稱是否包含「抽獎」辨識；活動名稱、群組名稱或文案內容都不代替廣告名稱。名稱採 API 讀取時的名稱，無法還原歷史改名前的名稱。')
            st.caption('互動＝心情／按讚＋留言＋分享＋收藏，不含三秒觀看與點擊。不同廣告目標仍可有各種成果；觸及不跨日或專案相加。')
