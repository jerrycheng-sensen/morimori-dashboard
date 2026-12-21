"""Escaped, accessible overview components. No API calls or forecast values."""
from html import escape
import base64
from decimal import Decimal, ROUND_HALF_UP

from mori.money_display import money_html
from mori.overview_tables import numeric
from mori.design_system import icon_svg


def number(value, places=0):
    value = numeric(value)
    if value is None:
        return '—'
    return f'{value:,.{places}f}' if places == 0 else f'{value:,.{places}f}'.rstrip('0').rstrip('.')


def money(value, platform='combined'):
    return money_html(numeric(value), platform)


def sparkline(values):
    values = [numeric(v) for v in values]
    # Gaps are not interpolated or replaced by zero.
    if len(values) < 2 or any(v is None for v in values):
        return ''
    low, high = min(values), max(values)
    points = ' '.join(f'{i * 118 / (len(values)-1):.1f},{28 - float((v-low)/(high-low))*24 if high>low else 16:.1f}' for i,v in enumerate(values))
    return '<svg class="mori-spark" viewBox="0 0 120 32" aria-hidden="true"><polyline points="'+points+'" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/></svg>'


def whole(value):
    value=numeric(value)
    if value is None:return '—'
    rounded=value.quantize(Decimal('1'),rounding=ROUND_HALF_UP)
    return number(abs(rounded) if rounded==0 else rounded)


def whole_cash(value):
    return '—' if numeric(value) is None else '$'+whole(value)


def ring_html(title,slices,*,compact=False):
    slices=[(label,numeric(value),color) for label,value,color in slices]
    values=[value for _,value,_ in slices]
    if not values or any(value is None for value in values):
        return '<div class="mori-donut-empty">資料未完整，暫不畫占比</div>'
    if any(value<0 for value in values):
        return '<div class="mori-donut-empty">含負值，請看分平台數字</div>'
    total=sum(values,Decimal(0))
    if not total:return '<div class="mori-donut-empty">本期總量為 0</div>'
    offset=Decimal(0);rings=''
    for label,value,color in slices:
        share=value/total*100
        if share>0:
            rings+='<circle cx="110" cy="110" r="82" fill="none" stroke="'+escape(color)+'" stroke-width="28" pathLength="100" stroke-dasharray="'+str(share)+' '+str(100-share)+'" stroke-dashoffset="'+str(-offset)+'" transform="rotate(-90 110 110)"/>'
        offset+=share
    svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 220 220">'+rings+'<text x="110" y="105" text-anchor="middle" font-family="Microsoft JhengHei,sans-serif" font-size="21" fill="#526a60">'+('平台占比' if compact else '組成占比')+'</text><text x="110" y="137" text-anchor="middle" font-family="Microsoft JhengHei,sans-serif" font-size="29" fill="#17421E">100%</text></svg>'
    size=148 if compact else 260
    return '<img class="'+('mori-kpi-ring' if compact else 'mori-donut')+'" width="'+str(size)+'" height="'+str(size)+'" alt="'+escape(title+'；'+'、'.join(label+' '+number(value/total*100,1)+'%' for label,value,_ in slices))+'" src="data:image/svg+xml;base64,'+base64.b64encode(svg.encode()).decode()+'">'


def kpi(label, value, note, *, monetary=False, platform='combined', focus=False, suffix='', trend=(), rows=None, integer=False, split=None):
    if integer and value is not None:
        value=Decimal(str(value)).quantize(Decimal('1'),rounding=ROUND_HALF_UP)
        platform='meta'
    display = money(value, platform) if monetary else escape(number(value, 2)) + escape(suffix)
    values={} if split is None else {name:numeric(amount) for name,amount,_ in split}
    complete=bool(values) and all(v is not None and v>=0 for v in values.values())
    total=sum(values.values(),Decimal(0)) if complete else None
    parts=[]
    for p,name,amount,detail in rows or []:
        value=values.get(name)
        share=number(value/total*100,1)+'%' if total and value is not None else '0%' if total==0 else ''
        hint=' · '.join(v for v in [detail,share] if v)
        parts.append('<div class="mori-kpi-platform-row '+escape(p)+'"><span>'+escape(name)+'</span><div><strong>'+escape(str(amount))+'</strong>'+('<small>'+escape(hint)+'</small>' if hint else '')+'</div></div>')
    breakdown='<div class="mori-kpi-platforms">'+''.join(parts)+'</div>' if parts else ''
    if split is not None:
        breakdown='<div class="mori-kpi-breakdown">'+ring_html(label,split,compact=True)+breakdown+'</div>'
    return ('<article class="mori-overview-card mori-stat'+(' is-primary' if focus else '')+'">'
            '<div class="mori-stat-top"><span>'+escape(label)+'</span>'+icon_svg('budget' if monetary else 'chart')+'</div>'
            '<strong class="mori-stat-value">'+display+'</strong>'+breakdown+'<div class="mori-stat-bottom"><span>'+'<br>'.join(escape(line) for line in note.split('\n'))+'</span>'+sparkline(trend)+'</div></article>')


