"""Editable per-project economics, saved through the existing settings store."""
from copy import deepcopy
from decimal import Decimal
import streamlit as st
from mori.overview_finance import project_config, finance_config


def render_finance_settings(settings, groups, selected, save_settings):
    with st.expander('本檔營收與獲利設定'):
        options=list(groups) or ['all']
        target=selected if selected!='all' else st.selectbox('設定專案',options,
            format_func=lambda k:groups[k]['name'] if k in groups else '未歸案資料',key='overview_finance_target')
        cfg=project_config(settings,target)
        st.caption('設定儲存在此專案；切換查詢日期仍沿用，其他專案分開設定。')
        modes={'unconfirmed':'請確認利潤率口徑','before_ads':'廣告前利潤率：營收 × 利潤率，再扣完整廣告成本',
               'after_ads':'廣告後淨利率：營收 × 淨利率，不重複扣廣告成本'}
        with st.form('overview_finance_form_'+target):
            a,b,c=st.columns(3)
            ticket=a.number_input('平均每人客單價',min_value=0.01,value=float(cfg['ticket']),step=50.0)
            party=b.number_input('平均每組用餐人數',min_value=0.01,value=float(cfg['party_size']),step=0.1)
            cancel=c.number_input('平均取消率（%）',min_value=0.0,max_value=100.0,value=float(cfg['cancel_rate'])*100,step=1.0)
            basis=st.selectbox('利潤率口徑',list(modes),index=list(modes).index(cfg['margin_basis']),format_func=modes.get)
            margin=st.number_input('本檔利潤率（%）',min_value=-100.0,max_value=100.0,value=float(cfg['margin'])*100,step=0.5)
            a,b,c=st.columns(3)
            meta=a.number_input('Meta 儲值服務費（%）',min_value=0.0,max_value=100.0,value=float(cfg['meta_fee'])*100,step=0.1)
            google=b.number_input('Google 服務費（%）',min_value=0.0,max_value=100.0,value=float(cfg['google_fee'])*100,step=0.1)
            vat=c.number_input('稅率（%）',min_value=0.0,max_value=100.0,value=float(cfg['vat'])*100,step=0.1)
            st.caption('完整廣告成本＝各平台花費 ×（1＋各自服務費率）×（1＋稅率）。營收為平台歸因訂位的試算，可能重複歸因。')
            submitted=st.form_submit_button('儲存本檔設定',disabled=save_settings is None)
        if submitted:
            updated=deepcopy(settings)
            ratio=lambda x:str(Decimal(str(x))/100)
            updated.setdefault('overview_economics',{})[target]=finance_config({'ticket':str(ticket),'party_size':str(party),
                'cancel_rate':ratio(cancel),'margin':ratio(margin),'margin_basis':basis,
                'meta_fee':ratio(meta),'google_fee':ratio(google),'vat':ratio(vat)})
            save_settings(updated,keep_overview_view=True)
