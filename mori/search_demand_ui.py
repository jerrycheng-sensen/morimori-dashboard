"""Render already collected Search scenarios; never fetch on navigation."""
import pandas as pd
import streamlit as st
from mori.search_demand import project
from mori.money_display import money_text


def render_search_demand(answer,days,cfg):
    rows=[r for c in answer.get('capacities',[]) if c.get('stream')=='google_brand' for r in c.get('search_scenarios',[])]
    with st.expander('Google 品牌搜尋｜補預算流失與100%曝光試算'):
        if not rows:
            st.caption('尚未保存曝光流失來源；按既有「更新模型」讀取最近完整月份。缺值不以截圖或其他月份替代。')
            return
        st.caption('依活動目前符合資格的曝光機會估算，並非市場全部搜尋量或不重複人數。成本先顯示廣告後台媒體費。')
        st.link_button('Google官方｜曝光比重定義', 'https://support.google.com/google-ads/answer/2497703?hl=zh-Hant')
        from mori.investment_model import factor
        cash_factor=factor('google',cfg)
        for r in rows:
            st.markdown('**'+r['campaign_name']+'**')
            st.caption(r['since']+' — '+r['until']+'；有曝光觀測 '+str(r['observed_days'])+'/'+str(r['reference_days'])+' 天。'+r['coverage_note'])
            data=[]
            for label,prefix,share in [('歷史實際','observed',r['impression_share']),('補回預算流失','budget_recovery',r['budget_recovery_share']),('100%曝光理論情境','full_eligibility','1')]:
                data.append({'情境':label,'曝光比重':format(float(share),'.2%'),
                    '媒體費':money_text(r[prefix+'_cost'],'google'),
                    '曝光次數':round(float(r[prefix+'_impressions'])),'點擊次數':round(float(r[prefix+'_clicks']))})
            st.dataframe(pd.DataFrame(data),hide_index=True,width='stretch')
            p=project(r,days)
            if p['status']=='conditional':
                st.caption(str(days)+'天同強度情境｜補預算媒體費 '+money_text(p['budget_recovery_cost'],'google')+'；100%曝光理論媒體費 '+money_text(p['full_eligibility_cost'],'google')+'。非保證可達。')
                from decimal import Decimal
                st.caption('換算公司支出：補預算 '+money_text(Decimal(p['budget_recovery_cost'])*cash_factor,'google')+'；100%理論情境 '+money_text(Decimal(p['full_eligibility_cost'])*cash_factor,'google')+'。')
            else:st.info('來源有未觀測日，本次不直接放大為'+str(days)+'天預算。')
        st.caption('固定CTR與CPC只是試算假設。新增競價可能更貴、點擊率可能不同；排名流失不能只靠提高每日預算消除。各活動不直接加總為去重量體，也不直接拆成新舊客。')


def export_search_rows(answer,days):
    result=[]
    for c in answer.get('capacities',[]):
        if c.get('stream')!='google_brand':continue
        for r in c.get('search_scenarios',[]):
            result.append({**r,'planning_days':days,'planning_projection':project(r,days)})
    return result