def allocation(meta, google, *, budget=None, spend=None, period_complete=False):
    meta, google = numeric(meta), numeric(google)
    total = meta + google if meta is not None and google is not None else None
    fraction = float(meta / total * 100) if total and total > 0 else 0
    legend = ''.join('<div class="mori-allocation-row"><span><i class="'+kind+'"></i>'+label+'</span><strong>'+money(value, platform)+' <small>'+('—' if total is None else number(value / total * 100 if total else 0,1)+'%')+'</small></strong></div>'
        for label,value,kind,platform in [('Meta',meta,'meta','meta'),('Google Ads',google,'google','google')])
    budget, spend = numeric(budget), numeric(spend)
    extra = ''
    if budget is not None and budget > 0 and spend is not None:
        pct = spend / budget * 100
        clamped = max(0, min(100, float(pct)))
        extra = ('<div class="mori-budget-summary"><span>'+('整檔預算進度' if period_complete else '查詢花費占預算')+'</span>'
            '<strong class="'+('is-over' if pct>100 else '')+'">'+number(pct,2)+'%</strong></div>'
            '<div class="mori-budget-track"><i style="width:'+str(clamped)+'%"></i></div>'
            '<div class="mori-budget-foot"><span>核准預算 '+money(budget)+'</span><span>'+('超出 ' if spend>budget else '差額 ')+money(abs(budget-spend))+'</span></div>')
    return ('<section class="mori-allocation" aria-label="平台花費配置"><div class="mori-panel-kicker">BUDGET ALLOCATION</div>'
        '<h3>預算花在哪裡</h3><div class="mori-donut-layout">'+donut(meta,google)+'<div>'+legend+'</div></div>'+extra+'</section>')


def platform_card(label, platform, m, spend_share):
    brand = 'M' if platform == 'meta' else 'G'
    return ('<article class="mori-platform-card"><header><span class="mori-platform-brand '+platform+'">'+brand+'</span>'
        '<div><h3>'+escape(label)+'</h3><span>占總投入 '+number(spend_share,1)+'%</span></div>'
        '<strong>'+money(m['spend'],platform)+'</strong></header><div class="mori-platform-stats">'
        '<div><span>平台回報訂位</span><strong>'+whole(m['bookings'])+'</strong></div>'
        '<div><span>每筆訂位 CPA</span><strong>'+whole_cash(m['cpa'])+'</strong></div>'
        '<div><span>廣告曝光</span><strong>'+number(m['impressions'])+'</strong></div></div></article>')


def effect_card(kind, label, value, spend, share, first, second, *, empty=False):
    return ('<article class="mori-effect-card'+(' is-empty' if empty else '')+'"><div class="mori-effect-top"><h3>'+escape(kind)+'</h3>'
        '<span>'+('未投放' if empty else number(share,1)+'% 預算')+'</span></div>'
        '<strong>'+('—' if empty else escape(number(value,2)))+'</strong><p>'+escape('本期沒有此類廣告' if empty else label)+'</p>'
        '<div class="mori-effect-footer"><span>'+escape(first)+'</span><span>'+escape(second)+'</span></div></article>')


def basic_card(row):
    observed = row['花費'] is not None
    return ('<article class="mori-basic-card"><div><span class="mori-panel-kicker">EXISTING DEMAND</span><h3>'+escape(row['基本需求來源'])+'</h3>'
        '<p>'+escape('已辨識投放實績' if observed else '本次尚未辨識到符合廣告')+'</p></div>'
        '<div class="mori-basic-stats"><div><span>已投入</span><strong>'+money(row['花費'])+'</strong></div>'
        '<div><span>平均每日投入</span><strong>'+money(row['平均每日花費'])+'</strong></div>'
        '<div><span>訂位 CPA</span><strong>'+whole_cash(row['CPA'])+'</strong></div></div></article>')


def donut(meta,google):
    if meta is None or google is None:
        return '<div class="mori-donut-empty">平台花費未完整，暫不畫占比</div>'
    total=meta+google
    if total<=0:return '<div class="mori-donut-empty">本期沒有廣告花費</div>'
    share=float(meta/total*100)
    svg=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 220 220">'
        '<circle cx="110" cy="110" r="82" fill="none" stroke="#D99A00" stroke-width="32"/>'
        '<circle cx="110" cy="110" r="82" fill="none" stroke="#0866FF" stroke-width="32" pathLength="100" stroke-dasharray="'+str(share)+' '+str(100-share)+'" transform="rotate(-90 110 110)"/>'
        '<text x="110" y="105" text-anchor="middle" font-family="Microsoft JhengHei,sans-serif" font-size="17" fill="#355241">平台花費</text><text x="110" y="130" text-anchor="middle" font-family="Microsoft JhengHei,sans-serif" font-size="17" fill="#355241">100%</text></svg>')
    return '<img class="mori-donut" width="220" height="220" alt="Meta '+number(share,1)+'%，Google '+number(100-share,1)+'%" src="data:image/svg+xml;base64,'+base64.b64encode(svg.encode()).decode()+'">'


