"""Compact target summary with optional calibration details."""
import copy
from datetime import date
import streamlit as st
from mori.core import AppError
from mori.customer_mix import policy, ready, REFERENCE, STREAMS

LABELS = {'meta_retention': 'Meta 再行銷', 'google_brand': 'Google 品牌搜尋', 'growth': '成長投放'}


def render_policy(settings, persist):
    p = policy(settings.get('festival_model', {}).get('customer_mix'))
    share = float(p['target_new_share'])
    a, b = st.columns(2)
    a.metric('本次帶客目標｜新客：舊客', f'{share:.0%}：{1-share:.0%}')
    b.metric('外部經營參考｜新客：舊客', '30%：70%')
    st.caption('目標為新客到店組數：舊客到店組數；目前以雙平台轉換組數規劃。30：70是結果目標，不是預算分配，也不是已查得的歷史比例。')
    st.caption('快速設定本次組數目標；下方另比較三種比例的成本情境。')
    for column, value, label in zip(st.columns(3), ('0.3','0.4','0.5'), ('新客：舊客 3:7','新客：舊客 4:6','新客：舊客 5:5')):
        if column.button(label, key='festival_mix_preset_'+value, width='stretch',
                         type='primary' if abs(share-float(value))<1e-9 else 'secondary'):
            updated = copy.deepcopy(settings)
            updated.setdefault('festival_model', {})['customer_mix'] = policy({**p,'target_new_share':value})
            persist(updated, notice=label+' 組數目標已儲存；未變更廣告投放。', keep_budget_view=True)
    with st.popover('新舊客目標與依據', icon=':material/groups:', width='stretch'):
        st.markdown('**外部參考：高端訓談新客三成、舊客七成**')
        st.caption(REFERENCE['label']+' · '+REFERENCE['published'])
        st.link_button('查看原始節目來源', REFERENCE['source'])
        st.caption(REFERENCE['scope'])
        with st.form('festival_customer_mix'):
            target = st.number_input('新客組數目標 %', min_value=0., max_value=100., value=share*100, step=5.)
            st.caption('舊客以inline近兩年實際用餐名單為分眾依據，不限會員。名單外仍可能是流失回流客；未知身分不能直接算成已驗證新客。')
            with st.expander('進階｜各類投放的新客占比校準'):
                st.caption('只有目標比例，不能推算兩類取得成本。可填入同口徑實測比例，或明確標示的規劃假設；不要以廣告名稱代替顧客身分。')
                kinds = ['unavailable', 'assumption', 'measured']
                kind = st.selectbox('校準依據', kinds, index=kinds.index(p['calibration_kind']),
                    format_func=lambda k: {'unavailable':'尚無資料','assumption':'規劃假設（非實測）','measured':'已核對顧客身分的歷史資料'}[k])
                rates = {}
                for k in STREAMS:
                    value = p['new_share_by_stream'].get(k)
                    n = st.number_input(LABELS[k]+'帶來的新客轉換組數占比 %', min_value=0., max_value=100.,
                        value=float(value)*100 if value is not None else None, step=1., key='mix_rate_'+k)
                    if n is not None: rates[k] = str(n/100)
                source = st.text_input('來源／假設說明（不填個資）', value=p['calibration_source'])
                asof = st.date_input('校準資料截止日期', value=date.fromisoformat(p['calibrated_at']) if p['calibrated_at'] else None)
            if st.form_submit_button('儲存新舊客規劃', width='stretch'):
                try:
                    changed = policy({**p, 'target_new_share': str(target/100), 'calibration_kind': kind,
                        'new_share_by_stream': rates, 'calibration_source': source, 'calibrated_at': str(asof) if asof else None})
                    updated = copy.deepcopy(settings)
                    updated.setdefault('festival_model', {})['customer_mix'] = changed
                    persist(updated, notice='新舊客規劃已儲存；預算按帶客目標重新試算。', keep_budget_view=True)
                except AppError as exc: st.error(str(exc))
    if ready(p):
        st.caption('預估依據：'+('人工規劃假設，尚非實測。' if p['calibration_kind']=='assumption' else '已核對來源的歷史新客占比；未來比例仍是推估。'))
    return p


def render_reference(answer):
    refs = answer.get('unconstrained_reference', {})
    if not any(refs.values()): return
    with st.expander('細節｜未套用新舊客目標的歷史模型參考'):
        st.caption('以下數字未符合本次新舊客目標，不是本次預算建議；尚不能由此判斷帶客比例。')
        for key, label in (('efficiency', '原平均成本最低配置'), ('efficiency_reference', '原歷史效率參考'), ('ceiling', '原邊際門檻配置')):
            point = refs.get(key)
            if point: st.write(label+'：$'+format(round(point['budget']), ',')+'；模型訂位 '+format(round(point['bookings']), ',')+' 組')

