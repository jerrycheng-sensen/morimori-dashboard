"""Allowlisted, exact-value reports. Never serialize settings, credentials or raw API payloads."""
import csv
import hashlib
import io
import json
import math
import re
from datetime import date, datetime
from decimal import Decimal

import pandas as pd
from mori.overview_data import activity_type, strategy, metrics, project_groups, project_slice
from mori.overview_finance import project_config, financial_summary
from mori.project_matching import conditions
from mori.project_types import project_type
from mori.overview_tables import basic_demand_rows, budget_settings

NA = 'N/A'
# Only aggregate advertising fields can cross the export boundary.
ROW_FIELDS = ('account_key','platform','date','currency','campaign_id','campaign_name','adset_id','adset_name',
              'ad_id','ad_name','asset_group_id','asset_group_name','channel','campaign_objective',
              'spend','spend_raw','conversions','conversion_raw','impressions','clicks','all_clicks',
              'outbound_clicks','landing_views','meta_interactions','meta_interaction_basis',
              'interaction_reactions','interaction_comments','interaction_shares','interaction_saves',
              'video_thruplays','booking_category','current_status')
ECON_FIELDS = ('ticket','party_size','cancel_rate','margin','margin_basis','margin_source','meta_fee','google_fee','vat')


def text(value):
    value=str(value)
    value=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[REDACTED]', value)
    value=re.sub(r'(?i)(?:bearer\s+\S+|(?:access[_ -]?token|refresh[_ -]?token|api[_ -]?key|client[_ -]?secret|line[_ -]?token|password)\s*[:=]\s*\S+)', '[REDACTED]', value)
    value=re.sub(r'(?:EAA[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9_]{15,}|github_pat_[A-Za-z0-9_]+|1//[A-Za-z0-9_-]{15,})', '[REDACTED]', value)
    value=re.sub(r'(?<!\d)(?:\+?886[ -]?9\d{2}[ -]?\d{3}[ -]?\d{3}|09\d{2}[ -]?\d{3}[ -]?\d{3})(?!\d)', '[REDACTED]', value)
    return value


