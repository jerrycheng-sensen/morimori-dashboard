"""Visible cost assumptions and three outcome-ratio scenarios; no Ads API reads."""
import copy
from decimal import Decimal, ROUND_HALF_UP
import pandas as pd
import streamlit as st
from mori.core import AppError
from mori.customer_mix_scenarios import compare, cost_cases, summarize, display_totals, LIMITATION
from mori.design_system import section_heading
from mori.money_display import money_text
from mori.overview_presenter import whole


def ratio(value):
    r = Decimal(str(value))
    return f'{r*100:g}%：{(1-r)*100:g}%'


def render_scenarios(answer, cfg, inputs, settings, persist, store, begin, end, snapshot):
    evidence = inputs.get('customer_segments', {})
    try:
        cases = cost_cases(evidence, inputs, cfg)
    except AppError as exc:
        st.error('分群成本來源未通過檢查：'+str(exc))
        return None
    st.divider()
    st.markdown(section_heading('新客：舊客 3:7、4:6、5:5，預算差多少？',
        '依新舊客成本重新試算；與下方歷史混投的邊際曲線分開。'), unsafe_allow_html=True)
    if not cases:
        st.warning('新舊客分群成本尚未完整載入；不以零成本或廣告名稱代替。歷史混投預算仍可在下方參考。')
        return None
    saved = settings.get('festival_model', {}).get('mix_scenario', {})
    default = saved.get('case_id', 'funnel_burden')
    by_id = {c['id']:c for c in cases}
    if default not in by_id: default = cases[0]['id']
    anchor = answer.get('decision_brief', {}).get('historical_anchor')
    scope = saved.get('scope', 'meta_proxy')
    if scope not in ('meta_proxy', 'both_platform_proxy'): scope = 'meta_proxy'
    mode = saved.get('mode', 'budget')
    if mode not in ('budget', 'bookings'): mode = 'budget'
    # The amount is an explicit scenario input, never a newly inferred optimum.
    defaults = {'budget':float(round(anchor)) if anchor else None,'bookings':1000.}
    if saved.get('amount') is not None:
        defaults[mode] = float(saved['amount'])
    with st.popover('比例情境的成本與預算假設', icon=':material/tune:', width='stretch'):
        case_id = st.selectbox('新舊客成本來源', list(by_id), index=list(by_id).index(default),
            format_func=lambda x:by_id[x]['label'], key='mix_scenario_case')
        scope = st.selectbox('試算適用範圍', ['meta_proxy', 'both_platform_proxy'],
            index=['meta_proxy', 'both_platform_proxy'].index(scope),
            format_func=lambda x:'Meta成本情境' if x == 'meta_proxy' else '雙平台成本代理假設（Google尚未校準）', key='mix_scenario_scope')
        mode = st.radio('比較方式', ['budget', 'bookings'], index=['budget', 'bookings'].index(mode),
            format_func=lambda x:'同一筆公司預算，比較訂位組數' if x == 'budget' else '同一個訂位目標，比較公司預算',
            key='mix_scenario_mode')
        amount = st.number_input('公司預算（含稅及服務費）' if mode == 'budget' else '平台轉換組數目標',
            min_value=1., value=defaults[mode],
            step=1000. if mode == 'budget' else 100., key='mix_scenario_amount_'+mode)
        if anchor and not saved:
            st.caption('預算初值沿用兩檔日均換算的本次投入基準，只作比較金額；不是Meta已證實的承接量或新舊客建議上限。')
        st.caption('雙平台情境會暫用同一組Meta成本代理Google，屬額外假設；搜尋需求不代表舊客，且未查得Google分群CPA。')
        if st.button('儲存比例情境假設', key='mix_scenario_persist', width='stretch',disabled=amount is None):
            updated = copy.deepcopy(settings)
            updated.setdefault('festival_model', {})['mix_scenario'] = {
                'case_id':case_id, 'scope':scope, 'mode':mode, 'amount':str(amount)}
            persist(updated, notice='比例情境假設已儲存；未變更廣告投放。', keep_budget_view=True)
    if amount is None:
        st.info('完整歷史投入基準暫缺。請輸入要比較的公司預算；系統不自動填入$1,000或把它當成預算建議。')
        return None
    case = {**by_id[case_id], 'scope':scope}
    result = compare(case, mode, amount, cfg, answer['customer_mix']['target_new_share'])
    result['source'] = {k:evidence.get(k) for k in ('source_library_id','sha256','since','until','imported_at','mapping_basis','returning_definition','new_definition','scope')}
    result['planning_since'], result['planning_until'] = str(begin), str(end)
    scope_label = 'Meta成本情境' if scope == 'meta_proxy' else '雙平台成本代理假設；Google尚未校準'
    st.info(scope_label+'｜'+case['label']+'。目標是訂位組數比例，預算按兩類成本另算；下表不是已達成的到店比例。')
    st.caption('採用成本（公司支出）：新客代理 '+money_text(case['new_cpa'],'google')+'／組；舊客 '+money_text(case['returning_cpa'],'google')+'／組。'+case['basis'])
    rows = []
    for r in result['rows']:
        display = display_totals(r)
        total, new = display['bookings'], display['new_bookings']
        rows.append({'新客：舊客組數':ratio(r['target_new_share'])+('（本次目標）' if r['selected'] else ''),
            '公司總預算':money_text(display['budget'],'meta'), '平台轉換情境':whole(total)+' 組',
            '新客組數目標':whole(new)+' 組', '舊客組數目標':whole(total-new)+' 組',
            '新客預算':money_text(display['new_cash'],'meta'), '舊客預算':money_text(display['returning_cash'],'meta'),
            '平均CPA':money_text(r['average_cpa'],'google'), '新客預算占比':f"{float(r['new_budget_share']):.1%}",
            '利潤估值（8%基準）' if Decimal(cfg['margin']) == Decimal('.08') else '利潤估值':money_text(r['profit_estimate'],'meta')})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    st.caption(LIMITATION+' 新客占比提高時，若新客成本較高，相同預算能帶來的轉換會減少；不是把預算直接切成3:7、4:6或5:5。')
    st.caption('規劃日期只標示這次情境的走期；這張表沒有以天數推算搜尋需求、觸及或季節量體。')
    if any(not r['finance_in_scope'] for r in result['rows']):
        st.warning('部分情境超出200萬元財務假設範圍，該列不提供利潤估值；不是可投入金額的背書。')
    st.warning('這是待實投校準的情境：假設未來能分開調配新舊客、代理成本可沿用。混投組合內不能直接指定分群花費；擴量、頻次與季節可能讓CPA上升，因此下表不支持一次投入全部預算或宣稱保證達標。')
    with st.expander('細節｜來源實績、試算公式與未知資料'):
        st.caption('匯出來源 '+str(evidence.get('since'))+' — '+str(evidence.get('until'))+'；僅所選再行銷組合，不是完整感謝祭走期。購買次數欄位計算，不採通用「成果」。')
        st.caption(evidence.get('returning_definition',''))
        st.caption(evidence.get('new_definition',''))
        labels = {'existing':'既有顧客','prospecting':'非既有顧客代理','unknown':'未知（不併入新舊客成本）'}
        names = {'thanksgiving':'感謝祭所選五區組合','taozhu':'桃竹所選再行銷組合'}
        summary = summarize(evidence,cfg)
        st.dataframe(pd.DataFrame([{'資料範圍':names.get(r['cohort'],r['cohort']), '分群':labels[r['segment']],
            '媒體花費':money_text(r['media'],'meta'), '公司支出':money_text(r['cash'],'google'),
            '購買次數（已填列）':whole(r['known_purchases']), '購買空白列數':r['missing_purchase_rows'],
            '公司CPA':money_text(r['cash_cpa'],'google') if r['cash_cpa'] is not None else '未確認'} for r in summary]), hide_index=True, width='stretch')
        st.write('加權CPA＝新客組數占比×新客CPA＋舊客組數占比×舊客CPA。固定預算時：預估組數＝預算÷加權CPA。固定組數時：預算＝目標組數×加權CPA。')
        st.caption('顯示整數組數與預算時，舊客欄採總額扣除新客欄，確保分項等於總數；下載與保存保留未四捨五入的原值。')
        st.caption('新客預算＝新客組數×新客CPA；舊客同理。利潤估值＝平台轉換×未取消比例×每組人數×客單價×費用後淨利率；不再扣廣告費。平台歸因可能重複，不是已驗證新增獲利。')
        if case['id'] == 'funnel_burden':
            st.caption('新客漏斗來源 '+str(case.get('source_since'))+' — '+str(case.get('source_until'))+'；舊客來源 '+str(case.get('returning_since'))+' — '+str(case.get('returning_until'))+'。全部漏斗費用負擔並非首次來客CAC，不是新客成本上界。')
        chosen = next(r for r in result['rows'] if r['selected'])
        st.caption('本情境的新／舊客組數相對樣本轉換量：'+str(round(float(chosen['new_scale_vs_sample']),2))+' 倍／'+str(round(float(chosen['returning_scale_vs_sample']),2))+' 倍；只是規模比較，沒有證實能同比例擴量。')
    if store is not None and st.button('保存本次比例情境', key='mix_scenario_save_forecast'):
        from mori.festival_plans import make_record, save_record
        selected = next(r for r in result['rows'] if r['selected'])
        point = {**selected, 'planning_basis':'fixed_cost_sensitivity',
            'revenue':str(Decimal(selected['bookings'])*Decimal(cfg['ticket'])*Decimal(cfg['party_size'])*(1-Decimal(cfg['cancel_rate']))),
            'target_new_groups':selected['new_bookings'], 'target_returning_groups':selected['returning_bookings'],
            'scenario_details':result}
        record = make_record(point, scope_label+' '+ratio(selected['target_new_share']), cfg, begin, end,
            answer.get('training_ids',[]), snapshot.get('updated_at'))
        try:
            save_record(store, record)
            st.success('已保存當時比例、預算、新舊客CPA來源與假設；與歷史混投預測分開。')
        except AppError as exc: st.error(str(exc))
    return result
