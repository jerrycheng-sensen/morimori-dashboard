"""Decision-first presentation for two-calendar-month festival planning."""
from mori.chart_exports import render_chart
import copy
import html
import json
from datetime import datetime, date
from decimal import Decimal

import pandas as pd
import streamlit as st

from mori.core import AppError,TAIPEI
from mori.design_system import section_heading,insight_card
from mori.money_display import money_text,styled_money_frame
from mori.investment_model import (config,unit_economics,two_month_window,investment_snapshot,
                                   factor,json_safe,policy_frontiers)


@st.cache_data(ttl=3600,show_spinner=False)
def _view(projects,through,days,cfg,today):
    return json_safe(investment_snapshot(projects,through,days,cfg,today))


def economic_controls(settings,persist):
    cfg=config(settings.get('festival_model',{}).get('economics'))
    with st.popover('營運與損益假設',width='stretch'):
        st.caption('修改試算條件不會修改廣告預算、訂位事件或 GTM。')
        with st.form('investment_economics'):
            a,b=st.columns(2)
            ticket=a.number_input('平均每人客單價',min_value=1.,value=float(cfg['ticket']),step=50.)
            party=b.number_input('平均每組用餐人數',min_value=.1,value=float(cfg['party_size']),step=.1)
            cancel=a.number_input('訂位取消率 %',min_value=0.,max_value=100.,value=float(cfg['cancel_rate'])*100,step=1.)
            margin=b.number_input('利潤率 %',min_value=0.,max_value=100.,value=float(cfg['margin'])*100,step=1.)
            reference_cpa=st.number_input('目前沿用的管理參考 CPA（尚非已核實損益界線）',min_value=1.,value=float(cfg['reference_cpa']),step=1.)
            margin_keys=['unconfirmed','before_ads','after_ads']
            basis=st.selectbox('利潤率是否已扣除這次廣告費',margin_keys,index=margin_keys.index(cfg['margin_basis']),format_func=lambda k:{'unconfirmed':'待確認；暫不產生獲利建議','before_ads':'尚未扣除這次廣告費','after_ads':'已扣廣告費；不能再直接當損益平衡依據'}[k])
            budget=st.selectbox('20／40／80／160 萬的口徑',['cash','media'],index=['cash','media'].index(cfg['budget_basis']),format_func=lambda k:'公司總支出（含儲值費與稅）' if k=='cash' else '廣告後台花費（另加費用與稅）')
            a,b=st.columns(2)
            meta_fee=a.number_input('Meta 儲值費 %',min_value=0.,max_value=100.,value=float(cfg['meta_fee'])*100,step=.5)
            google_fee=b.number_input('Google 服務費 %',min_value=0.,max_value=100.,value=float(cfg['google_fee'])*100,step=.5)
            vat=st.number_input('廣告費用的稅率 %',min_value=0.,max_value=100.,value=float(cfg['vat'])*100,step=1.)
            tax=st.selectbox('獲利試算的廣告成本',['cash','ex_vat'],index=['cash','ex_vat'].index(cfg['economic_cost_basis']),format_func=lambda k:'含稅現金支出（保守口徑）' if k=='cash' else '不含稅成本（須財務確認稅額可抵扣）')
            st.caption('Meta 總支出＝後台花費 ×（1＋儲值費）×（1＋稅率）；Google 同式。稅額是否為最終成本需財務確認，模型不自動判定。')
            allocation=st.selectbox('Meta 投放配置情境',['specified','historical'],index=['specified','historical'].index(cfg['allocation_mode']),format_func=lambda k:'指定 20／5／5／25／45 % 組合' if k=='specified' else '沿用歷史實際組合（不是最佳配置證明）')
            hypothetical=st.checkbox('啟用「新增效益與去重」假設試算',value=cfg['incremental_fraction'] is not None and cfg['dedup_fraction'] is not None)
            q=st.number_input('去重訂位中，由廣告真正新增的比例 %',min_value=0.,max_value=100.,value=float(cfg['incremental_fraction'] or '.5')*100,step=5.,disabled=not hypothetical)
            d=st.number_input('平台合計回報中，不重複訂位的比例 %',min_value=0.,max_value=100.,value=float(cfg['dedup_fraction'] or '.8')*100,step=5.,disabled=not hypothetical)
            st.caption('未經實驗或訂位明細核對的比例只是情境假設；即使輸入 100%，也不代表已證明所有訂位由廣告新增。曝光、流量、互動的助攻不另外重複計入營收。')
            confirmed=st.checkbox('上述營運數字與費用口徑已由內部確認',value=cfg['assumptions_confirmed'])
            if st.form_submit_button('儲存投資試算條件',type='primary',width='stretch'):
                new=config({'ticket':str(ticket),'party_size':str(party),'reference_cpa':str(reference_cpa),'cancel_rate':str(Decimal(str(cancel))/100),
                            'margin':str(Decimal(str(margin))/100),'margin_basis':basis,'budget_basis':budget,
                            'meta_fee':str(Decimal(str(meta_fee))/100),'google_fee':str(Decimal(str(google_fee))/100),
                            'vat':str(Decimal(str(vat))/100),'economic_cost_basis':tax,'allocation_mode':allocation,
                            'incremental_fraction':str(Decimal(str(q))/100) if hypothetical else None,
                            'dedup_fraction':str(Decimal(str(d))/100) if hypothetical else None,'assumptions_confirmed':confirmed})
                updated=copy.deepcopy(settings);updated.setdefault('festival_model',{})['economics']=new
                persist(updated,notice='投資試算條件已儲存；廣告預算與事件設定未變更。',keep_budget_view=True)
    return cfg


