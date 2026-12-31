"""The actual dashboard decision page, derived points rather than budget inputs."""
import copy
from datetime import date, datetime, timedelta
from decimal import Decimal
import hashlib
import json
import uuid
import pandas as pd
import streamlit as st
from mori.core import TAIPEI,AppError
from mori.design_system import insight_card,section_heading
from mori.money_display import money_text,styled_money_frame
from mori.overview_presenter import whole,whole_cash
from mori.chart_exports import render_chart
from mori.report_exports import bundle,render_direct_downloads
from mori.investment_model import two_month_window,json_safe
from mori.festival_decision import analyze,planning_config,LABELS,STREAMS,FINANCE_SCOPE,VERSION as MODEL_VERSION,decision_items


@st.cache_data(show_spinner=False,max_entries=12)
def calculate(projects,through,days,cfg,expected,sources,algorithm_version=MODEL_VERSION):
    from mori.festival_planning import plan
    return plan(projects,through,days,cfg,expected,sources)


def controls(settings,persist):
    from mori.festival_decision import settings_config
    cfg=settings_config(settings)
    with st.popover('規劃假設',icon=':material/tune:',width='content'):
        with st.form('festival_planning_economics'):
            ticket=st.number_input('每人客單價',min_value=1.,value=float(cfg['ticket']),step=50.)
            party=st.number_input('每組人數',min_value=.1,value=float(cfg['party_size']),step=.1)
            cancel=st.number_input('取消率 %',min_value=0.,max_value=100.,value=float(cfg['cancel_rate'])*100)
            margin=st.number_input('費用後淨利率基準 %',min_value=0.,max_value=100.,value=float(cfg['margin'])*100)
            target=st.number_input('邊際 CPA 管理門檻',min_value=1.,value=float(cfg['reference_cpa']))
            st.caption('依財務確認，單檔公司支出至 200 萬元先沿用固定淨利率；已包含廣告費，不重複扣除。200 萬是財務假設範圍，不是推薦預算。門店承接能力暫不設限制。')
            fee=st.number_input('Meta 服務費 %',min_value=0.,max_value=100.,value=float(cfg['meta_fee'])*100)
            google=st.number_input('Google 服務費 %',min_value=0.,max_value=100.,value=float(cfg['google_fee'])*100)
            vat=st.number_input('廣告稅率 %',min_value=0.,max_value=100.,value=float(cfg['vat'])*100)
            if st.form_submit_button('儲存規劃假設',width='stretch'):
                new=planning_config({**cfg,'ticket':ticket,'party_size':party,'cancel_rate':cancel/100,'margin':margin/100,
                    'reference_cpa':target,'meta_fee':fee/100,'google_fee':google/100,'vat':vat/100})
                updated=copy.deepcopy(settings);updated.setdefault('festival_model',{})['planning_economics']=new
                persist(updated,notice='規劃假設已儲存。',keep_budget_view=True)
    return cfg


def scope_label(p):
    return '模型外推' if p.get('extrapolated') else '歷史強度範圍內'


def card_point(label,p,note,focus=False,tag_override=None):
    detail=note
    if p:
        detail+='｜訂位 '+whole(p['bookings'])+' 組 · 平均 CPA '+whole_cash(p['average_cpa'])+' · 利潤估值 '+money_text(p['profit_estimate'],'meta')
    tag=tag_override or (scope_label(p) if p else '成效資料尚不足')
    if p and p.get('at_boundary'):
        tag='目前範圍內最高';detail+='；尚未辨識真正最高點。'
    st.markdown(insight_card(label,round(p['budget']) if p else None,detail,focus=focus,
        empty='尚未辨識',tag=tag,platform='meta'),unsafe_allow_html=True)


