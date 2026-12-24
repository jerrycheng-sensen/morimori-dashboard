from mori.chart_exports import render_chart
"""Overview .68: outcome first, visual comparison, details on demand."""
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
from mori.overview_presenter import kpi, allocation, compositions, platform_card, effect_card, basic_card, number, money, outcome_card, whole, whole_cash
from mori.money_display import money_text


def trend_chart(frame,cfg,cash,suffix='',finance=None,benchmarks=None,settings=None,reports=None,period=None):
    from copy import deepcopy
    from mori.dashboard import chart_spec
    from mori.overview_benchmarks import benchmark_values
    from mori.overview_loading import daily_reach_for
    choices={'overview':'花費與訂位 · 同時看','spend':'廣告花費','bookings':'廣告訂位','revenue':'預估營收','profit':'預估淨利',
             'cpa':'CPA','impressions':'曝光','clicks':'點擊','cpc':'CPC','ctr':'CTR','cpm':'CPM',
             'landing':'Meta 頁面瀏覽','engagement':'Meta 互動次數','cpe':'Meta 每次互動成本','outbound_clicks':'Meta 連外點擊','outbound_ctr':'Meta 連外 CTR','outbound_cpc':'Meta 連外 CPC','all_clicks':'Meta 所有點擊','all_cpc':'Meta 所有 CPC','video':'Meta 影片 ThruPlay','reach':'Meta 每日觸及','frequency':'Meta 每日頻率'}
    daily_reach=daily_reach_for(frame[frame.platform=='meta'],reports or [],period) if period else None
    with st.container(key='overview_trend_panel'+suffix):
        columns=st.columns([2,1],vertical_alignment='center')
        columns[0].markdown('### 投放成效趨勢')
        selected=columns[1].selectbox('趨勢指標',list(choices),format_func=choices.get,key='overview_trend_metric'+suffix,label_visibility='collapsed')
        fields=['spend','bookings'] if selected=='overview' else [selected]
        st.caption('先看每天花了多少，再看取得多少訂位；兩張圖日期一致、刻度分開。' if selected=='overview' else '實線看每日變化，淡色虛線對照歷史檔期平均。')
        plots=[];guides=[]
        for field in fields:
            monetary=field in ('spend','revenue','profit','cpa','cpc','cpm','all_cpc','outbound_cpc','cpe')
            values=[]
            for (platform,day),part in frame.groupby(['platform','date']):
                if field in ('engagement','cpe') and platform != 'meta':continue
                if field in ('revenue','profit'):
                    rows=[r[field] for r in (finance or {}).get('rows',[]) if r['platform']==platform and r['date']==str(day)]
                    value=None if not rows or any(v is None for v in rows) else sum(rows)
                elif field in ('reach','frequency'):
                    reach=None if platform!='meta' or daily_reach is None else daily_reach.get(str(day))
                    value=reach if field=='reach' else divide(metrics(part)['impressions'],reach)
                else:
                    value=known_sum(part,'video_thruplays') if field=='video' else metrics(part,False,cfg)[field]
                values.append({'date':str(day),'value':float(value) if value is not None else None,'平台':'Meta' if platform=='meta' else 'Google Ads'})
            if all(v['value'] is None for v in values):
                st.info(choices[field]+' 尚無完整資料，缺值不畫成零。')
                continue
            spec=chart_spec(choices[field],'#0866FF',monetary)
            config=spec.pop('config')
            spec['height']=230 if len(fields)>1 else 360
            spec['title']={'text':choices[field]+('（每日）' if field in ('spend','bookings') else ''),'anchor':'start','fontSize':18,'font':'Microsoft JhengHei','color':'#344b3b','offset':18}
            encoding=spec.pop('encoding')
            encoding['y']['stack']=None
            encoding['y']['axis'].update({'format':'$,.0f' if monetary and field not in ('cpa','cpc','cpm','all_cpc','outbound_cpc') else '$,.2f' if monetary else ',.0f'})
            encoding['x']['axis']['tickCount']=7
            encoding['tooltip'].append({'field':'平台','type':'nominal'})
            encoding['color']={'field':'平台','scale':{'domain':['Meta','Google Ads'],'range':['#0866FF','#D99A00']},'legend':None}
            if field in ('ctr','outbound_ctr'):
                encoding['y']['axis']['format']='.1%'
                encoding['tooltip'][1]['format']='.2%'
            # Lines only: no overlapping filled areas or misleading dual scales.
            spec['layer']=[{'mark':{'type':'line','strokeWidth':3,'clip':True},'encoding':deepcopy(encoding)}]
            spec['data']={'values':values}
            baseline=benchmark_values(benchmarks or {},frame.currency.iloc[0],field,settings=settings)
            for b in baseline:
                color='#8BB5FF' if b['平台']=='Meta' else '#DEC57F'
                text=(number(b['value']*100,2)+'%' if field in ('ctr','outbound_ctr') else money_text(b['value']) if monetary else number(b['value'],2))
                label=b['平台']+' 歷史平均 '+text
                data={'values':[dict(b,label=label)]}
                spec['layer'].append({'data':data,'mark':{'type':'rule','color':color,'strokeDash':[6,5],'strokeWidth':1.5},
                    'encoding':{'y':{'field':'value','type':'quantitative'},
                    'tooltip':[{'field':'label','title':'平均線'},{'field':'count','title':'納入檔期數'}]}})
                spec['layer'].append({'data':data,'mark':{'type':'text','align':'right','baseline':'bottom','dy':-7,'fontSize':16,'color':'#526a60','limit':270},
                    'encoding':{'x':{'value':{'expr':'width - 8'}},'y':{'field':'value','type':'quantitative'},'text':{'field':'label'}}})
                guides.append('<span class="average"><i style="--line:'+color+'"></i>'+escape(choices[field]+' · '+label+'（'+str(b['count'])+' 檔）')+'</span>')
            if not baseline:
                guides.append('<span>'+escape(choices[field])+'：歷史平均尚未完整取得</span>')
            plots.append(spec)
        st.html('<div class="mori-trend-guide"><span><i style="--line:#0866FF"></i>Meta · 每日實際</span>'+('' if selected in ('engagement','cpe') else '<span><i style="--line:#D99A00"></i>Google Ads · 每日實際</span>')+'</div>')
        for spec in plots:
            # Native stretch sizing belongs to each layer chart, not a fixed-width concat.
            spec['autosize']={'type':'fit-x','contains':'padding'}
            spec['padding']={'left':4,'right':12,'top':12,'bottom':4}
            spec['config']={'font':'Microsoft JhengHei','background':'transparent','view':{'stroke':None},
                'axis':{'domain':False,'ticks':False,'gridColor':'#edf1ee','labelColor':'#53665b','labelFontSize':16,'labelPadding':8}}
            spec['layer'][0]['encoding']['x']['scale']={'domain':[str(frame.date.min()),str(frame.date.max())]}
            render_chart(spec=spec,width='stretch')
        st.html('<div class="mori-trend-guide">'+''.join(guides)+'</div>')
        st.caption('平均線採全部已讀取檔期：花費、訂位等為每日平均；CPA 等比率採總分子 ÷ 總分母。每日趨勢保留逐日 API 原始值；上方整檔花費採已核對的整段 API，兩者可能有小額差異。')
        if (benchmarks or {}).get('errors'):st.caption('部分歷史檔期未完整取得；平均線只含成功資料，詳見頁尾算法。')
        if selected=='frequency':st.caption('頻率平均線＝歷史曝光合計 ÷ 各日去重觸及合計，為加權每日頻率。')