def render_investment_details(settings,snapshot,selected,persist):
    cfg=config(settings.get('festival_model',{}).get('economics'));econ=unit_economics(cfg)
    today=datetime.now(TAIPEI).date()
    start=st.date_input('兩個月情境的開始日期',value=today,key='investment_start')
    begin,end,days=two_month_window(start)
    st.caption(f'規劃情境 {begin:%Y/%m/%d} — {end:%Y/%m/%d}，共 {days} 個曆日。歷史資料仍按各檔實際廣告走期學習，不把 52 天硬改為 60 天。')
    projects=[p for p in snapshot.get('projects',[]) if selected=='all' or p['id']==selected]
    through=snapshot.get('mature_through',str(today))
    try:
        with st.spinner('正在核對雙平台配置、費用與邊際效益…'):
            result=_view(projects,through,days,cfg,str(today))
    except AppError as exc:
        st.warning('投資模型待核對：'+str(exc));return
    st.markdown(section_heading('大哥的投資決策','先判斷多投一筆還值不值得，再看整檔投入。','TWO-MONTH PLANNING'),unsafe_allow_html=True)
    if not econ['valid_for_profit']:
        st.info(f"依指定的 CPA ${cfg['reference_cpa']} 做投放決策。財務 8% 是費用後淨利率，不再扣一次廣告費；下方『相對門檻的空間』不是公司實際淨利。")
    elif result['profit_status']=='not_identified':
        st.info('已可計算費用與損益門檻；尚未取得新增／去重比例，不能把平台訂位全部當成廣告新增利潤。先看承接參考與各預算所需的新增訂位。')
    else:
        st.warning('目前為自訂新增／去重比例下的條件試算。沒有對照實驗或訂位明細校準前，不能當作已證明的最適預算。')
    base=result['baseline'];baseline_ready=all(base[p]['status']=='historical_reference' for p in ('meta','google'))
    baseline_cash=sum((Decimal(base[p]['media'])*factor(p,cfg) for p in ('meta','google') if base[p]['status']=='historical_reference'),Decimal(0)) if baseline_ready else None
    curve=result['curve'];support=curve.get('support');best=curve.get('conditional_optimum')
    frontiers=result['policy_frontiers']
    columns=st.columns(3)
    columns[0].markdown(insight_card('歷史需求承接參考',baseline_cash,'再行銷＋品牌搜尋的具名花費，按成熟曆日換算。不是必投下限。',empty='來源尚未完整',tag='歷史參考'),unsafe_allow_html=True)
    for col,platform,label in [(columns[1],'meta','Meta'),(columns[2],'google','Google')]:
        candidate=frontiers[platform].get('candidate')
        note='邊際 CPA 在門檻內；觀察範圍上緣仍有效，真正上限尚未找到。' if frontiers[platform].get('at_boundary') else '以含費用邊際 CPA 判斷；限已觀察配置與強度，不保證實際新增獲利。'
        col.markdown(insight_card(label+' 可觀察候選投入',candidate['cash'] if candidate else None,note,focus=platform=='meta',empty='歷史事件或模型待核對',tag='CPA 門檻情境'),unsafe_allow_html=True)
    st.caption('上方金額為 TWD、含儲值費與稅的公司支出。35 萬保留為你提供的歷史規劃參考；未核對來源及金額口徑前，不作為保底下限。')
    policy_rows=[];policy_points=[]
    for p,label in [('meta','Meta'),('google','Google Ads')]:
        f=frontiers[p];c=f.get('candidate')
        policy_rows.append({'平台':label,'候選公司支出':c['cash'] if c else None,'後台 CPA 管理界線':float(Decimal(cfg['reference_cpa'])/factor(p,cfg,cash=False)),
                            '候選平均 CPA（含費用）':c['average_cpa'] if c else None,'候選邊際 CPA（含費用）':c['marginal_cpa'] if c else None,
                            '資料支持的支出上緣':f.get('cash_upper'),'判斷':'真正上限尚未觀察到' if c and not f.get('ceiling_identified') else '觀察範圍內的門檻候選' if c else f.get('reason','已觀察範圍未符合 CPA 門檻')})
        policy_points.extend({'平台':label,'公司總支出':r['cash'],'邊際 CPA':r['marginal_cpa']} for r in f.get('points',[]) if r.get('marginal_cpa') is not None)
    st.dataframe(styled_money_frame(pd.DataFrame(policy_rows),set(policy_rows[0])-{'平台','判斷'},raw=True),hide_index=True,width='stretch')
    st.caption('兩平台各自用回報訂位評估，不把兩平台訂位或安全餘額相加當成實際獲利。各自候選仍需用 GA4／inline 的同範圍總訂位確認加碼反應。')
    st.caption('本版尚未接入門店剩餘可訂組數；已滿訂的時段不能因 CPA 低就繼續加碼。門店容量與實際到店營收會是下一層營運限制。')
    if policy_points:
        render_chart(pd.DataFrame(policy_points),{'height':290,'layer':[
            {'mark':{'type':'line','strokeWidth':2.5},'encoding':{'x':{'field':'公司總支出','type':'quantitative','axis':{'format':'$,.0f'}},'y':{'field':'邊際 CPA','type':'quantitative'},'color':{'field':'平台','scale':{'range':['#17421e','#a48652']}},'tooltip':[{'field':'平台'},{'field':'公司總支出','format':'$,.0f'},{'field':'邊際 CPA','format':'$,.2f'}]}},
            {'data':{'values':[{'門檻':float(cfg['reference_cpa'])}]},'mark':{'type':'rule','color':'#9f604c','strokeDash':[6,4]},'encoding':{'y':{'field':'門檻','type':'quantitative'}}}],
            'config':{'font':'Microsoft JhengHei','background':'transparent','view':{'stroke':None},'axis':{'labelFontSize':16,'titleFontSize':17}}},width='stretch')
        st.caption('虛線為你指定的含費用 CPA 管理門檻。邊際 CPA 上升表示下一段投入的回報效率下降；曲線不延伸至未觀察強度。')
    st.markdown(section_heading('從目前投入，逐段驗證加碼','以歷史等強度為參考，比較 75%、100%、110%、125%、150%、200%；不把 20／40 萬當固定決策點。'),unsafe_allow_html=True)
    if result.get('anchor_cash'): st.caption('同樣投放強度換算本次走期，公司支出參考 '+money_text(result['anchor_cash'])+'；只是歷史參考，不是建議下限。')
    table=[]
    for r in result['scenario_rows']:
        status='觀察模型推估' if r['status']=='estimated' else r.get('reason','尚無可用推估')
        row={'比較預算':Decimal(r['budget']),'公司總支出':Decimal(r['cash']) if r.get('cash') is not None else None,
             '依管理 CPA 所需新增訂位':r.get('management_required_bookings'),
             '財務損益平衡所需訂位':r.get('required_incremental_bookings') or '利潤口徑待確認',
             'Meta 回報訂位（推估）':r.get('platforms',{}).get('meta',{}).get('bookings'),
             'Google 回報訂位（推估）':r.get('platforms',{}).get('google',{}).get('bookings'),
             '預期新增利潤（假設）':r.get('scenario_profit'),'本段多花':r.get('additional_cash'),
             '本段管理參考新增訂位':r.get('management_required_extra'),
             '本段多賺（假設）':r.get('additional_profit'),'本段新增訂位 CPA':r.get('block_cpa'),'狀態':status}
        table.append(row)
    if not econ['valid_for_profit']:
        for row in table:
            for key in ('財務損益平衡所需訂位','預期新增利潤（假設）','本段多賺（假設）','本段新增訂位 CPA'):
                row.pop(key,None)
    st.dataframe(styled_money_frame(pd.DataFrame(table),{'比較預算','公司總支出','預期新增利潤（假設）','本段多花','本段多賺（假設）','本段新增訂位 CPA'},raw=True),hide_index=True,width='stretch')
    st.caption(('比較預算採公司總支出。' if cfg['budget_basis']=='cash' else '比較預算採廣告後台花費，公司總支出另列。')+f"管理參考欄暫以 ${cfg['reference_cpa']} 計算，不代表已核實財務損益平衡。缺值不是零訂位或零利潤。每段 CPA＝本段新增成本 ÷ 本段新增訂位；非整體平均 CPA。")
    points=[p for p in curve['points'] if p.get('scenario_profit') is not None]
    if points:
        chart=pd.DataFrame([{'公司總支出':p['cash'],'預期新增利潤（假設）':p['scenario_profit'],'回測誤差壓力利潤':p['stress_profit']} for p in points])
        render_chart(chart,{'height':300,'transform':[{'fold':['預期新增利潤（假設）','回測誤差壓力利潤'],'as':['情境','利潤']}],
            'mark':{'type':'line','strokeWidth':2.5},'encoding':{'x':{'field':'公司總支出','type':'quantitative','axis':{'format':'$,.0f'}},
            'y':{'field':'利潤','type':'quantitative','axis':{'format':'$,.0f'}},'color':{'field':'情境','scale':{'range':['#17421e','#a48652']}},
            'tooltip':[{'field':'公司總支出','format':'$,.0f'},{'field':'利潤','format':'$,.0f'},{'field':'情境'}]},
            'config':{'font':'Microsoft JhengHei','background':'transparent','view':{'stroke':None},'axis':{'labelFontSize':16,'titleFontSize':17}}},width='stretch')
        st.caption('壓力情境使用成熟資料回測誤差扣減預估訂位，不是經校準的信賴區間。曲線只畫共同觀察範圍；範圍上緣仍獲利，不代表真正上限已找到。')
    st.markdown(section_heading('現在該不該加碼？','只看進行中檔期的剩餘天數；已花費不當成未來還能賺的依據。'),unsafe_allow_html=True)
    current=[r for r in result['daily'] if r['status']!='closed']
    if not current: st.info('目前選定資料沒有進行中或尚未開始的檔期；上述供下一檔規劃，不對已結案檔期產生日預算。')
    elif len(current)>1:
        st.info('目前有多個尚未結束檔期，請在模型範圍選擇單一檔期再看剩餘投入，避免對同一批需求重複配額。')
    else:
        flight=current[0];daily=policy_frontiers(flight['remaining_days'],result['models'],cfg)
        st.dataframe(pd.DataFrame([{'檔期':flight['name'],'平台':label,'剩餘廣告天數':flight['remaining_days'],
             '剩餘候選支出':daily[p].get('candidate',{}).get('cash') if daily[p].get('candidate') else None,
             '每日候選公司支出':daily[p].get('candidate',{}).get('daily_cash') if daily[p].get('candidate') else None,
             '判斷':'以 CPA 管理門檻逐段驗證；不是自動改廣告預算' if daily[p].get('candidate') else daily[p].get('reason','暫無符合門檻候選')} for p,label in [('meta','Meta'),('google','Google Ads')]]),hide_index=True,width='stretch')
        st.caption('只優化剩餘投放；已花費為沉沒成本。此為同強度與相同配置的情境，不假定下一檔優惠、競價與需求保持不變。')
    with st.expander('為什麼尚未給最高花費？／模型完整度'):
        for platform,label in [('meta','Meta'),('google','Google Ads')]:
            f=result['models'][platform]
            st.write(label+'：'+f.get('status','missing')+'；'+f.get('reason',''))
        if curve['ceiling_status']=='beyond_observed_range': st.info('到已觀察上緣，假設情境下的追加投資仍有利潤；只能說真正上限尚未被觀察到，不能把邊界當上限。')
        st.write('回測為最後 25% 日期的留出驗證，不是隨機對照實驗，也不是已完成的跨檔因果驗證。每類型 10 個百分點的配置差異門檻是操作護欄。')
        st.write('Meta 20／5／5／25／45% 是 Meta 內部配置。雙平台占比及 Google 搜尋／PMax 占比按歷史花費加權學習，不把歷史平均當最佳比例。')
        st.write('再行銷受眾包含尚未消費的人；品牌搜尋也包含新客，因此統稱需求承接，不稱已證實舊客。Google 舊事件缺口仍需核對，不自動相加或當成零。')
        st.write('沿用 GA4／GTM 與 inline 的核對；沒有訂位編號仍可用每日同範圍的去重訂位彙總校準。接續記錄每段預算變化、到店／取消、門店空位及實際消費，並控制同時改文案／優惠的影響。這些資料可提高加碼判斷品質。')
    with st.expander('損益公式、承接來源與每日更新紀錄'):
        st.write(f"每組原始訂位的預期營收＝{cfg['ticket']} × {cfg['party_size']} ×（1 − {cfg['cancel_rate']}）＝{econ['expected_revenue']}。")
        if cfg['margin_basis']=='after_ads':
            st.write(f"{Decimal(cfg['margin'])*100}% 依你的指定為廣告費後淨利率；乘得的 {econ['contribution_per_booking']} 不再扣一次廣告費。決策沿用獨立指定的 CPA 管理門檻 ${cfg['reference_cpa']}。")
        else:
            st.write(f"只有利潤率明確是廣告費前口徑時，每組貢獻 {econ['contribution_per_booking']} 才能再減廣告成本試算。")
        for p,label in [('meta','Meta'),('google','Google')]:
            st.write(label+' 後台 CPA 管理界線：'+money_text(Decimal(cfg['reference_cpa'])/factor(p,cfg,cash=False),platform='google')+'；現金乘數 '+str(econ['cash_factors'][p]))
            source=base[p]
            if source['status']=='historical_reference': st.dataframe(pd.DataFrame(source['records']),hide_index=True,width='stretch')
            else: st.caption(label+'：'+source['reason'])
        st.caption('承接參考用逐日具名花費估計；正式對帳仍以原本整段權威花費為準，不改寫預算帳本。')
        st.caption('沿用既有每六小時背景更新；開頁檢查一小時快取。以至少四日前資料擬合，保留近 120 次每日／假設版本摘要，支援追溯，並非每天保證準確。')
        history=snapshot.get('investment_history',[])
        if history: st.dataframe(pd.DataFrame(history),hide_index=True,width='stretch')
    return result


