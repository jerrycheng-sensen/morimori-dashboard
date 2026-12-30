"""Observed inputs and explicitly conditional planning references."""
import pandas as pd
import streamlit as st
from decimal import Decimal
from mori.money_display import money_text
from mori.overview_presenter import whole


def cash(value):
    return money_text(value,'meta') if value is not None else '尚無可用估計'


def render_sources(ctx):
    with st.expander('底層依據｜舊客80%觸及、新客漏斗、六區搜尋承接'):
        st.caption('來源更新：'+str(ctx.get('source_updated_at') or '尚未更新；請按「更新模型」')+'。切換日期與篩選只使用保存資料，不重查廣告API。')
        st.markdown('**Meta舊客80%：混合再行銷成本代理**')
        st.caption('受眾規模採你提供的近兩年用餐名單截圖，日期 '+str(ctx.get('audience_provided_on') or '待確認')+'；不是即時API規模。歷史投放混有互動、瀏覽受眾，以下不是純舊客成本或可達觸及保證。')
        rows=[]
        for r in ctx.get('retention_regions',[]):
            rows.append({'地區':r['region'],'受眾規模':whole(r['audience_lower'])+' — '+whole(r['audience_upper'])+' 人',
                '80%觸及目標':whole(r['target_reach_lower'])+' — '+whole(r['target_reach_upper'])+' 人',
                '依歷史日曆平均強度':cash(r['lower_cash']),'依歷史活躍日強度':cash(r['upper_cash']),
                '成本依據':r['basis']+('（沿用先前來源）' if r.get('retained') else '')})
        if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        st.caption('兩欄金額分別採受眾下界／上界及歷史較低日曆強度／較高活躍日強度，乘本次天數與含稅費係數；是兩種強度假設，不是信賴區間。頻次＝同期間曝光÷整段不重複觸及，未加總每日觸及。歷史與新設定的半徑、年齡及混合受眾可能不同；六區不能加總當成去重人數。台南若無本地歷史，以其他地區成本代理並明示。')
        if ctx.get('retention_samples'):
            st.dataframe(pd.DataFrame([{'檔期':r['project_name'],'地區':r['region'],'期間':r['since']+' — '+r['until'],
                '媒體花費':cash(r['spend']),'曝光':whole(r['impressions']),'整段觸及':whole(r['reach']),
                '活躍天數':r['active_days'],'CPM':cash(r['cpm']),'期間頻次':round(float(r['frequency']),2),
                '資料日期':r.get('observed_at') or ctx.get('source_updated_at')} for r in ctx['retention_samples']]),hide_index=True,width='stretch')
        st.markdown('**桃竹新客投放：完整漏斗觀察成本**')
        st.caption(str(ctx.get('growth_since') or '未取得')+' — '+str(ctx.get('growth_until') or '未取得')+'｜同期間整段API，購買事件依帳號設定；活動名稱為投放代理，不是已核實首次到店。')
        labels={'awareness':'曝光','traffic':'流量','engagement':'互動','direct_conversion':'直接轉換','mixed_retargeting':'混合再行銷','unclassified':'未分類'}
        rows=[{'投放區塊':labels[r['stage']],'媒體花費':cash(r['media']),'公司支出':cash(r['cash']),
               '平台購買':whole(r['platform_purchases'])+' 組','觀察CPA（公司支出）':cash(r['cash_cpa'])} for r in ctx.get('growth',[])]
        if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        else:st.caption(ctx.get('growth_reason') or '本次尚未完整取得，不填零成本。')
        growth=ctx.get('growth',[])
        funnel=[r for r in growth if r['stage'] in ('awareness','traffic','engagement','direct_conversion')]
        direct=next((r for r in growth if r['stage']=='direct_conversion'),None)
        if funnel and direct and Decimal(direct['platform_purchases'])>0:
            spend=sum((Decimal(r['cash']) for r in funnel),Decimal(0))
            st.write('曝光＋流量＋互動＋直接轉換公司支出：'+cash(spend))
            st.caption('全部漏斗費用 ÷ 直接轉換區塊購買組數＝'+cash(spend/Decimal(direct['platform_purchases']))+'／組；這是費用負擔情境，不能稱為已證實的新客CPA，也不代表上層與再行銷沒有其他效益。')
        if ctx.get('growth_reason'):st.warning(ctx['growth_reason'])
        if ctx.get('growth_retained'):st.caption('沿用先前成功來源：'+str(ctx.get('growth_observed_at')))
        st.caption('曝光、流量、互動與直接轉換的成本均列入漏斗，不只拿直接轉換CPA代表整檔成本；各階段購買為平台歸因觀察，不把上層曝光換算成已證實的新客訂位。混合再行銷另列，不能硬歸舊客或新客。')
        st.markdown('**Google品牌搜尋：兩檔六區承接參考**')
        rows=[{'檔期':r['project_name'],'地區':r['region'],'類型':r['kind'],'來源期間':r['since']+' — '+r['until'],
            '歷史媒體花費':cash(r['historical_media']),'觀測天數':r['observed_days'],
            '本次日曆強度／補預算':cash(r['calendar_recovery_cash']),
            '本次活躍強度／100%曝光':cash(r['active_full_cash']),
            '資料狀態':r.get('reason') or 'CPC、CTR不變的條件情境'} for r in ctx.get('searches',[])]
        if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        else:st.caption('尚無可用保存快照，未以零搜尋需求代替。')
        present={r['region'] for r in ctx.get('searches',[])}
        missing=[r for r in ('新北','桃園','新竹','台中','台南','高雄') if r not in present]
        if missing:st.caption('未找到已核對品牌活動的地區：'+'、'.join(missing)+'；不表示沒有需求。')
        st.caption('歷史花費為未稅媒體實績；本次情境為含稅費公司支出。補預算＝成本×（曝光比重＋預算流失）÷曝光比重；100%曝光＝成本÷曝光比重，另假設排名限制消失。前者除來源日曆天數，後者除有曝光觀測天數，再乘規劃天數。兩種假設不同，不是可保證承接的上下界；未觀測日、季節與競價仍會改變需求。搜尋活動含同活動其他專案廣告，不當成歸案訂位；搜尋量不等於舊客人數。')
        for d in ctx.get('diagnostics',[]):st.caption(d.get('reason',''))
        st.info('承接量與歷史成本在此列出；新舊客分群成本另見上方「3:7、4:6、5:5」情境。新客完整漏斗與邊際反應尚未實測校準，主卡仍採歷史混投總曲線；不可把比例情境當成已驗證的總預算上限。')