def render_effects(frame,platform,reports,period,cash,cfg):
    part=frame[frame.platform==platform].copy()
    if part.empty:return
    types=['曝光','流量','互動','轉換'] if platform=='meta' else ['搜尋','PMAX']
    part['_type']=[activity_type(r) for r in part.to_dict('records')]
    total=metrics(part,cash,cfg,reports=reports,period=period);cards=[]
    for kind in types+sorted(set(part['_type'])-set(types)):
        scope=part[part['_type']==kind]
        if scope.empty:
            cards.append(outcome_card(kind,'',None,None,[],True));continue
        m=metrics(scope,cash,cfg,reports=reports,period=period);reach=reach_for(scope,reports,period) if platform=='meta' else None
        label,value={'曝光':('曝光次數',m['impressions']),'流量':('連結頁面瀏覽',m['landing']),
                     '互動':('互動次數',m['engagement'])}.get(kind,('平台回報訂位',m['bookings']))
        def share(field):
            pct=divide(None if m[field] is None else m[field]*100,total[field])
            return '占平台 '+number(pct,1)+'%' if pct is not None else '平台占比未取得'
        items=[('花費',money_text(m['spend'],platform),share('spend')),
               ('曝光次數',number(m['impressions']),share('impressions')),
               ('訂位',whole(m['bookings']),share('bookings')),
               ('訂位 CPA',whole_cash(m['cpa']),'每筆訂位成本'),
               ('連結點擊' if platform=='meta' else '點擊',number(m['clicks']),share('clicks')),
               ('CPC',money_text(m['cpc']),''),('CTR',number(None if m['ctr'] is None else m['ctr']*100,2)+'%' if m['ctr'] is not None else '—',''),
               ('CPM',money_text(m['cpm']),'每千次曝光成本')]
        if platform=='meta':
            items.extend([('觸及人數',number(reach),'整段去重，不能跨活動相加'),
                ('頻率',number(divide(m['impressions'],reach),2),'曝光 ÷ 觸及'),('連結頁面瀏覽',number(m['landing']),''),
                ('連外點擊',number(m['outbound_clicks']),''),('連外 CTR',number(None if m['outbound_ctr'] is None else m['outbound_ctr']*100,2)+'%' if m['outbound_ctr'] is not None else '—',''),
                ('互動次數',number(m['engagement']),'心情／按讚＋留言＋分享＋收藏'),('每次互動成本',money_text(m['cpe']),'花費 ÷ 互動次數'),('影片 ThruPlay',number(known_sum(scope,'video_thruplays')),'不計入互動次數')])
        else:
            items.append(('訂位／點擊',number(None if m['booking_click_rate'] is None else m['booking_click_rate']*100,2)+'%' if m['booking_click_rate'] is not None else '—','預約類別轉換率'))
        if platform=='meta' and kind=='互動':
            items.insert(0,('每次互動成本',money_text(m['cpe']),'花費 ÷ 互動次數'))
        cards.append(outcome_card(kind,label,value,divide(None if m['spend'] is None else m['spend']*100,total['spend']),items))
    st.html('<div class="mori-effects-grid">'+''.join(cards)+'</div>')
    st.caption('每類廣告均保留花費、曝光、點擊與訂位；占比的分母為本平台同專案、同期間的總量。觸及不相加，缺值不當成零。')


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
        st.caption('Meta 互動次數＝心情／按讚＋留言＋分享＋收藏；不計三秒觀看、ThruPlay、相片瀏覽與點擊。Google 不記錄互動，點擊另列。')
        st.caption('Meta 與 Google 訂位分別歸因，可能重複；不能直接當成去重訂位或實際營收。Google 僅計預約類別，不混入路線、來電、門市造訪。')
        st.caption('觸及以同範圍整段資料為準；不相加每日人數。預算是目前設定，花費是查詢期間實績。')
        st.caption('費用口徑：'+('含服務費與稅' if cash else '後台花費，未加服務費及稅')+'。')
        for key in sorted(relevant):
            st.write(names.get(key, key))
        for report in view['reports']:
            st.caption(str(report.get('account_name', report.get('account_key', ''))) + ' · 時區 '+str(report.get('timezone', '未取得')))


