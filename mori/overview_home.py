"""Overview .67: outcome first, visual comparison, details on demand."""
from datetime import datetime
from decimal import Decimal
from html import escape
import io

import pandas as pd
import streamlit as st

from mori.core import TAIPEI
from mori.overview_data import (metrics, divide, known_sum, activity_type, strategy,
    project_groups, project_slice, adjusted_budget, ownership_audit, reach_for)
from mori.overview_tables import basic_demand_rows, performance_rows, campaign_shares, budget_settings, numeric, result_metric
from mori.overview_presenter import kpi, allocation, platform_card, effect_card, basic_card, number, money
from mori.money_display import money_text


def trend_chart(frame, cfg, cash, suffix=''):
    from mori.dashboard import chart_spec
    choices = {'spend': '花費', 'bookings': '訂位', 'cpa': 'CPA', 'impressions': '曝光',
               'clicks': '點擊', 'cpc': 'CPC', 'ctr': 'CTR', 'cpm': 'CPM',
               'landing': 'Meta 頁面瀏覽', 'engagement': 'Meta 貼文互動'}
    columns = st.columns([2, 1], vertical_alignment='center')
    columns[0].markdown('### 投放成效趨勢')
    field = columns[1].selectbox('趨勢指標', list(choices), format_func=choices.get, key='overview_trend_metric'+suffix, label_visibility='collapsed')
    values = []
    for (platform, day), part in frame.groupby(['platform', 'date']):
        value = metrics(part, cash, cfg)[field]
        values.append({'date': day, 'value': float(value) if value is not None else None,
                       '平台': 'Meta' if platform == 'meta' else 'Google Ads'})
    spec = chart_spec(choices[field], '#17421E', field in ('spend', 'cpa', 'cpc', 'cpm'))
    spec['height'] = 220
    spec['encoding']['y']['stack'] = None
    spec['encoding']['color'] = {'field': '平台', 'scale': {'domain': ['Meta', 'Google Ads'],
        'range': ['#17421E', '#af8f59']}, 'legend': {'title': None, 'orient': 'bottom', 'labelFontSize': 14}}
    if field == 'ctr':
        spec['encoding']['y']['axis']['format'] = '.1%'
        spec['encoding']['tooltip'][1]['format'] = '.2%'
    for layer in spec['layer']:
        layer['mark'].pop('color', None)
    st.vega_lite_chart(pd.DataFrame(values), spec, width='stretch')


def render_effects(frame, platform, reports, period, cash, cfg):
    part = frame[frame.platform == platform].copy()
    if part.empty:
        return
    types = ['曝光', '流量', '互動', '轉換'] if platform == 'meta' else ['搜尋', 'PMAX']
    part['_type'] = [activity_type(r) for r in part.to_dict('records')]
    unknown = sorted(set(part['_type']) - set(types))
    total = metrics(part, cash, cfg)['spend']
    cards = []
    for kind in types + unknown:
        scope = part[part['_type'] == kind]
        if scope.empty:
            cards.append(effect_card(kind, '', None, None, None, '', '', empty=True))
            continue
        m = metrics(scope, cash, cfg)
        if platform == 'meta':
            reach = reach_for(scope, reports, period)
            label, value, cost = result_metric(scope, m, reach)
        else:
            label, value, cost = '預約類別訂位', m['bookings'], m['cpa']
        first = 'CPA ' + money_text(cost, 'google') if kind in ('轉換', '搜尋', 'PMAX') else '每次成本 ' + money_text(cost, 'google')
        second = '投入 ' + money_text(m['spend'], platform)
        cards.append(effect_card(kind, label, value, m['spend'], divide(m['spend'] * 100, total), first, second))
    st.html('<div class="mori-effects-grid '+('two' if platform=='google' else '')+'">'+''.join(cards)+'</div>')


def render_diagnostics(view, frame, groups, names, relevant, warnings, cfg, cash):
    audit = ownership_audit(frame, groups, view['period'])
    with st.expander('資料狀態與計算口徑' + (' · '+str(len(warnings))+' 項待補' if warnings else '')):
        for warning in warnings:
            st.warning(warning)
        for issue in audit['issues']:
            st.warning(issue)
        if audit['conflicts']:
            st.warning('有 '+str(len(audit['conflicts']))+' 筆廣告／日符合多個專案；帳號總計只計一次，請核對歸案。')
        st.write('未歸入專案 '+str(len(audit['unassigned']))+' 筆廣告／日；跨專案重疊 '+str(len(audit['conflicts']))+' 筆。')
        st.caption('Meta 與 Google 訂位分別歸因，可能重複；不能直接當成去重訂位或實際營收。Google 僅計預約類別，不混入路線、來電、門市造訪。')
        st.caption('觸及以同範圍整段資料為準；不相加每日人數。預算是目前設定，花費是查詢期間實績。')
        st.caption('費用口徑：'+('含服務費與稅' if cash else '後台花費，未加服務費及稅')+'。')
        for key in sorted(relevant):
            st.write(names.get(key, key))
        for report in view['reports']:
            st.caption(str(report.get('account_name', report.get('account_key', ''))) + ' · 時區 '+str(report.get('timezone', '未取得')))


