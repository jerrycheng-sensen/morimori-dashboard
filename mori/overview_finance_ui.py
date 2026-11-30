"""Editable per-project economics, saved through the existing settings store."""
from copy import deepcopy
from decimal import Decimal
from datetime import date
from mori.core import AppError
import streamlit as st
from mori.overview_finance import project_config, finance_config


def render_finance_settings(settings, groups, selected, save_settings):
    with st.expander('本檔營收與獲利設定'):
        options=list(groups) or ['all']
        target=selected if selected!='all' else st.selectbox('設定專案',options,
            format_func=lambda k:groups[k]['name'] if k in groups else '未歸案資料',key='overview_finance_target')
        cfg=project_config(settings,target)
        group=groups.get(target)
        plans=group['plans'] if group else []
        months=[]
        if plans:
            first=date.fromisoformat(min(p['start'] for p in plans)).replace(day=1)
            last=date.fromisoformat(max(p['end'] for p in plans)).replace(day=1)
            while first<=last:
                months.append(first.strftime('%Y-%m'))
                first=date(first.year+(first.month==12),1 if first.month==12 else first.month+1,1)
        months=sorted(set(months)|set(cfg['monthly_margins']))
        st.caption('設定儲存在此專案；切換查詢日期仍沿用，其他專案分開設定。')
        modes={'unconfirmed':'請確認利潤率口徑','before_ads':'廣告前利潤率：營收 × 利潤率，再扣完整廣告成本',
               'after_ads':'廣告後淨利率：營收 × 淨利率，不重複扣廣告成本'}
        with st.form('overview_finance_form_'+target):
            a,b,c=st.columns(3)
            ticket=a.number_input('平均每人客單價',min_value=0.01,value=float(cfg['ticket']),step=50.0)
            party=b.number_input('平均每組用餐人數',min_value=0.01,value=float(cfg['party_size']),step=0.1)
            cancel=c.number_input('平均取消率（%）',min_value=0.0,max_value=100.0,value=float(cfg['cancel_rate'])*100,step=1.0)
            basis=st.selectbox('利潤率口徑',list(modes),index=list(modes).index(cfg['margin_basis']),format_func=modes.get)
            margin_source=st.selectbox('檔期淨利率來源',['manual','monthly'],index=0 if cfg['margin_source']=='manual' else 1,format_func=lambda x:'手動填入本檔確認值' if x=='manual' else '營運月份簡單平均（試算）')
            margin=st.number_input('本檔利潤率（%）',min_value=-100.0,max_value=100.0,value=float(cfg['margin'])*100,step=0.5)
            selected_months=st.multiselect('納入平均的營運月份（可排除預熱月份）',months,default=list(cfg['monthly_margins']) or months)
            monthly={}
            for month in months:
                raw=cfg['monthly_margins'].get(month)
                rate=st.number_input(month+' 淨利率（%）',min_value=-100.0,max_value=100.0,value=None if raw is None else float(raw)*100,step=0.5,placeholder='待 James 確認')
                if rate is not None:monthly[month]=str(Decimal(str(rate))/100)
            note=st.text_input('確認來源與備註',value=cfg.get('margin_note',''))
            st.caption('每月數字浮動，可於次月 20 日向 James 詢問。月份簡單平均＝各月淨利率相加 ÷ 月數；這是等權重試算，真正合併淨利率須依各月營收加權。廣告後淨利率已扣廣告成本，不再重複扣除。')
            a,b,c=st.columns(3)
            meta=a.number_input('Meta 儲值服務費（%）',min_value=0.0,max_value=100.0,value=float(cfg['meta_fee'])*100,step=0.1)
            google=b.number_input('Google 服務費（%）',min_value=0.0,max_value=100.0,value=float(cfg['google_fee'])*100,step=0.1)
            vat=c.number_input('稅率（%）',min_value=0.0,max_value=100.0,value=float(cfg['vat'])*100,step=0.1)
            st.caption('完整廣告成本＝各平台花費 ×（1＋各自服務費率）×（1＋稅率）。營收為平台歸因訂位的試算，可能重複歸因。')
            submitted=st.form_submit_button('儲存本檔設定',disabled=save_settings is None)
        if submitted:
            if margin_source=='monthly' and (not selected_months or any(month not in monthly for month in selected_months)):
                st.error('請填齊納入平均月份的淨利率；未確認月份不能當成零。')
                return
            updated=deepcopy(settings)
            ratio=lambda x:str(Decimal(str(x))/100)
            updated.setdefault('overview_economics',{})[target]=finance_config({'ticket':str(ticket),'party_size':str(party),
                'cancel_rate':ratio(cancel),'margin':ratio(margin),'margin_basis':basis,'margin_source':margin_source,
                'monthly_margins':{month:monthly[month] for month in selected_months if month in monthly},'margin_note':note,
                'meta_fee':ratio(meta),'google_fee':ratio(google),'vat':ratio(vat)})
            save_settings(updated,keep_overview_view=True)