def exact(value):
    if value is None:return None
    if isinstance(value,dict):return {text(k):exact(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [exact(v) for v in value]
    if isinstance(value,(date,datetime)):return value.isoformat()
    if isinstance(value,Decimal):return str(value) if value.is_finite() else None
    if isinstance(value,float) and not math.isfinite(value):return None
    if isinstance(value,str):return text(value)
    if hasattr(value,'item'):return exact(value.item())
    if isinstance(value,(int,float,bool)):return value
    return None


def economics(settings,gid):
    cfg=project_config(settings,gid)
    return {**{k:cfg[k] for k in ECON_FIELDS},'simple_monthly_average':cfg['margin_source']=='monthly',
            'monthly_margins':{k:v for k,v in cfg['monthly_margins'].items() if re.fullmatch(r'\d{4}-\d{2}',k)},
            'meta_tax_rate':cfg['vat'],'google_tax_rate':cfg['vat'],
            'profit_formula':'revenue * margin' if cfg['margin_basis']=='after_ads' else 'revenue * margin - full_cost' if cfg['margin_basis']=='before_ads' else 'unconfirmed'}


def project_metadata(settings,gids=None):
    accounts={a['key']:a for a in settings.get('accounts',[])}
    output=[]
    for gid,g in project_groups(settings).items():
        if gids is not None and gid not in gids:continue
        for p in g['plans']:
            a=accounts.get(p['account_key'],{})
            output.append({'project_id':gid,'project_name':g['name'],'category':project_type(g['group']),
                'plan_id':p['id'],'plan_name':p['name'],'account_key':p['account_key'],'platform':a.get('platform'),
                'planned_start':p['start'],'planned_end':p['end'],
                'flight_start':p.get('flight_start'),'flight_end':p.get('flight_end'),
                'observation_end':p.get('report_end'),'observation_mode':p.get('reporting_mode','fixed'),
                'match_mode':p.get('match_mode','all'),
                'conditions':[{'field':r['field'],'text':r['text']} for r in conditions(p)],
                'assigned_units':[{k:u.get(k) for k in ('kind','id','campaign_id','adset_id')} for u in p.get('assigned_units',[])],
                **economics(settings,gid)})
    return output


def ad_rows(frame,gid=None):
    output=[]
    for row in frame.to_dict('records'):
        safe={key:row.get(key) for key in ROW_FIELDS}
        from mori.giveaway_metrics import giveaway_status
        safe.update({'project_id':gid,'activity_type':activity_type(row),'strategy':strategy(row),'giveaway_group':giveaway_status(row)})
        from mori.region_reports import region_for
        safe['region'] = region_for(row)
        if row.get('spend_raw') is not None and pd.notna(row['spend_raw']):safe['spend']=row['spend_raw']
        if row.get('conversion_raw') is not None and pd.notna(row['conversion_raw']):safe['conversions']=row['conversion_raw']
        if row.get('platform')!='meta':
            for key in ('meta_interactions','meta_interaction_basis','interaction_reactions','interaction_comments','interaction_shares','interaction_saves','all_clicks','outbound_clicks','landing_views','video_thruplays'):
                safe[key]=NA
        output.append(safe)
    return output


def precision_frame(frame):
    frame=frame.copy()
    if 'conversion_raw' in frame:
        from mori.overview_tables import numeric
        frame['conversions']=[numeric(raw) if numeric(raw) is not None else value for raw,value in zip(frame.conversion_raw,frame.conversions)]
    return frame


def metric_rows(frame,keys=(),*,reports=None,period=None):
    frame=precision_frame(frame)
    output=[]
    groupby=list(keys)+['currency']
    for group,part in frame.groupby(groupby,dropna=False):
        group=group if isinstance(group,tuple) else (group,)
        prefix=dict(zip(groupby,group));m=metrics(part,reports=reports,period=period)
        if set(part.platform)=={'google'}:
            for field in ('engagement','cpe','landing','landing_cost','outbound_clicks','outbound_ctr','landing_rate','all_clicks','all_cpc','outbound_cpc'):m[field]=NA
        output.append({**prefix,**m})
    return output


def overview_bundle(frame,settings,selected,period,view,cash=False):
    frame=precision_frame(frame)
    gids=[selected] if selected!='all' else list(project_groups(settings,view.get('keys')))
    meta=project_metadata(settings,gids)
    windows=[]
    for p in meta:
        part=frame[(frame.account_key==p['account_key'])]
        # Actual recorded bounds belong to the attributed project, not the whole account.
        group=project_groups(settings)[p['project_id']]
        plan=next(plan for plan in group['plans'] if plan['id']==p['plan_id'])
        part,issue=project_slice(part,[plan],period,settings)
        windows.append({k:p[k] for k in ('project_id','plan_id','platform','planned_start','planned_end') } |
            {'query_start':str(period[0]),'query_end':str(period[1]),'observed_first_date':None if issue or part.empty else str(part.date.min()),
             'observed_last_date':None if issue or part.empty else str(part.date.max()),
             'paid_first_date':None if issue or part[part.spend>0].empty else str(part[part.spend>0].date.min()),
             'paid_last_date':None if issue or part[part.spend>0].empty else str(part[part.spend>0].date.max())})
    work=frame.copy();work['activity_type']=[activity_type(r) for r in work.to_dict('records')]
    fin=financial_summary(frame,settings,selected,period,reports=view.get('reports',[]))
    from mori.giveaway_metrics import giveaway_summary,RULE as GIVEAWAY_RULE
    records=ad_rows(frame,selected if selected!='all' else None)
    from mori.meta_spend_audit import reconcile
    meta_spend_audit, meta_spend_audit_ads = reconcile(frame, view.get('reports', []), period)
    from mori.observation import summary as observation_summary
    observation = observation_summary(settings,selected,view)
    share_rows=[]
    for report in view.get('reports',[]):
        for key in ('search_metrics','share_period_metrics'):
            for item in report.get(key,[]):
                if item.get('campaign_id') is None:continue
                part=frame[(frame.account_key==report.get('account_key')) & (frame.campaign_id.astype(str)==str(item['campaign_id']))]
                if part.empty:continue
                allowed=('campaign_id','date','since','until','searchImpressionShare','searchBudgetLostImpressionShare','searchRankLostImpressionShare')
                share_rows.append({'account_key':report.get('account_key'),'scope':key,**{k:item.get(k) for k in allowed},
                                   'scope_basis':'campaign total, not allocated to individual matching assets',
                                   'searchBudgetLostImpressionShare':NA if set(part.channel)=={'PERFORMANCE_MAX'} else item.get('searchBudgetLostImpressionShare')})
    return bundle({'kind':'overview','project_id':selected,'project_name':next((p['project_name'] for p in meta),'全部帳號成效') if selected!='all' else '全部帳號成效',
        'query_start':str(period[0]),'query_end':str(period[1]),'loaded_at':view.get('at'),
        'source_period':view.get('source_period'),'source_batch':view.get('source_batch'),
        'booking_source_basis':view.get('booking_source_basis','legacy_independent_window'),
        'detail_cash_mode':cash,'read_complete':not bool(view.get('errors')),
        'money_basis':'metrics are backend spend; full_cost includes fees and tax; rates are fractions',
        'booking_basis':'platform attribution, NOT deduplicated customers',
        'number_encoding':'raw unrounded values; Decimal and API raw numerics are exact decimal strings; null=missing; N/A=not applicable',
        'interaction_basis':'Meta reactions + comments + shares + saves; Google N/A','giveaway_rule':GIVEAWAY_RULE,
        'meta_spend_basis':'period summaries use verified Meta all_days; unverified period costs are null; daily tables retain raw daily API'},
        {'project_settings':meta,'platform_windows':windows,'daily_ads':records,'attribution_observation':observation,
         'meta_spend_audit':meta_spend_audit,'meta_spend_audit_ads':meta_spend_audit_ads,
         'daily_platform':metric_rows(work,('date','platform')),'activity_summary':metric_rows(work,('platform','activity_type'),reports=view.get('reports',[]),period=period),
         'platform_summary':metric_rows(work,('platform',),reports=view.get('reports',[]),period=period), 'combined_summary':metric_rows(work,reports=view.get('reports',[]),period=period),
         'finance_daily':fin['rows'],'finance_period':fin['period_rows'],'google_search_shares':share_rows,'giveaway_cpe':giveaway_summary(frame,reports=view.get('reports',[]),period=period),
         'effective_economics':[{'project_id':gid,**economics(settings,gid)} for gid in fin['configs']],
         'basic_demand':basic_demand_rows(frame,period,reports=view.get('reports',[])),
         'current_budget_settings':budget_settings(frame,view.get('reports',[]))})


def bundle(metadata,tables):
    return exact({'schema_version':1,'metadata':metadata,'tables':tables})


def budget_bundle(settings,view,through):
    from mori.budget_ledger import balance
    meta=project_metadata(settings);results=(view or {}).get('results',{});rows=[]
    for p in meta:
        r=results.get(p['plan_id']);known=r is not None and not r.get('error') and not r.get('not_started')
        b=balance(settings,p['plan_id'],through)
        spend=(r.get('spend_raw',r.get('spend')) if known else None)
        rows.append({**{k:p[k] for k in ('project_id','project_name','category','plan_id','plan_name','platform','planned_start','planned_end')},
            'original_budget':b['original'],'adjusted_budget':b['adjusted'],'spend':spend,'currency':r.get('currency') if r else None,
            'spend_since':r.get('since') if r else None,'spend_until':r.get('until') if r else None,
            'status':'not_started' if r and r.get('not_started') else 'ok' if known else 'missing',
            'remaining':None if spend is None else Decimal(str(b['adjusted']))-Decimal(str(spend))})
    return bundle({'kind':'project_budgets','through':str(through),'loaded_at':(view or {}).get('at'),
                   'scope':'all configured projects, independent of navigation filters','money_basis':'backend spend, no added fees or tax'},
                  {'project_budgets':rows,'project_settings':meta,
                   'project_catalog':[{k:g.get(k) for k in ('id','name','category','start','end','status')} for g in settings.get('project_groups',[])]})


def csv_bytes(report):
    # One standards-compliant long CSV includes EVERY table and all metadata.
    stream=io.StringIO(newline='');writer=csv.writer(stream)
    writer.writerow(['table','row','field','value','value_status'])
    for name,rows in {'metadata':[report['metadata']],**report['tables']}.items():
        for i,row in enumerate(rows):
            for field,value in row.items():
                status='missing' if value is None else 'not_applicable' if value==NA else 'value'
                value=json.dumps(value,ensure_ascii=False) if isinstance(value,(dict,list)) else '' if value is None else str(value)
                if value.lstrip().startswith(('=','+','-','@')) and not re.fullmatch(r'-?\d+(\.\d+)?([eE][+-]?\d+)?',value):value="'"+value
                writer.writerow([name,i,field,value,status])
    return stream.getvalue().encode('utf-8-sig')


def xlsx_bytes(report):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    book=Workbook();book.remove(book.active)
    for name,rows in {'metadata':[report['metadata']],**report['tables']}.items():
        sheet=book.create_sheet(name[:31]);fields=list(dict.fromkeys(k for r in rows for k in r))
        sheet.append(fields)
        for row in rows:
            sheet.append([None]*len(fields))
            for col,key in enumerate(fields,1):
                value=row.get(key)
                if isinstance(value,(dict,list)):value=json.dumps(value,ensure_ascii=False)
                # Exact text prevents Excel's 15 significant digit coercion; no formula cells.
                if value is not None:
                    cell=sheet.cell(sheet.max_row,col)
                    cell.value=ILLEGAL_CHARACTERS_RE.sub('',str(value));cell.data_type='s'
        sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
    stream=io.BytesIO();book.save(stream);return stream.getvalue()


def json_bytes(report):return json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8')


def render_lazy_downloads(factory, source, key='overview_export', title='匯出完整資料', inline=False):
    """Build expensive complete reports only on demand, inside an isolated fragment."""
    import streamlit as st
    from contextlib import nullcontext

    @st.fragment
    def controls():
        with nullcontext() if inline else st.popover(title, icon=':material/download:', width='stretch'):
            cache_key = key+'_prepared'
            cached = st.session_state.get(cache_key)
            if cached and cached[0] != source:
                st.session_state.pop(cache_key, None)
                st.session_state.pop(key+'_cache', None)
                cached = None
            st.caption('瀏覽頁面不預先產生匯出檔；按下準備後，再選格式下載。不會重新查詢廣告 API。')
            if st.button('準備下載檔案', key=key+'_prepare', width='stretch'):
                try:
                    with st.spinner('正在整理完整報表…'):
                        report = factory()
                    cached = (source, report)
                    st.session_state[cache_key] = cached
                except Exception:
                    st.session_state.pop(cache_key, None)
                    st.session_state.pop(key+'_cache', None)
                    cached = None
                    st.error('報表未能產生；資料仍保留，請重試。未提供舊檔或不完整檔案。')
            if cached:
                render_downloads(cached[1], key=key, inline=True)
    controls()


class DeferredExport:
    """Per-scope immutable factory; the download thread never touches Streamlit."""
    def __init__(self, factory):
        from threading import RLock
        self.factory, self.report, self.files, self.lock = factory, None, {}, RLock()

    def data(self, kind):
        with self.lock:
            if kind in self.files:
                return self.files[kind]
            try:
                if self.report is None:
                    self.report = self.factory()
                result = {'CSV':csv_bytes, 'Excel':xlsx_bytes, 'JSON':json_bytes}[kind](self.report)
                self.files[kind] = result
                return result
            except Exception:
                raise RuntimeError('下載檔案產生失敗，請重試；未提供舊資料。') from None


def render_direct_downloads(factory, source, key='overview_export', title='下載完整報表', inline=False, cache_key=None):
    import streamlit as st
    from contextlib import nullcontext
    from functools import partial
    slot=(cache_key or key)+'_deferred'
    cached=st.session_state.get(slot)
    if not cached or cached[0]!=source:
        cached=(source,DeferredExport(factory))
        st.session_state[slot]=cached
    with nullcontext() if inline else st.popover(title,icon=':material/download:',width='stretch'):
        st.caption('直接選擇格式下載；首次產檔在背景執行，不重查 API、不重跑整頁。同一份資料再次下載會重用檔案。')
        for kind,ext,mime in [('CSV','csv','text/csv'),('Excel','xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),('JSON','json','application/json')]:
            st.download_button('下載 '+kind,data=partial(cached[1].data,kind),file_name='mori-'+(cache_key or key)+'.'+ext,
                mime=mime,key=key+'_'+ext,on_click='ignore',width='stretch')


def render_downloads(report,key='overview_export',title='匯出完整資料',inline=False):
    import streamlit as st
    from contextlib import nullcontext
    with nullcontext() if inline else st.popover(title,icon=':material/download:',width='stretch'):
        st.caption('含專案規則、期間、經濟假設及未四捨五入明細。CSV 為長表；Excel 精確值以文字儲存。N/A＝不適用，空值＝未取得。')
        kind=st.radio('檔案格式',['Excel .xlsx','CSV','JSON'],horizontal=True,key=key+'_format')
        # Lazy generation; source digest covers every setting, no stale finance exports.
        digest=hashlib.sha256(json_bytes(report)).hexdigest()
        cache_key=key+'_cache';cached=st.session_state.get(cache_key)
        if not cached or cached[0]!=(digest,kind):
            data=xlsx_bytes(report) if kind=='Excel .xlsx' else csv_bytes(report) if kind=='CSV' else json_bytes(report)
            st.session_state[cache_key]=((digest,kind),data)
        ext,mime=('xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet') if kind=='Excel .xlsx' else ('csv','text/csv') if kind=='CSV' else ('json','application/json')
        st.download_button('下載 '+kind,st.session_state[cache_key][1],f'mori-{key}.{ext}',mime,key=key+'_download',on_click='ignore',width='stretch')
