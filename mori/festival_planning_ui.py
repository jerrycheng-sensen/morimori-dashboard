"""Decision-first mixed-history references, with target groups visibly separate."""
import hashlib
import json
import pandas as pd
import streamlit as st
from mori.design_system import section_heading
from mori.festival_decision import LABELS, decision_items
from mori.money_display import money_text
from mori.overview_presenter import whole


def render_mixed(answer, cfg, begin, end, projects, snapshot, settings, store):
    from mori.festival_decision_ui import card_point, export_report, saved_plans
    share=float(answer['customer_mix']['target_new_share'])
    st.markdown(section_heading('下一檔，預算可從哪裡開始？',
        f'歷史混投規劃版｜總量可估，新客{share:.0%}、舊客{1-share:.0%}的達成成本尚待校準。'), unsafe_allow_html=True)
    st.caption(f'先用已選檔期的混投實績做本次決策；新客{share:.0%}、舊客{1-share:.0%}另列下一檔組數目標，尚未證明成本與比例可達。')
    if answer.get('status') == 'missing':
        st.caption('來源未完整取得，尚不能進行雙平台曲線校準；不表示兩檔歷史都未通過回測。')
    else:
        st.caption('實際通過曲線校準：'+str(len(answer.get('training_ids',[])))+'／'+str(len(projects))+' 檔；未通過的曲線不混入加碼預估，已核對實績仍可作投入基準。')
    from mori.festival_recommendation_ui import render_brief
    render_brief(answer)
    with st.container(key='festival_planning_cards'):
        left, right = st.columns(2)
    sweet = answer.get('validation_start')
    with left:
        card_point('效率驗證起點', sweet,
            '邊際CPA '+money_text(sweet['target_marginal_cpa'],'meta')+' 的管理情境；先分批投放驗證，非唯一甜蜜點。' if sweet else '最低管理檔位尚無可用交點。',
            tag_override='模型外推，待驗證' if sweet and sweet.get('extrapolated') else '管理情境，非唯一最佳點')
    with right:
        card_point('加碼上限情境', answer.get('ceiling'),
            '新增訂位的邊際CPA觸及 '+money_text(cfg['reference_cpa'],'meta')+' 的試算交點；須分段驗證。',
            True, tag_override='模型外推，待實投驗證' if (answer.get('ceiling') or {}).get('extrapolated') else '混投歷史情境')
    warnings=[]
    if not sweet: warnings.append(answer.get('reason') or answer.get('efficiency_reason') or '歷史曲線尚未通過校準。')
    if not answer.get('ceiling'): warnings.append(answer.get('ceiling_reason') or answer.get('reason') or '尚無可驗證的上限交點。')
    for warning in dict.fromkeys(warnings):st.warning(warning)
    st.caption(f"金額為含設定稅率、服務費的公司支出。利潤估值＝平台轉換×{1-float(cfg['cancel_rate']):.0%}×{cfg['party_size']}人×{money_text(cfg['ticket'],'meta')}×{float(cfg['margin']):.0%}；淨利率已含廣告成本，不再扣一次。這不是已證實的新增獲利。")
    st.markdown(section_heading('分段加碼：哪個效率界線適合這次投資？',
        '邊際CPA是再增加一組訂位的估計成本，與整檔平均CPA不同；各檔位是可比較情境。'),unsafe_allow_html=True)
    tiers=[]
    for tier in answer.get('milestones',[]):
        p=tier.get('point')
        if not p:
            tiers.append({'邊際CPA界線':money_text(tier['target_marginal_cpa'],'meta'),'依據':tier.get('reason')})
            continue
        tiers.append({'邊際CPA界線':money_text(tier['target_marginal_cpa'],'meta'),
            '公司總支出':money_text(p['budget'],'meta'),'平台訂位估計':whole(p['bookings'])+' 組',
            '平均CPA':money_text(p['average_cpa'],'meta'),'比前檔位多投':money_text(p['additional_cash'],'meta') if p.get('additional_cash') is not None else '起點',
            '增加訂位估計':whole(p['additional_bookings'])+' 組' if p.get('additional_bookings') is not None else '起點',
            '區間加碼CPA':money_text(p['interval_additional_cpa'],'meta') if p.get('interval_additional_cpa') is not None else '起點',
            '利潤估值':money_text(p['profit_estimate'],'meta'),
            '依據':'超出歷史強度，須實投驗證' if p.get('extrapolated') else '歷史投放強度內的模型估計'})
    if tiers:st.dataframe(pd.DataFrame(tiers),hide_index=True,width='stretch')
    st.divider()
    st.markdown(section_heading('這個方案，需達成多少新舊客組數？',
        '以下為目標分解，並非從歷史資料辨識出的新舊客預測。'), unsafe_allow_html=True)
    rows = []
    for p in [t['point'] for t in answer.get('milestones',[]) if t.get('point')]:
        from mori.festival_planning import display_groups
        total,new,returning=display_groups(p)
        rows.append({'預算方案':p['decision'], '公司總支出':money_text(p['budget'],'meta'),
            '整體平台轉換估計':whole(total)+' 組',
            '新客組數目標':whole(new)+' 組',
            '舊客組數目標':whole(returning)+' 組',
            '平均CPA':money_text(p['average_cpa'],'meta')})
    if rows: st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    st.caption('營運最終目標是到店組數；本階段依你的決定，以Meta網站購買＋Google預約類別的轉換數做規劃，可能跨平台重複歸因。尚未導入inline實績。')
    if answer.get('curve'):
        from mori.chart_exports import render_chart
        data=[{'公司總支出':p['budget'],'CPA':p[field],'指標':label,
               '依據':'模型外推' if p.get('extrapolated') else '歷史強度內'}
              for p in answer['curve'] for field,label in [('average_cpa','平均CPA'),('marginal_cpa','邊際CPA')]
              if p.get(field) is not None]
        st.markdown(section_heading('加碼之後，新增訂位是否越來越貴？',
            '歷史混投反應曲線；虛線為外推，並未套用已驗證的新舊客取得成本。'), unsafe_allow_html=True)
        render_chart(spec={'height':300,'layer':[
            {'data':{'values':data},'mark':{'type':'line','clip':True,'strokeWidth':2.5},'encoding':{
                'x':{'field':'公司總支出','type':'quantitative','axis':{'format':'$,.0f'}},
                'y':{'field':'CPA','type':'quantitative','scale':{'domain':[0,float(cfg['reference_cpa'])*1.5]}},
                'color':{'field':'指標','scale':{'domain':['平均CPA','邊際CPA'],'range':['#a48652','#17421E']}},
                'strokeDash':{'field':'依據','scale':{'domain':['歷史強度內','模型外推'],'range':[[1,0],[5,4]]}}}},
            {'data':{'values':[{'管理門檻':t['target_marginal_cpa']} for t in answer.get('milestones',[])]},
             'mark':{'type':'rule','strokeDash':[4,4],'color':'#9f604c'},'encoding':{'y':{'field':'管理門檻','type':'quantitative'}}}],
            'config':{'font':'Microsoft JhengHei','view':{'stroke':None},'axis':{'labelFontSize':16,'titleFontSize':17}}},width='stretch')
    from mori.planning_sources_ui import render_sources
    render_sources(answer.get('planning_context',{}))
    with st.expander('歷史依據、回測與模型限制'):
        for p in projects:
            st.write(p['name']+'｜'+p['ad_start']+' — '+p['ad_end'])
            st.caption('停投日 '+p.get('delivery_end',p['ad_end'])+' · 觀察至 '+p.get('observed_through',p['read_through'])+
                ' · 正式走期之後的平台回補 '+whole(p.get('observation_tail_bookings',0))+' 組（另列，不塞入無限零花費日擬合）')
        fit=answer.get('fit',{})
        st.write('曲線校準：'+fit.get('status','missing'))
        for check in fit.get('checks',[]):
            name=next((p['name'] for p in projects if p['id']==check['id']),check['id'])
            st.caption(name+'｜保留回測 '+str(check['holdout_days'])+' 天 · 標準化RMSE '+format(check['normalized_rmse'],'.1%')+'；這是誤差指標，不是預測準確率。')
        for d in answer.get('diagnostics',[]):
            st.caption(str(d.get('name',d.get('id','')))+'｜'+str(d.get('reason',d.get('status',''))))
        if answer.get('efficiency_range'):
            lo,hi=answer['efficiency_range']
            st.caption('可比較的歷史強度換算本次走期：'+money_text(lo,'meta')+' — '+money_text(hi,'meta'))
        reference=answer.get('efficiency_reference') or answer.get('efficiency')
        if reference:st.caption('原效率預算參考 '+money_text(reference['budget'],'meta')+'：歷史強度範圍內最低平均CPA的位置；若落在邊界，不能稱為唯一甜蜜點。主卡改為最低管理檔位的效率驗證起點。')
        for key,label in [('sweet','效率點'),('ceiling','加碼交點')]:
            bounds=answer.get('flight_sensitivity',{}).get(key)
            if bounds:st.caption('各檔單獨擬合的'+label+'落差：'+money_text(bounds[0],'meta')+' — '+money_text(bounds[1],'meta')+'；非信賴區間。')
        st.caption('每日花費與每日歸因轉換的關係屬觀察模型；素材、競價、促銷、星期及轉換延遲均可能影響。回測通過不等於證明加碼會產生相同成果。')
        st.caption('200萬元是目前財務假設的適用範圍，超出時不提供上限金額。新舊客成本需後續分眾投放與結果辨識校準；桃竹案可供輔助參考，不混入檔期主模型。')
    key=hashlib.sha256(json.dumps([snapshot.get('updated_at'),str(begin),str(end),cfg,answer.get('mix_cost_scenario')],sort_keys=True).encode()).hexdigest()
    from mori.report_exports import render_direct_downloads
    ids=answer.get('training_ids',[])
    render_direct_downloads(lambda:export_report(answer,cfg,begin,end,ids),key,key='festival_decision_export')
    saved_plans(store,answer,cfg,begin,end,[p for p in projects if p['id'] in ids],snapshot,settings)