def outcome_card(kind,label,value,share,items,empty=False):
    if empty:return effect_card(kind,'',None,None,None,'','',empty=True)
    primary=whole(value) if '訂位' in label else number(value,2)
    def render(items):return ''.join('<div><span>'+escape(label)+'</span><strong>'+escape(str(value))+'</strong>'+('<small>'+escape(hint)+'</small>' if hint else '')+'</div>' for label,value,hint in items)
    return ('<article class="mori-outcome-card"><header><h4>'+escape(kind)+'</h4><span>花費占平台 '+number(share,1)+'%</span></header>'
        '<div class="mori-outcome-primary"><span>核心指標 · '+escape(label)+'</span><strong>'+primary+'</strong></div>'
        '<div class="mori-outcome-metrics">'+render(items[:6])+'</div><details class="mori-outcome-more"><summary>更多指標 · CTR、CPM 與平台明細</summary><div class="mori-outcome-metrics">'+render(items[6:])+'</div></details></article>')


def composition_card(title, slices, *, monetary=False):
    """Keep raw attributed conversions for shares; round only displayed booking counts."""
    slices=[(label,numeric(value),color) for label,value,color in slices]
    complete=bool(slices) and all(value is not None for _,value,_ in slices)
    total=sum((value for _,value,_ in slices),Decimal(0)) if complete else None
    valid=complete and all(value>=0 for _,value,_ in slices)
    def display(value,platform='combined'):
        return money(value,platform) if monetary else escape(whole(value))
    legend=''
    for label,value,color in slices:
        pct=number(value/total*100,1)+'%' if valid and total else ('0%' if total==0 and valid else '—')
        legend+='<div><span><i style="--slice:'+escape(color)+'"></i>'+escape(label)+'</span><strong title="未四捨五入 '+escape(str(value) if value is not None else '未取得')+'">'+display(value,'meta' if label=='Meta' else 'google' if label=='Google Ads' else 'combined')+'</strong><small>'+pct+'</small></div>'
    return ('<article class="mori-composition-card"><h4>'+escape(title)+'</h4><strong class="mori-composition-total">'+display(total)+'</strong>'
            '<div class="mori-composition-body">'+ring_html(title,slices)+'<div class="mori-composition-legend">'+legend+'</div></div></article>')


def compositions(frame, missing, *, budget=None, spend=None, period_complete=False, reports=None, period=None):
    from mori.overview_data import metrics,activity_type
    data={p:metrics(frame[frame.platform==p],reports=reports,period=period) for p in ('meta','google')}
    def platform_slices(field):
        return [(label,None if missing[p] else data[p][field],color) for p,label,color in
                [('meta','Meta','#0866FF'),('google','Google Ads','#D99A00')]]
    cards=[composition_card('廣告花費 · 雙平台',platform_slices('spend'),monetary=True),
           composition_card('廣告訂位 · 雙平台',platform_slices('bookings'))]
    for platform,title,kinds,colors in [
        ('meta','Meta 訂位 · 四大核心',['曝光','流量','互動','轉換'],['#ABC9FF','#64A0FF','#0866FF','#18418D']),
        ('google','Google 訂位 · 活動類型',['搜尋','PMAX'],['#D99A00','#F2C85C'])]:
        part=frame[frame.platform==platform].copy()
        part['_type']=[activity_type(r) for r in part.to_dict('records')]
        extras=sorted(set(part['_type'])-set(kinds))
        slices=[]
        for i,kind in enumerate(kinds+extras):
            scope=part[part['_type']==kind]
            value=None if missing[platform] else (Decimal(0) if scope.empty else metrics(scope)['bookings'])
            slices.append((kind,value,colors[i] if i<len(colors) else '#8B998F'))
        cards.append(composition_card(title,slices))
    # Reuse the existing reconciled budget progress without retaining its oversized chart.
    progress=allocation(data['meta']['spend'],data['google']['spend'],budget=budget,spend=spend,period_complete=period_complete)
    marker=progress.find('<div class="mori-budget-summary">')
    progress=progress[marker:-len('</section>')] if marker>=0 else ''
    return ('<section class="mori-composition-section"><header><h3>花費與訂位組成</h3><span>同一專案 · 同一查詢期間</span></header>'
            '<div class="mori-composition-grid">'+''.join(cards)+'</div>'+progress+
            '<p class="mori-composition-note">訂位為平台回報；雙平台合計可能重複歸因。分類包含待分類／其他，缺值不畫成零。</p></section>')