@st.cache_data(ttl=3600,show_spinner=False)
def _owner_view(projects,through,days,cfg,expected):
    from mori.owner_decision import owner_answers
    return owner_answers(projects,through,days,cfg,expected)


def render_investment_decision(settings,snapshot,selected,persist):
    with st.expander('模型假設與費用口徑',expanded=False):
        cfg=economic_controls(settings,persist)
        st.caption('兩個核心金額皆採公司總支出，含 Meta 儲值費與雙平台稅額；不是只看後台花費。')
    today=datetime.now(TAIPEI).date()
    reference=next((p for p in snapshot.get('projects',[]) if p['id']==selected),None)
    default_start=date.fromisoformat(reference['ad_start']) if reference else today
    default_end=date.fromisoformat(reference['ad_end']) if reference else two_month_window(default_start)[1]
    if st.session_state.get('owner_date_scope') != selected:
        st.session_state.owner_flight_start=default_start
        st.session_state.owner_flight_end=default_end
        st.session_state.owner_date_scope=selected
    a,b=st.columns(2)
    begin=a.date_input('檔期廣告開始日期',value=default_start,key='owner_flight_start')
    end=b.date_input('檔期廣告結束日期',value=default_end,key='owner_flight_end')
    if end<begin:
        st.error('廣告結束日期不能早於開始日期。');return
    days=(end-begin).days+1
    st.caption(f'本次推估：{begin:%Y/%m/%d} — {end:%Y/%m/%d}，共 {days} 天；採目前資料所對應的投放配置。')
    projects=[p for p in snapshot.get('projects',[]) if selected=='all' or p['id']==selected]
    accounts={a['key']:a for a in settings.get('accounts',[])}
    expected={p['id']:tuple(sorted(set(accounts[plan['account_key']]['platform'] for plan in settings.get('projects',[]) if plan.get('group_id')==p['id'] and plan.get('account_key') in accounts))) for p in projects}
    with st.spinner('正在計算全檔預算上限與最低 CPA 對應預算…'):
        answer=_owner_view(projects,snapshot.get('mature_through',str(today)),days,cfg,expected)
    st.markdown(section_heading('這一檔，要給多少廣告預算？','先看兩個答案，再決定投放預算。'),unsafe_allow_html=True)
    left,right=st.columns(2)
    cap=answer.get('ceiling');sweet=answer.get('sweet')
    def shown(point,upper=False):
        if not point:return None
        amount=point['budget'];unit=1000 if amount>=10000 else 1
        return Decimal(int(amount//unit)*unit if upper else round(amount/unit)*unit)
    cap_note=('預估邊際 CPA 觸及 $'+cfg['reference_cpa']+'；再加碼會跨過此管理門檻。') if cap else answer.get('ceiling_reason',answer.get('reason','資料尚未足以計算門檻交點。'))
    sweet_note=('預估最低平均 CPA：'+money_text(sweet['average_cpa'],platform='google')+'；這是取得訂位最省成本的投入。') if sweet else answer.get('sweet_reason',answer.get('reason','尚未找到平均 CPA 的內部最低點。'))
    left.markdown(insight_card('一檔最高可投入預算',shown(cap,True),cap_note,focus=True,empty='尚未算出上限',tag='超出實投範圍' if cap and cap['extrapolated'] else '模型推估',platform='meta'),unsafe_allow_html=True)
    right.markdown(insight_card('CPA 最低時的檔期預算',shown(sweet),sweet_note,empty='尚未找到甜蜜點',tag='超出實投範圍' if sweet and sweet['extrapolated'] else '模型推估',platform='meta'),unsafe_allow_html=True)
    st.caption('金額以千元呈現，上限向下取整。最高投入採「再加碼的邊際 CPA 觸及 $'+cfg['reference_cpa']+'」；不是把整檔累積利潤花光才停止。')
    if cap and sweet:
        st.success('預算決策：想用最低成本取得訂位，看右邊；願意承擔成本上升來爭取更多訂位，再評估往左邊的上限增加。')
    elif not sweet and answer.get('status')=='estimated':
        st.info('目前資料尚未算出明確的 CPA 甜蜜點，不能拿歷史最低投放金額代替。即使左邊算出上限，也不代表右邊已經有答案。')
    if cap and cap['extrapolated']:
        st.warning('上限是超出歷史投放強度的模型外推，尚未實投驗證。需分段加碼確認，不代表可以一次投到該金額且保證不虧。')
    elif sweet and sweet['extrapolated']:
        st.warning('甜蜜點位於歷史投放強度之外，屬模型外推，尚未實投驗證。')
    st.caption(answer.get('booking_basis',''))
    points=answer.get('curve',[])
    if points:
        rows=[]
        for point in points:
            for field,label in [('average_cpa','整檔平均 CPA'),('marginal_cpa','再加碼的邊際 CPA')]:
                rows.append({'檔期總支出':point['budget'],'CPA':point[field],'指標':label,'範圍':'模型外推' if point['extrapolated'] else '歷史投放範圍'})
        render_chart(pd.DataFrame(rows),{'height':320,'layer':[
            {'mark':{'type':'line','strokeWidth':2.5},'encoding':{'x':{'field':'檔期總支出','type':'quantitative','axis':{'format':'$,.0f'}},'y':{'field':'CPA','type':'quantitative'},'color':{'field':'指標','scale':{'range':['#17421e','#a48652']}},'strokeDash':{'field':'範圍','scale':{'domain':['歷史投放範圍','模型外推'],'range':[[1,0],[5,4]]}},'tooltip':[{'field':'檔期總支出','format':'$,.0f'},{'field':'CPA','format':'$,.2f'},{'field':'指標'},{'field':'範圍'}]}},
            {'data':{'values':[{'門檻':float(cfg['reference_cpa'])}]},'mark':{'type':'rule','color':'#9f604c','strokeDash':[3,3]},'encoding':{'y':{'field':'門檻','type':'quantitative'}}}],
            'config':{'font':'Microsoft JhengHei','background':'transparent','view':{'stroke':None},'axis':{'labelFontSize':16,'titleFontSize':17}}},width='stretch')
    with st.expander('這兩個數字怎麼算？',expanded=False):
        st.write('1. 先把同一檔期的 Meta 與 Google 花費加上各自費用與稅，建立每日公司總支出。')
        st.write('2. Meta 使用購買次數，Google 統一使用「預約」類別的轉換數，依專案走期讀取每日成果。任一平台讀取或對帳失敗就說明原因，不再要求手填 Google 舊事件切換日。平台合計可能重複歸因，仍不是實際去重訂位。')
        st.write('3. 用各檔每日支出與上述訂位擬合反應曲線；求出平均 CPA 最低點，以及邊際 CPA 在下降效益區觸及管理門檻的位置。')
        st.write('4. 兩個點直接由曲線求解，不再用歷史日花費的最大值／最小值代替。超出歷史強度就標示外推。')
        st.write('預估使用歷史配置與典型檔期規模，不包含尚未發生的促銷、競價、素材與門店容量變化。$201 是指定的投放管理門檻，不是由本模型重新驗證的財務損益。')
        if answer.get('observed_budget_range'):
            a,b=answer['observed_budget_range'];st.caption('目前歷史投放範圍換算本次走期：'+money_text(a)+' — '+money_text(b))
        if answer.get('reason'):st.warning(answer['reason'])
        sensitivity=answer.get('flight_sensitivity',{})
        for key,label in [('ceiling','預算上限'),('sweet','CPA 甜蜜點預算')]:
            if sensitivity.get(key):
                a,b=sensitivity[key];st.caption(label+'的逐檔模型差異：'+money_text(a)+' — '+money_text(b)+'；這是歷史檔期差異，不是信賴區間。')
    with st.expander('本次採用的歷史平台實績',expanded=False):
        rows=[]
        for project in projects:
            for platform,label in [('meta','Meta'),('google','Google Ads')]:
                components=[c for c in project.get('components',[]) if c['platform']==platform]
                if not components:continue
                spend=sum((Decimal(c['spend']) for c in components),Decimal(0))
                bookings=sum((Decimal(c['bookings']) for c in components),Decimal(0))
                checked=all(c.get('bookings_valid',False) for c in components)
                window=project.get('platform_windows',{}).get(platform,{'start':project['ad_start'],'end':project['ad_end']})
                rows.append({'檔期':project['name'],'平台':label,'廣告開始':window['start'],'廣告結束':window['end'],
                             '後台花費':float(spend),'平台訂位':float(bookings),'後台 CPA':float(spend/bookings) if bookings else None,
                             '事件核對':'已核對' if checked else '待核對'})
        if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        st.caption('本表為歷史後台實績，未加服務費與稅；上方預算答案為含費用公司支出。兩者用途不同。')
        st.download_button('下載模型每日資料',json.dumps(json_safe(projects),ensure_ascii=False,indent=2).encode('utf-8'),
                           'mori-model-daily.json','application/json',on_click='ignore')
        for check in answer.get('diagnostics',[]):
            st.caption(str(check.get('name',check.get('id','')))+'｜'+str(check.get('reason','')))
    return answer