def export_report(answer,cfg,begin,end,project_ids):
    from mori.search_demand_ui import export_search_rows
    def row(p):
        return {k:p.get(k) for k in ('budget','bookings','average_cpa','marginal_cpa','target_marginal_cpa','revenue','profit_estimate','extrapolated','decision','additional_cash','additional_bookings','interval_additional_cpa','additional_profit_estimate','efficiency_scope','new_bookings_estimate','returning_bookings_estimate','new_share_estimate','planning_basis','mix_validated','target_new_groups','target_returning_groups','target_new_share')}
    decisions=[{**row(answer[key]),'decision':label} for key,label,point in decision_items(answer)]
    allocations=[{'decision':label,'stream':k,**values} for key,label,point in decision_items(answer) for k,values in answer[key]['allocations'].items()]
    return bundle({'kind':'festival_two_block_decision','since':str(begin),'until':str(end),'training_project_ids':project_ids,
        'assumptions':{k:cfg[k] for k in ('ticket','party_size','cancel_rate','margin','reference_cpa','meta_fee','google_fee','vat')},
        'finance_scope':FINANCE_SCOPE,'profit_basis':'營收 × 費用後淨利率；不再扣廣告費，非因果新增利潤',
        'decision_source_status':answer.get('decision_source_status'),
        'customer_mix':cfg.get('customer_mix'),'planning_status':answer.get('status'),'planning_reason':answer.get('reason'),
        'planning_basis':answer.get('planning_basis'),'mix_validated':answer.get('mix_validated'),'model_version':MODEL_VERSION,
        'mix_cost_scenario':{k:v for k,v in answer.get('mix_cost_scenario',{}).items() if k!='rows'}},
        {'decisions':decisions,'allocation':allocations,'curve':[row(p) for p in answer.get('curve',[])],
         'scenarios':[row(p) for p in answer.get('scenarios',[])],'capacity':answer.get('capacities',[]),
         'customer_mix_cost_scenarios':answer.get('mix_cost_scenario',{}).get('rows',[]),
         'marginal_tiers':[{**row(t['point'] or {}),'target_marginal_cpa':t['target_marginal_cpa'],'reason':t.get('reason')} for t in answer.get('milestones',[])],
         'management_recommendation':[{k:v for k,v in answer.get('decision_brief',{}).items() if k!='historical_rows'}],
         'historical_budget_benchmarks':answer.get('decision_brief',{}).get('historical_rows',[]),
         'retention_proxy':answer.get('planning_context',{}).get('retention_regions',[]),
         'retention_observations':answer.get('planning_context',{}).get('retention_samples',[]),
         'growth_observations':answer.get('planning_context',{}).get('growth',[]),
         'search_planning':answer.get('planning_context',{}).get('searches',[]),
         'source_status':[{'updated_at':answer.get('planning_context',{}).get('source_updated_at'),'mix_validated':False,'diagnostics':answer.get('planning_context',{}).get('diagnostics',[])}],
         'efficiency_diagnosis':[{'status':answer.get('efficiency_status'),'reason':answer.get('efficiency_reason'),'budget_range':answer.get('efficiency_range')}],
         'historical_efficiency':[answer['historical_best']] if answer.get('historical_best') else [],
         'google_search_demand':export_search_rows(answer,(end-begin).days+1)})


def saved_plans(store,answer,cfg,begin,end,projects,snapshot,settings):
    if store is None:return
    choices={label:key for key,label,point in decision_items(answer)}
    with st.expander('保存規劃與歷史驗證',key='festival_plans_panel',on_change='rerun') as panel:
        if not panel.open:return
        from mori.festival_plans import make_record,save_record,reconcile
        target=st.selectbox('對應檔期（選定後可於結案自動對帳）',['',*[p['id'] for p in settings.get('project_groups',[]) if p.get('category')=='檔期' or p['id'] in {x['id'] for x in projects}]],
            format_func=lambda k:'尚未指定；先保存預測' if not k else next(p['name'] for p in settings['project_groups'] if p['id']==k),key='festival_plan_target')
        if choices:
            if st.session_state.get('festival_plan_choice') not in choices:st.session_state.festival_plan_choice=next(iter(choices))
            label=st.selectbox('本次規劃採用',list(choices),key='festival_plan_choice')
            if st.button('保存本次預測',key='festival_save_plan',width='content'):
                record=make_record(answer[choices[label]],label,cfg,begin,end,[p['id'] for p in projects],snapshot.get('updated_at'),target)
                try:save_record(store,record);st.success('已保存當時預測與假設；不會覆寫為事後實績。')
                except AppError as exc:st.error(str(exc))
        try:records,_=store.read('festival-plans.json',{'records':[]})
        except AppError as exc:st.warning(str(exc));return
        rows=[reconcile(r,snapshot.get('projects',[]),snapshot.get('mature_through','')) for r in records.get('records',[])]
        if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        else:st.caption('尚無保存的規劃。選擇對應檔期後，可核對同走期、已成熟且事件已核對的平台實績。')
        st.caption('實績利潤欄依原規劃淨利率換算，非財務實際淨利。財務實際率另行校準；公司月淨利不直接當單一檔期獲利。')


