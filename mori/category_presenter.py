"""Category benchmark presentation; all figures are calculated outside the view."""
from html import escape
from decimal import Decimal
from mori.overview_presenter import whole,whole_cash,number

BLUE='#0866FF'
LABELS={'all':'全案含抽獎','without':'排除抽獎','only':'僅抽獎廣告','unknown':'名稱待核對'}


def cost(value,integer=False):
    if value is None:return '—'
    return whole_cash(value) if integer else '$'+number(value,2)


def context_html(category,project_count,days,stamp,complete):
    return ('<div class="mori-bench-context"><div><span class="mori-bench-overline">'+escape(category)+'廣告基準</span>'
        '<h2>先看平均成本，再比較投放內容</h2><p>'+str(project_count)+' 個專案 · '+str(days)+' 個專案日 · 各平台依自身走期</p></div>'
        '<div class="mori-bench-update"><span class="'+('is-ready' if complete else 'is-pending')+'">'+('資料完整' if complete else '部分資料待核對')+'</span><small>更新 '+escape(stamp)+'</small></div></div>')


def project_chips(members):
    return '<div class="mori-bench-members"><span>對標專案</span>'+''.join('<span class="mori-bench-chip">'+escape(g['name'])+'</span>' for g in members)+'</div>'


def benefit_cards(m,cpe_row,scope):
    complete=m['complete'];items=[]
    fields=[('曝光','impressions','cpm','CPM','每千次曝光成本','次'),
            ('互動','engagement','cpe','CPE','Meta · '+LABELS[scope],'次'),
            ('點擊','clicks','cpc','CPC','每次點擊成本','次'),
            ('訂位','bookings','cpa','CPA','每組平台回報訂位成本','組')]
    for title,count,key,code,note,unit in fields:
        if title=='互動' and m['platform']=='google':continue
        value=m[key];total=m[count]
        if title=='互動' and cpe_row:
            value=cpe_row['cpe'];total=cpe_row['interactions'] if cpe_row['classification_complete'] else None
        if not complete:value=total=None
        items.append('<article class="mori-bench-benefit"><header><span>'+title+'</span><span>'+code+'</span></header>'
            '<strong>'+cost(value,integer=key=='cpa')+'</strong><p>'+escape(note)+'</p>'
            '<footer><span>累計成果</span><b>'+whole(total)+' '+unit+'</b></footer></article>')
    return '<div class="mori-bench-benefits">'+''.join(items)+'</div>'


def giveaway_cards(rows,scope,complete=True):
    bykey={r['group']:r for r in rows};items=[]
    hints={'all':'全部 Meta 廣告，包含抽獎與其他素材','without':'公平對標沒有抽獎文的專案','only':'單獨觀察抽獎廣告的互動效率'}
    for key in ('all','without','only'):
        r=bykey.get(key)
        if r is None:continue
        status=r['status'];value=r['cpe'] if complete else None
        description='名稱尚未核對，暫不建立此組基準' if status=='name_unconfirmed' else '本期沒有這類廣告' if status=='no_ads' else '互動資料尚未完整' if status=='metric_missing' else '互動為零，無法計算 CPE' if status=='zero_interactions' else hints[key]
        items.append('<article class="mori-bench-cpe'+(' is-selected' if scope==key else '')+'"><header><h4>'+LABELS[key]+'</h4><span>'+('目前對標' if scope==key else 'Meta')+'</span></header>'
            '<div class="mori-bench-cpe-value">'+cost(value)+'<span>／次互動</span></div><p>'+escape(description)+'</p>'
            '<div class="mori-bench-cpe-data"><div><span>對應花費</span><b>'+whole_cash(r['spend'])+'</b></div>'
            '<div><span>互動次數</span><b>'+whole(r['interactions'])+'</b></div><div><span>廣告數</span><b>'+str(r['ad_count'])+'</b></div></div></article>')
    return '<div class="mori-bench-cpe-grid">'+''.join(items)+'</div>'


def project_table(rows):
    projects={}
    for r in rows:projects.setdefault((r['project_id'],r['currency']),{})[r['group']]=r
    if not projects:return ''
    body=''
    for (_,currency),bykey in projects.items():
        first=next(iter(bykey.values()));only=bykey.get('only',{})
        has_giveaway=(only.get('ad_count') or 0)>0
        badge=('含 '+str(only['ad_count'])+' 則抽獎廣告') if has_giveaway else '無抽獎廣告' if bykey.get('without',{}).get('classification_complete') else '名稱待核對'
        cells=''.join('<td>'+cost(bykey.get(k,{}).get('cpe'))+'</td>' for k in ('all','without','only'))
        body+='<tr><td><strong>'+escape(first['project_name'])+'</strong><small>'+escape('' if currency=='TWD' else currency)+'</small></td><td><span class="mori-bench-tag">'+badge+'</span></td>'+cells+'</tr>'
    return '<div class="mori-bench-table" tabindex="0"><table><thead><tr><th>來源專案</th><th>投放內容</th><th>全案 CPE</th><th>排除抽獎 CPE</th><th>僅抽獎 CPE</th></tr></thead><tbody>'+body+'</tbody></table></div>'
