"""One shared CPE breakdown on project and category views."""
import streamlit as st
from mori.giveaway_metrics import giveaway_summary
from mori.category_presenter import giveaway_cards


def render_giveaway_panel(frame,scope='all',complete=True,key='project_giveaway',*,reports=None,period=None):
    rows=giveaway_summary(frame,reports=reports,period=period)
    if not rows:return
    with st.container(key=key):
        st.html('<div class="mori-bench-section-head"><h3>抽獎文對互動成本的影響</h3><p>僅 Meta · 依廣告名稱是否含「抽獎」辨識</p></div>')
        for currency in dict.fromkeys(r['currency'] for r in rows):
            if len({r['currency'] for r in rows})>1:st.markdown('#### '+currency)
            values=[r for r in rows if r['currency']==currency]
            st.html(giveaway_cards(values,scope,complete))
            unknown=next(r for r in values if r['group']=='unknown')
            if unknown['ad_days']:
                st.warning('部分 Meta 廣告名稱尚未核對；全案 CPE 可計算，排除抽獎與僅抽獎 CPE 暫不作完整基準。請重新讀取數據。')
        st.caption('全案含抽獎＝所有 Meta 廣告；排除抽獎＝移除名稱含「抽獎」的廣告及其花費／互動；僅抽獎＝只計這些廣告。CPE 均為對應花費 ÷ 對應互動次數，不平均各廣告 CPE。')