def render(settings,snapshot,selected,persist,store=None):
    from mori.decision_sources import view
    snapshot, retained_source = view(snapshot,settings)
    if retained_source:
        st.warning('本次Google讀取未完成。兩張歷史主卡沿用 '+retained_source['updated_at']+
            ' 的完整雙平台來源；不是最新重抓結果，也不是已校準3:7的預算上限。')
        for issue in retained_source.get('diagnostics',[]):
            st.caption('讀取診斷：'+issue.get('reason','來源未完整取得。'))
    from mori.customer_mix_ui import render_policy,render_reference
    render_policy(settings,persist)
    cfg=controls(settings,persist)
    today=datetime.now(TAIPEI).date()
    mode=st.radio('規劃方式',['60天情境','指定日期'],horizontal=True,key='festival_horizon_mode')
    if mode=='60天情境':
        begin,end=today,today+timedelta(days=59)
        st.caption('先估60天，不必指定實際開跑日期；此為同強度情境，不含季節預測。')
    else:
        a,b=st.columns(2)
        begin=a.date_input('下一檔廣告開始日期',value=today,key='festival_next_begin')
        end=b.date_input('下一檔廣告結束日期',value=today+timedelta(days=59),key='festival_next_end')
    if end<begin:st.error('結束日期須晚於或等於開始日期。');return
    days=(end-begin).days+1
    if days>365:st.error('目前模型支援最長 365 天規劃。');return
    from mori.project_types import festival_groups
    allowed={g['id'] for g in festival_groups(settings)}
    projects=[p for p in snapshot.get('projects',[]) if p['id'] in allowed and (selected=='all' or p['id']==selected)]
    accounts={a['key']:a for a in settings.get('accounts',[])}
    expected={p['id']:tuple(sorted({accounts[plan['account_key']]['platform'] for plan in settings.get('projects',[]) if plan.get('group_id')==p['id'] and plan.get('account_key') in accounts})) for p in projects}
    through=snapshot.get('mature_through',str(today))
    st.caption(f'規劃 {begin:%Y/%m/%d} — {end:%Y/%m/%d} · {days} 天 · 納入 {len(projects)} 檔 · 成熟資料至 {through}')
    st.caption('不預設投入金額，從歷史強度範圍找效率點，另以邊際 CPA 搜尋加碼上限。金額皆為公司總支出。')
    with st.spinner('正在分別學習需求承接與新客成長，搜尋配置與決策點…'):
        answer=calculate(projects,through,days,cfg,expected,snapshot.get('capacities',{}).get(selected,{}),algorithm_version=MODEL_VERSION)
    from mori.planning_sources import context as planning_context
    answer={**answer,'planning_context':planning_context(snapshot.get('planning_inputs',{}),days,cfg,[p['id'] for p in projects]),
            'decision_source_status':snapshot.get('decision_source_status')}
    from mori.customer_mix_scenarios_ui import render_scenarios
    answer['mix_cost_scenario'] = render_scenarios(answer,cfg,snapshot.get('planning_inputs',{}),settings,persist,store,begin,end,snapshot)
    answer['mix_cost_scenario'] = answer['mix_cost_scenario'] or {}
    if answer.get('planning_basis')=='mixed_history_reference':
        from mori.festival_planning_ui import render_mixed
        render_mixed(answer,cfg,begin,end,projects,snapshot,settings,store)
        return answer
    used=sorted(set.intersection(*(set(m['project_ids']) for m in answer.get('models',{}).values()))) if answer.get('models') else []
    st.caption('三個區塊共同通過校準：'+str(len(used))+' 檔；不足時不拼接其他模型或舊整體曲線。')
    st.markdown(section_heading('下一檔，投多少最值得？','從歷史曲線找答案，非固定金額檔位比較。'),unsafe_allow_html=True)
    cards=st.columns(2)
    with cards[0]:
        if answer.get('efficiency'):
            card_point('效率甜蜜點',answer['efficiency'],'歷史強度範圍內，平均 CPA 最低的位置。')
        elif answer.get('efficiency_reference'):
            card_point('效率參考（歷史範圍內）',answer['efficiency_reference'],'目前範圍內最低平均 CPA；尚未確認唯一甜蜜點。',tag_override='非唯一最佳點')
        else:card_point('效率甜蜜點',None,answer.get('efficiency_reason') or '詳見下方成效資料說明。',tag_override='可比較範圍待確認' if answer.get('status')=='estimated' else '成效資料尚不足')
    with cards[1]:card_point('建議加碼上限',answer.get('ceiling'),'邊際 CPA 觸及 '+whole_cash(Decimal(cfg['reference_cpa']))+'；包含此投入的利潤估值。',True)
    st.caption('利潤估值＝訂位 ×（1−取消率）× 每組人數 × 每人客單價 × 費用後淨利率；不重複扣廣告費。平台訂位可能重複歸因，非實際去重或因果新增獲利。')
    if answer.get('status')!='estimated':
        st.info(answer.get('reason','資料尚未足以推估。'))
        source=hashlib.sha256(json.dumps([MODEL_VERSION,snapshot.get('updated_at'),selected,str(begin),str(end),cfg,answer.get('mix_cost_scenario')],sort_keys=True).encode()).hexdigest()
        render_direct_downloads(lambda:export_report(answer,cfg,begin,end,used),source,key='festival_decision_export')
    else:
        if not answer.get('efficiency'):st.info(answer.get('efficiency_reason'))
        if not answer.get('ceiling'):st.info(answer.get('ceiling_reason'))
        if not answer.get('capacity_complete'):st.warning('成效資料已可建模；100% 承接量體尚未完整校準。此項是再行銷母體／品牌搜尋量來源，與效率點是否出現最低值不同。')
        for warning in answer.get('warnings',[]):st.warning(warning)
        st.markdown('### 曲線求得的預算方案')
        rows=[]
        for p in answer['scenarios']:
            rows.append({'方案':p.get('decision','曲線參考'),'公司總支出':round(p['budget']), '預估訂位':round(p['bookings']),
                '預估新客訂位人':round(p['new_bookings_estimate']) if p.get('new_bookings_estimate') is not None else None,
                '預估舊客訂位人':round(p['returning_bookings_estimate']) if p.get('returning_bookings_estimate') is not None else None,
                '平均 CPA':round(p['average_cpa'],2),'邊際 CPA':round(p['marginal_cpa'],2) if p['marginal_cpa'] is not None else None,
                '利潤估值':round(p['profit_estimate']),'比前方案多投':round(p['additional_cash']) if p['additional_cash'] is not None else None,
                '比前方案增加利潤估值':round(p['additional_profit_estimate']) if p['additional_profit_estimate'] is not None else None,'範圍':scope_label(p)})
        st.dataframe(styled_money_frame(pd.DataFrame(rows),{'公司總支出','平均 CPA','邊際 CPA','利潤估值','比前方案多投','比前方案增加利潤估值'}),hide_index=True,width='stretch')
        options={label:key for key,label,point in decision_items(answer)}
        if options:
            if st.session_state.get('festival_allocation_choice') not in options:st.session_state.festival_allocation_choice=next(iter(options))
            label=st.radio('查看方案配置',list(options),horizontal=True,key='festival_allocation_choice')
            point=answer[options[label]]
            st.markdown('### '+label+' · '+money_text(point['budget'],'meta'))
            st.dataframe(pd.DataFrame([{'預算區塊':'需求承接' if k!='growth' else '新客成長','項目':LABELS[k],
                '公司支出':money_text(v['cash'],'meta'),'預估訂位':whole(v['bookings'])} for k,v in point['allocations'].items()]),hide_index=True,width='stretch')
        chart_rows=[{'總預算':p['budget'],'利潤估值':p['profit_estimate'],'範圍':scope_label(p)} for p in answer['curve']]
        base={'font':'Microsoft JhengHei','view':{'stroke':None},'axis':{'labelFontSize':16,'titleFontSize':17}}
        def markers(field):
            groups={}
            for k,name,point in decision_items(answer):
                if k!='ceiling':continue
                if not answer.get(k):continue
                p=answer[k];key=round(p['budget'])
                if key in groups:groups[key]['決策點']+='／'+name
                else:groups[key]={'總預算':p['budget'],field:p[field],'決策點':name}
            return list(groups.values())
        st.markdown('### 加碼配置：預算與利潤估值')
        render_chart(spec={'height':300,'layer':[
            {'data':{'values':chart_rows},'mark':{'type':'line','color':'#17421E','strokeWidth':3},'encoding':{'x':{'field':'總預算','type':'quantitative','axis':{'format':'$,.0f'}},'y':{'field':'利潤估值','type':'quantitative','axis':{'format':'$,.0f'}},'strokeDash':{'field':'範圍','scale':{'domain':['歷史強度範圍內','模型外推'],'range':[[1,0],[5,4]]}}}},
            {'data':{'values':markers('profit_estimate')},'mark':{'type':'text','dy':-12,'fontSize':16,'color':'#17421E'},'encoding':{'x':{'field':'總預算','type':'quantitative'},'y':{'field':'profit_estimate','type':'quantitative'},'text':{'field':'決策點'}}}], 'config':base},width='stretch')
        st.markdown('### 加碼配置：平均成本與再加碼成本')
        cr=[{'總預算':p['budget'],'CPA':p[field],'指標':label,'範圍':scope_label(p)} for p in answer['curve'] for field,label in [('average_cpa','平均 CPA'),('marginal_cpa','邊際 CPA')] if p[field] is not None]
        render_chart(spec={'height':320,'layer':[
            {'data':{'values':cr},'mark':{'type':'line','strokeWidth':2.5,'clip':True},'encoding':{'x':{'field':'總預算','type':'quantitative','axis':{'format':'$,.0f'}},'y':{'field':'CPA','type':'quantitative','scale':{'domain':[0,float(cfg['reference_cpa'])*1.5]}},'color':{'field':'指標','scale':{'range':['#a48652','#17421E']}},'strokeDash':{'field':'範圍','scale':{'domain':['歷史強度範圍內','模型外推'],'range':[[1,0],[5,4]]}}}},
            {'data':{'values':[{'門檻':float(cfg['reference_cpa'])}]},'mark':{'type':'rule','strokeDash':[4,4],'color':'#9f604c'},'encoding':{'y':{'field':'門檻','type':'quantitative'}}},
            {'data':{'values':markers('average_cpa')},'mark':{'type':'text','dy':-12,'fontSize':16},'encoding':{'x':{'field':'總預算','type':'quantitative'},'y':{'field':'average_cpa','type':'quantitative'},'text':{'field':'決策點'}}}], 'config':base},width='stretch')
        st.caption('曲線為容許外推的加碼配置；效率點另限定歷史強度內比較。CPA 圖聚焦管理門檻附近，完整數值可下載。')
        source=hashlib.sha256(json.dumps([MODEL_VERSION,snapshot.get('updated_at'),selected,str(begin),str(end),cfg,answer.get('mix_cost_scenario')],sort_keys=True).encode()).hexdigest()
        render_direct_downloads(lambda:export_report(answer,cfg,begin,end,used),source,key='festival_decision_export')
    from mori.search_demand_ui import render_search_demand
    render_search_demand(answer,days,cfg)
    render_reference(answer)
    with st.expander('效率甜蜜點的判斷與需要的驗證'):
        st.write(answer.get('efficiency_reason') or answer.get('reason','成效資料尚未完成校準。'))
        if answer.get('efficiency_range'):
            a,b=answer['efficiency_range']
            st.caption('目前可比較的共同歷史強度，換算本次走期：'+money_text(a,'meta')+' — '+money_text(b,'meta'))
        observed=answer.get('historical_best')
        if observed:
            st.write('歷史已發生的最佳完整七日：'+observed['since']+' — '+observed['until'])
            st.caption('公司支出 '+money_text(observed['cash'],'meta')+' · 平台訂位 '+whole(observed['bookings'])+' 組 · CPA '+money_text(observed['average_cpa'],'google'))
            st.caption('依這週日均強度換算本次走期為 '+money_text(observed['equivalent_budget'],'meta')+'；這是歷史觀察參考，非新檔期保證或唯一甜蜜點。')
        for key,m in answer.get('models',{}).items():
            fit=m['fit']
            if fit.get('status')!='estimated':continue
            bounds=fit.get('ranges',{}).get('all',[])
            st.caption(LABELS[key]+'｜曲線斜率參數 '+str(fit.get('slope'))+'｜歷史每日公司支出 '+(' — '.join(money_text(x,'meta') for x in bounds)))
        st.caption('有完整數據不代表曲線一定有唯一最低點。邊界參考與已辨識的內部最低點分開標示；不以趨近零的外推值，否決歷史範圍內可用的效率參考。')
    with st.expander('需求承接量體與三條曲線的資料狀態'):
        for c in answer.get('capacities',[]):
            st.markdown('**'+LABELS[c['stream']]+'**')
            if c['status']=='estimated':st.write('100% 情境估計支出：'+money_text(c['lower_cash'],'meta')+' — '+money_text(c['upper_cash'],'meta'))
            else:st.caption(c.get('reason') or '量體來源尚未完整取得。')
            st.caption(c['basis'])
            if c.get('coverage_reason'):st.caption(c['coverage_reason'])
        for key,m in answer.get('models',{}).items():
            st.markdown('**'+LABELS[key]+'**')
            st.caption('可用檔期 '+str(len(m['project_ids']))+' 檔 · '+m['fit'].get('status','missing')+' · '+m['fit'].get('reason',''))
            for d in m['diagnostics']:st.caption(d['name']+'：'+d.get('reason',''))
        st.caption('新客開發是排除具名再行銷轉換及品牌搜尋後的其餘投放，含上層廣告；不表示每位訂位者均為已核實新客。三條曲線為歷史觀察情境，未控制未來促銷、競價、季節變化或識別跨渠道因果助攻。')
    saved_plans(store,answer,cfg,begin,end,[p for p in projects if p['id'] in used],snapshot,settings)
    return answer

