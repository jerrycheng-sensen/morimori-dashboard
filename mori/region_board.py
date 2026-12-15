"""One row per region, with explicit figures and shares from loaded rows only."""
from decimal import Decimal
from html import escape
from mori.overview_data import metrics, divide
from mori.overview_presenter import whole, whole_cash
from mori.money_display import money_html, money_text
from mori.region_reports import summaries, REGION_ORDER

PLATFORMS = {'雙平台': None, 'Meta': 'meta', 'Google': 'google'}


def scope_rows(frame, choice='雙平台', missing_platforms=(), prepared=None):
    combined, platforms = prepared if prepared is not None else summaries(frame, missing_platforms)
    platform = PLATFORMS[choice]
    if platform is None:
        return combined
    from mori.report_exports import precision_frame
    work = precision_frame(frame[frame.platform == platform])
    totals = {currency: metrics(rows) for currency, rows in work.groupby('currency')}
    result = []
    for item in platforms:
        if item['platform'] != platform:
            continue
        total = totals.get(item['currency'], {})
        result.append({**item,
            'spend_share': divide(item['spend'], total.get('spend')) if item['complete'] else None,
            'booking_share': divide(item['bookings'], total.get('bookings')) if item['complete'] else None})
    return result


def visible_rows(rows):
    return [r for r in rows if r['region'] in REGION_ORDER[:7] or r['status'] != 'no_matching_ads']


def percent(value):
    return '—' if value is None else f'{value * 100:.1f}%'


def bar_width(value):
    return '0' if value is None else str(max(Decimal(0), min(Decimal(100), value * 100)))


def board_html(rows, choice, currency):
    platform = PLATFORMS[choice] or 'combined'
    head = '<div class="mori-region-head"><span>地區</span><span>廣告花費 · 花費占比</span><span>訂位組數 · 訂位占比</span><span>CPA</span></div>'
    content = []
    for r in visible_rows(rows):
        status = {'partial':'資料未完整', 'no_matching_ads':'無符合廣告', 'ok':''}[r['status']]
        cells = []
        for label, amount, share in [('廣告花費', money_html(r['spend'],platform), r['spend_share']),
                                      ('訂位組數', escape(whole(r['bookings']))+'<small> 組</small>' if r['bookings'] is not None else '—', r['booking_share'])]:
            cells.append('<div class="mori-region-measure"><span class="mori-region-mobile-label">'+label+'</span>'
                '<div class="mori-region-values"><strong>'+amount+'</strong><span>'+percent(share)+'</span></div>'
                '<div class="mori-region-track" aria-hidden="true"><i style="width:'+bar_width(share)+'%"></i></div></div>')
        content.append('<article class="mori-region-row"><div class="mori-region-name"><strong>'+escape(r['region'])+'</strong>'
            +('<small>'+status+'</small>' if status else '')+'</div>'+''.join(cells)
            +'<div class="mori-region-cpa"><span class="mori-region-mobile-label">CPA</span><strong>'+escape(whole_cash(r['cpa']))+'</strong></div></article>')
    return '<section class="mori-region-board" aria-label="'+escape(choice+' '+currency+' 地區成效')+'">'+head+''.join(content)+'</section>'


def board_svg(rows, choice, currency, title='', period=()):
    """Self-contained chart download mirrors every visible figure and share."""
    rows = visible_rows(rows)
    height = 190 + len(rows)*86
    text = lambda x,y,value,size=20,color='#17421E': f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}">{escape(str(value))}</text>'
    body = [text(30,40,title or '地區成效',26),text(30,72,choice+'｜'+currency+'｜'+' — '.join(map(str,period)),18,'#526a60'),
        text(30,120,'地區'),text(200,120,'廣告花費 / 占比'),text(650,120,'訂位組數 / 占比'),text(1060,120,'CPA')]
    platform = PLATFORMS[choice] or 'combined'
    for i,r in enumerate(rows):
        y=155+i*86
        body += [f'<path d="M30 {y+55}H1130" stroke="#dce5de"/>', text(30,y+15,r['region']),
            text(200,y+8,money_text(r['spend'],platform)),text(480,y+8,percent(r['spend_share']),18,'#526a60'),
            text(650,y+8,whole(r['bookings'])+(' 組' if r['bookings'] is not None else '')),text(900,y+8,percent(r['booking_share']),18,'#526a60'),text(1060,y+15,whole_cash(r['cpa']))]
        if r['status'] != 'ok':
            body.append(text(30,y+40,'資料未完整' if r['status']=='partial' else '無符合廣告',16,'#526a60'))
        for x,share,width in [(200,r['spend_share'],340),(650,r['booking_share'],330)]:
            body += [f'<rect x="{x}" y="{y+25}" width="{width}" height="8" rx="4" fill="#eef2ee"/>',
                f'<rect x="{x}" y="{y+25}" width="{float(bar_width(share))*width/100}" height="8" rx="4" fill="#17421E"/>']
    body.append(text(30,height-15,'占比以所選平台與期間的專案總量計算；全門店獨立列示。未稅花費；雙平台訂位未去重。',16,'#526a60'))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="{height}" style="font-family:Microsoft JhengHei,sans-serif"><rect width="1160" height="{height}" fill="white"/>'+''.join(body)+'</svg>'
