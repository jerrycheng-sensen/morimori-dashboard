"""A decision statement with history, management choices and extrapolation apart."""
import pandas as pd
import streamlit as st
from mori.design_system import section_heading
from mori.money_display import money_text
from mori.overview_presenter import whole


def cash(v):return money_text(v,'meta') if v is not None else '尚無有效估計'


def render_brief(answer):
    brief=answer.get('decision_brief',{})
    band=brief.get('priority_budget_band')
    if not band:return
    st.markdown(section_heading('本次建議｜先規劃多少，何時再加碼？',
        '以下為有歷史依據的管理建議，非已證實的唯一甜蜜點。'),unsafe_allow_html=True)
    st.success('優先規劃 '+cash(band[0])+' — '+cash(band[1])+'；建議先編 '+cash(brief['initial_budget'])+'，依成效分批釋出。')
    st.caption('下緣＝已完成檔期合併的日均公司支出×本次天數；上緣＝最低邊際CPA管理檔位交點。兩檔都作投入基準，未通過回測的一檔不硬加入加碼反應曲線。')
    rows=[{'決策層級':'優先規劃帶','公司支出':cash(band[0])+' — '+cash(band[1]),'如何使用':'沿用歷史混投結構，先分批執行；不是一次投入承諾或統計最佳區間。'}]
    limit=brief.get('historical_intensity_limit')
    if limit:
        rows.append({'決策層級':'歷史日強度換算界線','公司支出':cash(limit['budget']),
            '如何使用':'邊際CPA約 '+cash(limit['marginal_cpa'])+'；是最高已觀測日強度×本次天數，並非已有同天數全額實投。跨過後需新資料驗證。'})
    if answer.get('ceiling'):
        rows.append({'決策層級':'高額加碼外推界線','公司支出':cash(answer['ceiling']['budget']),
            '如何使用':'邊際CPA約 '+cash(answer['ceiling']['marginal_cpa'])+'；目前不能直接核准為整檔可穩定投完或保證不虧損的金額。'})
    st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
    st.caption(brief['release_rule'])
    with st.expander('兩檔實績如何支持這個建議？'):
        st.dataframe(pd.DataFrame([{'檔期':r['name'],'期間':r['since']+' — '+r['until'],
            '日曆天數':r['calendar_days'],'歷史公司支出':cash(r['cash']),
            '平台訂位':whole(r['bookings'])+' 組' if r['bookings'] is not None else '待確認',
            '歷史平均CPA':cash(r['average_cpa']),'同日均換算本次預算':cash(r['equivalent_budget']),
            '用途':'投入基準＋加碼曲線' if r['curve_included'] else '投入基準；曲線未通過回測' if r['eligible_for_anchor'] else r['reason'],
            '成本觀察至':r['observed_through']} for r in brief.get('historical_rows',[])]),hide_index=True,width='stretch')
        st.caption(brief['basis'])
        st.caption(brief['scope_note'])
        st.caption('金額含設定稅費，保留整段API成本與歸案轉換口徑；不將跨平台轉換說成去重人數。不混入走期後有新增投放的成本，不以未成熟或缺事件的檔期當完整基準。')
    with st.expander('向大哥說明：為什麼不是預算放大100倍，成果也放大100倍？'):
        st.write('建議本次先編 '+cash(brief['initial_budget'])+'，優先區間 '+cash(band[0])+' — '+cash(band[1])+'。兩檔歷史提供投入基準，再用通過回測的曲線檢查加碼成本。')
        for t in answer.get('milestones',[]):
            p=t.get('point')
            if p and p.get('interval_additional_cpa') is not None:
                st.write('推進到邊際CPA '+cash(t['target_marginal_cpa'])+'：比前一檔位多投 '+cash(p['additional_cash'])+'，估計多 '+whole(p['additional_bookings'])+' 組，這一段平均追加成本 '+cash(p['interval_additional_cpa'])+'／組。')
        st.caption('越往後推，新增訂位越貴、同額預算買到的組數越少；這是模型呈現的邊際遞減。是否真的可達，要逐段用實投校準。高額外推界線是停止擴張的管理參考，並非市場絕對容量或獲利保證。')