def render_workspace(view, keys, period, settings, names, account_by_key):
    from mori.dashboard import report_frame
    from mori.overview_workspace import render_detail, metric_table, project_table
    if not view:
        st.html('<div class="mori-overview-welcome"><span class="mori-panel-kicker">YOUR CAMPAIGN, AT A GLANCE</span>'
            '<h2>選好專案，立即掌握成效。</h2><p>整體投入、雙平台訂位與廣告配置，集中在同一頁。</p></div>')
        return
    for error in dict.fromkeys(view.get('errors', [])):
        st.error(error)
    frame = report_frame(view['reports'])
    if frame.empty:
        st.info('目前沒有可顯示的廣告資料。讀取失敗不會當成零。')
        return
    stale = (tuple(map(str, period)) != view['period'] or keys != view['keys'] or
             st.session_state.get('overview_query_project', view.get('project_id', 'all')) != view.get('project_id', 'all'))
    if stale:
        st.warning('查詢條件已變更；下方仍是上次資料，請按「讀取數據」更新。')
    groups = project_groups(settings, view['keys'])
    if st.session_state.get('overview_focus_snapshot') != view['at']:
        st.session_state.overview_local_project = view.get('project_id', 'all')
        st.session_state.overview_focus_snapshot = view['at']
    pending = st.session_state.pop('overview_pending_focus', None)
    if pending in groups:
        st.session_state.overview_local_project = pending
    options = ['all', *groups]
    if st.session_state.get('overview_local_project') not in options:
        st.session_state.overview_local_project = 'all'
    # Local filtering is available without a second prominent project toolbar.
    selected = st.session_state.overview_local_project
    if (view.get('project_id','all')=='all' and groups) or not st.session_state.get('overview_query_has_cash'):
        with st.popover('本次資料篩選', icon=':material/filter_list:', width='content'):
            selected = st.selectbox('在本次資料內切換專案', options, format_func=lambda k: '全部帳號資料' if k=='all' else groups[k]['name'], key='overview_local_project')
            if not st.session_state.get('overview_query_has_cash'):
                st.toggle('含服務費與稅',value=False,key='overview_cash')
            st.caption('此處只篩選已讀取資料，不重新連線。')
    group = groups.get(selected)
    shown, issue = project_slice(frame, group['plans'], view['period'], settings) if group else (frame, '')
    if issue:
        st.error(issue)
        return
    if shown.empty:
        st.info('此專案在查詢期間沒有符合的廣告。')
        return
    relevant = {p['account_key'] for p in group['plans']} if group else set(view['keys'])
    loaded = set(view.get('loaded_keys', []))
    incomplete = bool(relevant-loaded)
    cash = st.session_state.get('overview_cash', False)
    cfg = settings.get('festival_model', {}).get('economics')
    warnings = list(dict.fromkeys(str(w) for report in view['reports']
                    for w in report.get('overview_warnings', [])+report.get('warnings', [])))
    updated = datetime.fromisoformat(view['at']).astimezone(TAIPEI).strftime('%m/%d %H:%M')
    title = group['name'] if group else '全部帳號成效'
    status = '部分輔助指標待補 · 詳見頁尾' if warnings else '資料已載入'
    st.html('<div class="mori-overview-context"><strong>'+escape(title)+'</strong><span><i class="'+('pending' if warnings else '')+'"></i>'
        +escape(status)+' · 更新 '+escape(updated)+'</span></div>')
    if incomplete:
        st.error('部分帳號尚未完整讀取，整體投入暫不顯示。已成功的平台仍可查看。')
    # No cross-currency totals, including allocation and daily averages.
    for currency, values in shown.groupby('currency'):
        if shown.currency.nunique()>1:
            st.subheader(currency)
        m = metrics(values, cash, cfg)
        data = {p: metrics(values[values.platform==p], cash, cfg) for p in ('meta','google')}
        missing = {p: values[values.platform==p].empty or bool({k for k in relevant if account_by_key[k]['platform']==p}-loaded) for p in data}
        raw = metrics(values)['spend']
        budget = None
        complete_period = False
        if group and shown.currency.nunique()==1:
            plans = [p for p in group['plans'] if p['account_key'] in relevant]
            budget = adjusted_budget(plans, settings, datetime.now(TAIPEI).date().isoformat())
            complete_period = view['period'][0] <= min(p['start'] for p in plans) and view['period'][1] >= max(p['end'] for p in plans)
        def series(platform=None,field='spend'):
            part = values if platform is None else values[values.platform==platform]
            return [metrics(rows, cash, cfg)[field] for _,rows in part.groupby('date')]
        cards = [kpi('廣告總投入', None if incomplete else m['spend'], '含費用及稅' if cash else '後台花費 · 未稅', monetary=True, focus=True, trend=series()),
                 kpi('Meta 訂位', None if missing['meta'] else data['meta']['bookings'], '每筆訂位 CPA '+money_text(None if missing['meta'] else data['meta']['cpa'],'google'), trend=series('meta','bookings')),
                 kpi('Google Ads 訂位', None if missing['google'] else data['google']['bookings'], '每筆訂位 CPA '+money_text(None if missing['google'] else data['google']['cpa'],'google'), trend=series('google','bookings'))]
        if budget and budget>0:
            cards.append(kpi('整檔預算進度' if complete_period else '查詢花費占預算', None if incomplete else divide(raw*100,budget), '以未稅花費核對核准預算', suffix='%'))
        else:
            cards.append(kpi('廣告曝光次數', None if incomplete else m['impressions'], '曝光次數合計 · 非不重複人數'))
        st.html('<div class="mori-stat-grid">'+''.join(cards)+'</div>')
        left,right = st.columns([2.1,1],gap='medium')
        with left, st.container(key='overview_visual_trend_'+str(currency)):
            trend_chart(values, cfg, cash, '_'+str(currency) if shown.currency.nunique()>1 else '')
        with right:
            st.html(allocation(None if missing['meta'] else data['meta']['spend'], None if missing['google'] else data['google']['spend'],
                               budget=budget, spend=raw if not incomplete else None, period_complete=complete_period))
    st.caption('訂位為各平台回報，兩平台可能重複歸因。')
    # One persistent navigation, and one detail disclosure per platform.
    st.markdown('## 平台成效')
    platform = st.radio('查看平台', ['all','meta','google'], format_func=lambda p: {'all':'雙平台','meta':'Meta','google':'Google Ads'}[p],
                         horizontal=True,key='overview_platform',label_visibility='collapsed')
    for currency, values in shown.groupby('currency'):
        if shown.currency.nunique()>1:
            st.subheader(currency)
        total = metrics(values,cash,cfg)['spend']
        summaries=[]
        for p,label in [('meta','Meta'),('google','Google Ads')]:
            if platform!='all' and platform!=p:
                continue
            part=values[values.platform==p]
            if part.empty or {k for k in relevant if account_by_key[k]['platform']==p}-loaded:
                continue
            m=metrics(part,cash,cfg)
            summaries.append(platform_card(label,p,m,divide(m['spend']*100,total)))
        st.html('<div class="mori-platform-grid">'+''.join(summaries)+'</div>')
        for p,label in [('meta','Meta'),('google','Google Ads')]:
            if platform!='all' and platform!=p:
                continue
            part=values[values.platform==p]
            if part.empty or {k for k in relevant if account_by_key[k]['platform']==p}-loaded:
                continue
            st.markdown('### '+('Meta · 四大核心效益' if p=='meta' else 'Google · 搜尋與 PMAX'))
            render_effects(values,p,view['reports'],view['period'],cash,cfg)
            with st.expander(label+' 完整指標與廣告明細'):
                scope_key = p + ('_'+str(currency) if shown.currency.nunique()>1 else '')
                types=sorted({activity_type(r) for r in part.to_dict('records')})
                chosen=st.radio(label+' 深入查看',['全部',*types],horizontal=True,key='overview_type_'+scope_key)
                detail=part if chosen=='全部' else part.loc[[activity_type(r)==chosen for r in part.to_dict('records')]]
                purposes=sorted({strategy(r) for r in detail.to_dict('records')})
                purpose=st.selectbox('投放用途',['全部',*purposes],key='overview_strategy_'+scope_key)
                if purpose!='全部':
                    detail=detail.loc[[strategy(r)==purpose for r in detail.to_dict('records')]]
                if p=='google':
                    st.markdown('**整段搜尋曝光占比**')
                    metric_table(campaign_shares(detail,view['reports'],view['period']))
                    with st.expander('每日搜尋曝光占比'):
                        metric_table(campaign_shares(detail,view['reports']))
                    st.caption('PMAX 預算流失占比不適用。部分廣告／素材群組不借用整個活動的占比。')
                render_detail(detail,cash,cfg,scope_key,view['reports'],view['period'])
    st.markdown('## 基本需求承接')
    basis_period=view['period']
    if group:
        basis_period=(max(basis_period[0],min(p['start'] for p in group['plans'])),min(basis_period[1],max(p['end'] for p in group['plans'])))
    basis_period=(basis_period[0],min(basis_period[1],datetime.fromisoformat(view['at']).astimezone(TAIPEI).date().isoformat()))
    observed=basic_demand_rows(shown,basis_period,cash,cfg)
    if not incomplete:
        for currency,values in shown.groupby('currency'):
            rows=basic_demand_rows(values,basis_period,cash,cfg)
            if shown.currency.nunique()>1: st.subheader(currency)
            st.html('<div class="mori-basic-grid">'+''.join(basic_card(row) for row in rows)+'</div>')
        st.caption('既有需求的投放實績；每日平均含未投放日，這不是預算上限預測。')
        with st.expander('基本需求計算明細'):
            metric_table(observed)
            st.caption('觀測期間：'+' — '.join(basis_period)+'。未辨識到廣告不代表沒有需求。')
    else:
        st.info('帳號資料完整後才列基本需求承接實績。')
    if view.get('comparison'):
        with st.expander('與前期比較'):
            if view.get('previous_errors'):
                st.warning('前期資料未完整，暫停比較。')
            else:
                before=report_frame(view.get('previous_reports',[]))
                if group: before,_=project_slice(before,group['plans'],view['previous_period'],settings)
                from mori.dashboard import metric_delta
                comparisons=[]
                for (p,cur),values in shown.groupby(['platform','currency']):
                    old=before[(before.platform==p)&(before.currency==cur)]
                    new,previous=metrics(values,cash,cfg),metrics(old,cash,cfg)
                    comparisons.append({'平台':'Meta' if p=='meta' else 'Google Ads','幣別':cur,
                        **{label: '無可比較資料' if old.empty else metric_delta(new[key],previous[key],key=='cpa')[0]
                           for key,label in [('spend','花費變化'),('bookings','訂位變化'),('cpa','CPA 變化')]}})
                metric_table(comparisons)
    with st.expander('專案與預算明細'):
        if group:
            st.caption('廣告走期：'+min(p['start'] for p in group['plans'])+' — '+max(p['end'] for p in group['plans']))
            if st.button('查看專案預算與認列規則',key='overview_open_budget'):
                st.session_state.overview_budget_target=('group:'+selected) if not selected.startswith('plan:') else selected[5:]
                st.rerun(scope='app')
        else:
            project_table(frame,groups,view,loaded,settings,cash,cfg)
    render_diagnostics(view,frame,groups,names,relevant,warnings,cfg,cash)
    with st.expander('下載報表'):
        output=shown.drop(columns=[c for c in shown if any(isinstance(v,(dict,list)) for v in shown[c])],errors='ignore').copy()
        st.download_button('下載每日明細 CSV',output.to_csv(index=False).encode('utf-8-sig'),'mori-ad-daily.csv','text/csv',on_click='ignore')
        export_key=(view['at'],selected,platform,cash)
        cached=st.session_state.get('overview_excel_export')
        if cached is None or cached[0]!=export_key:
            buffer=io.BytesIO()
            with pd.ExcelWriter(buffer,engine='openpyxl') as writer:
                output.to_excel(writer,index=False,sheet_name='每日廣告明細')
                pd.DataFrame(performance_rows(shown,view['reports'],view['period'],cash,cfg)).to_excel(writer,index=False,sheet_name='活動完整指標')
                pd.DataFrame(observed).to_excel(writer,index=False,sheet_name='基本需求承接實績')
                pd.DataFrame(budget_settings(shown,view['reports'])).to_excel(writer,index=False,sheet_name='目前預算設定')
                pd.DataFrame(campaign_shares(shown,view['reports'],view['period'])).to_excel(writer,index=False,sheet_name='整段搜尋曝光占比')
                pd.DataFrame([{'專案':title,'開始':view['period'][0],'結束':view['period'][1],
                    '花費口徑':'含費用及稅' if cash else '後台未稅','訂位口徑':'平台回報，未去重'}]).to_excel(writer,index=False,sheet_name='查詢口徑')
            cached=(export_key,buffer.getvalue());st.session_state.overview_excel_export=cached
        st.download_button('下載 Excel 報表',cached[1],'mori-ad-report.xlsx',on_click='ignore')