def render_workspace(view, keys, period, settings, names, account_by_key, save_settings=None):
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
    selected = view.get('project_id', 'all')
    if selected == 'all':
        selected = st.session_state.overview_local_project
    if (view.get('project_id','all')=='all' and groups) or not st.session_state.get('overview_query_has_cash'):
        with st.popover('本次資料篩選', icon=':material/filter_list:', width='content'):
            if view.get('project_id','all')=='all' and groups:
                selected = st.selectbox('在本次資料內切換專案', options, format_func=lambda k: '全部帳號資料' if k=='all' else groups[k]['name'], key='overview_local_project')
            if not st.session_state.get('overview_query_has_cash'):
                st.toggle('明細含服務費與稅',value=False,key='overview_cash')
            st.caption('此處只篩選已讀取資料，不重新連線。')
    group = groups.get(selected)
    if selected!='all' and group is None:
        st.error('本次讀取的專案設定已變更，請重新讀取數據。')
        return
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
    if view.get('booking_source_basis'):
        st.caption('訂位共用完整專案日資料（'+updated+' 更新）；切換期間只篩選這份資料，重新讀取歷史數據會將整個專案一起更新。')
    if group:
        from mori.observation import render as render_observation
        render_observation(settings, selected, view, save_settings)
    if st.session_state.get('overview_using_snapshot'):
        st.caption('使用保存快照 · '+updated+'；重整及切頁不重查廣告 API。平台可能回補歸因，需更新時請按「重新讀取歷史數據」。')
    for error in view.get('refresh_errors', []):
        st.warning('更新失敗，保留上次完整快照：'+str(error))
    if incomplete:
        st.error('部分帳號尚未完整讀取，整體投入暫不顯示。已成功的平台仍可查看。')
    from mori.meta_spend_audit import render as render_meta_spend_audit
    render_meta_spend_audit(shown, view['reports'], view['period'])
    if st.session_state.get('overview_report_mode') == '地區成效':
        from mori.region_reports import render_regions
        missing_platforms = {account_by_key[k]['platform'] for k in relevant-loaded}
        render_regions(shown, settings, selected, view['period'], view, missing_platforms)
        return
    from mori.report_exports import overview_bundle, render_direct_downloads
    from mori.overview_performance import export_signature
    export_factory = lambda: overview_bundle(shown,settings,selected,view['period'],view,cash)
    export_source = export_signature(settings,selected,view['period'],view,extra=cash)
    render_direct_downloads(export_factory,export_source,key='overview_export')
    # No cross-currency totals, including allocation and daily averages.
    for currency, values in shown.groupby('currency'):
        if shown.currency.nunique()>1 and currency!='TWD':
            st.subheader(currency)
        data = {p: metrics(values[values.platform==p],reports=view['reports'],period=view['period']) for p in ('meta','google')}
        missing = {p: values[values.platform==p].empty or bool({k for k in relevant if account_by_key[k]['platform']==p}-loaded) for p in data}
        raw = metrics(values,reports=view['reports'],period=view['period'])['spend']
        budget = None
        complete_period = False
        if group and shown.currency.nunique()==1:
            plans = [p for p in group['plans'] if p['account_key'] in relevant]
            budget = adjusted_budget(plans, settings, datetime.now(TAIPEI).date().isoformat())
            complete_period = view['period'][0] <= min(p['start'] for p in plans) and view['period'][1] >= max(p['end'] for p in plans)
        from mori.overview_finance import financial_summary
        finance = financial_summary(values,settings,selected,view['period'],reports=view['reports'])
        f = finance['total']
        raw_data={p:metrics(values[values.platform==p],reports=view['reports'],period=view['period']) for p in ('meta','google')}
        configs=list(finance['configs'].values())
        if len({(c['ticket'],c['party_size'],c['cancel_rate']) for c in configs})==1:
            c=configs[0]
            revenue_note='每人 '+money_text(Decimal(c['ticket']))+' × 每組 '+number(c['party_size'],2)+' 人\n取消率 '+number(Decimal(c['cancel_rate'])*100,1)+'%'
        else:
            revenue_note='依各專案客單、人數及取消率計算\n請展開本檔設定核對'
        bases={c['margin_basis'] for c in configs}
        margin_note='／'.join(sorted({number(Decimal(c['margin'])*100,2)+'%' for c in configs}))
        profit_note=('廣告前利潤率 ' if bases=={'before_ads'} else '淨利率 ')+margin_note
        profit_note+='\n完整廣告成本 '+money_text(f['full_cost'])
        platforms=[('meta','Meta','#0866FF'),('google','Google Ads','#D99A00')]
        def split(field):
            return [(label,None if missing[p] else (raw_data[p][field] if field in ('spend','bookings') else finance['platforms'][p][field]),color) for p,label,color in platforms]
        spend_rows=[(p,label,money_text(None if missing[p] else raw_data[p]['spend'],p),'') for p,label,_ in platforms]
        booking_rows=[(p,label,whole(None if missing[p] else raw_data[p]['bookings']),'CPA '+whole_cash(None if missing[p] else raw_data[p]['cpa'])) for p,label,_ in platforms]
        def finance_rows(field):
            return [(p,label,whole_cash(None if missing[p] else finance['platforms'][p][field]),'歸因試算') for p,label,_ in platforms]
        spend_note = ('Meta 整段 API 已核對' if raw_data['meta'].get('spend_basis') == 'meta_all_days; google_original_cost' else 'Meta 整段資料未取得，金額暫不顯示') if not values[values.platform=='meta'].empty else 'Google Ads 原始花費'
        cards=[kpi('廣告花費',None if incomplete else raw,spend_note,monetary=True,rows=spend_rows,split=split('spend')),
               kpi('廣告訂位',None if incomplete else f['bookings'],'',integer=True,rows=booking_rows,split=split('bookings')),
               kpi('預估營收',None if incomplete else f['revenue'],revenue_note,monetary=True,integer=True,rows=finance_rows('revenue'),split=split('revenue')),
               kpi('預估淨利',None if incomplete else f['profit'],profit_note,monetary=True,integer=True,rows=finance_rows('profit'),split=split('profit'))]
        hero_html='<div class="mori-stat-grid">'+''.join(cards)+'</div>'
        st.html(hero_html)
        from mori.chart_exports import panel_downloads
        panel_downloads(hero_html,'hero_'+str(currency))
        if currency==sorted(shown.currency.unique())[0]:
            from mori.overview_finance_ui import render_finance_settings
            render_finance_settings(settings,groups,selected,save_settings)
        for issue in finance['issues']:
            st.caption(issue)
        with st.expander('營收、獲利與廣告成本怎麼算'):
            st.write('預估營收＝平台回報訂位合計 × 平均每組用餐人數 × 平均每人客單價 ×（1 − 取消率）。')
            st.write('真正專案淨利＝專案實際營收 − 財務認列的全部成本（含廣告）。此卡以平台歸因營收套用公司淨利率，僅為試算，不代表廣告新增的真正淨利。')
            st.write('淨利率每月浮動；例如 10 月數字需於 11 月 20 日向 James 詢問。檔期可採所選營運月份淨利率的簡單平均，兩個月份即相加除以 2。')
            st.caption('使用者提供：6–7 月足球祭的平均檔期淨利率 8%，經 James 確認。此為廣告成本後的淨利率，不代表每個月份都固定 8%。')
            st.write('廣告前利潤率：預估營收 × 利潤率 − 完整廣告成本；廣告後淨利率：預估營收 × 淨利率。')
            st.write('完整廣告成本＝後台花費＋服務費＋稅；稅以花費加服務費計算。')
            st.write('Meta 服務費 '+money_text(finance['platforms']['meta']['fee'])+'；Google 服務費 '+money_text(finance['platforms']['google']['fee'])+'；稅合計 '+money_text(f['tax']))
            st.caption('平台可能重複認列同一筆訂位，也不代表所有訂位都是廣告新增；此處不是公司實際營收或淨利。')
        st.caption('訂位組數與 CPA 四捨五入顯示；占比及營收、淨利仍以未四捨五入資料計算。花費為後台未稅金額；雙平台訂位可能重複歸因，營收與淨利占比均為歸因試算，非實際財務分帳。')
        history = view.get('benchmarks', {})
        if history.get('not_loaded'):
            st.caption('歷史平均線尚未載入；如需比較，可在「查詢設定」勾選同步更新歷史檔期平均線，再按讀取數據。')
        elif history.get('updated_at'):
            st.caption('歷史平均線更新時間：'+str(history['updated_at'])+'；與本次專案資料的更新時間分開。')
        trend_chart(values,cfg,False,'_'+str(currency) if shown.currency.nunique()>1 else '',finance=finance,benchmarks=view.get('benchmarks'),settings=settings,reports=view['reports'],period=view['period'])
        composition_html=compositions(values,missing,budget=budget,spend=raw if not incomplete else None,period_complete=complete_period,reports=view['reports'],period=view['period'])
        st.html(composition_html)
        panel_downloads(composition_html,'composition_'+str(currency))
    st.caption('訂位為各平台回報，兩平台可能重複歸因。')
    # One persistent navigation, and one detail disclosure per platform.
    from mori.giveaway_ui import render_giveaway_panel
    render_giveaway_panel(shown,complete=not incomplete,key='overview_giveaway_panel',reports=view['reports'],period=view['period'])
    st.markdown('## 平台成效')
    platform = 'all'
    for currency, values in shown.groupby('currency'):
        if shown.currency.nunique()>1 and currency!='TWD':
            st.subheader(currency)
        total=metrics(values,cash,cfg,reports=view['reports'],period=view['period'])['spend']
        lanes=st.columns(2,gap='medium')
        for lane,p,label in zip(lanes,('meta','google'),('Meta','Google Ads')):
            with lane, st.container(key='overview_lane_'+p+'_'+str(currency)):
                st.markdown('### '+label)
                part=values[values.platform==p]
                if part.empty or {k for k in relevant if account_by_key[k]['platform']==p}-loaded:
                    st.info(label+' 本期沒有可用的完整資料。')
                    continue
                m=metrics(part,cash,cfg,reports=view['reports'],period=view['period'])
                st.html(platform_card(label,p,m,divide(None if m['spend'] is None else m['spend']*100,total)))
                st.markdown('#### '+('四大核心效益' if p=='meta' else '搜尋與 PMAX'))
                render_effects(values,p,view['reports'],view['period'],cash,cfg)
                with st.expander(label+' 完整指標與廣告明細', key='overview_details_'+p+'_'+str(currency), on_change='rerun') as detail_panel:
                    if detail_panel.open:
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
    observed=basic_demand_rows(shown,basis_period,cash,cfg,reports=view['reports'])
    if not incomplete:
        for currency,values in shown.groupby('currency'):
            rows=basic_demand_rows(values,basis_period,cash,cfg,reports=view['reports'])
            if shown.currency.nunique()>1 and currency!='TWD': st.subheader(currency)
            st.html('<div class="mori-basic-grid">'+''.join(basic_card(row) for row in rows)+'</div>')
        st.caption('既有需求的投放實績；每日平均含未投放日，這不是預算上限預測。')
        with st.expander('基本需求計算明細'):
            metric_table(observed)
            st.caption('觀測期間：'+' — '.join(basis_period)+'。未辨識到廣告不代表沒有需求。')
    else:
        st.info('帳號資料完整後才列基本需求承接實績。')
    with st.expander('專案與預算明細'):
        if group:
            st.caption('廣告走期：'+min(p['start'] for p in group['plans'])+' — '+max(p['end'] for p in group['plans']))
            if st.button('查看專案預算與認列規則',key='overview_open_budget'):
                st.session_state.overview_budget_target=('group:'+selected) if not selected.startswith('plan:') else selected[5:]
                st.rerun(scope='app')
        else:
            project_table(frame,groups,view,loaded,settings,cash,cfg)
    render_diagnostics(view,frame,groups,names,relevant,warnings,cfg,cash)
    with st.expander('檔期平均基準線的資料與算法'):
        snapshot=view.get('benchmarks',{})
        for error in snapshot.get('errors',[]):st.warning(error)
        st.caption('只納入專案預算分類為檔期的專案；於查詢設定勾選更新後才重新讀取歷史 API。每日平均包含走期內未投放日；CPA、CPC、CTR、CPM 均以總分子 ÷ 總分母計算，不平均每日比率。重複歸案不建立基準線。')
        metric_table([{'專案':e['name'],'平台':e['platform'],'開始':e['start'],'結束':e['end'],'天數':e['days']} for e in snapshot.get('projects',[])])
    # All exports share one allowlisted source, not the formatted UI tables.
    with st.expander('下載報表'):
        render_direct_downloads(export_factory,export_source,key='overview_export_footer',cache_key='overview_export',inline=True)
