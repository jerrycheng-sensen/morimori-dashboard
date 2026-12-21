"""One row per region, with explicit figures and shares from loaded rows only."""
from decimal import Decimal
from html import escape
from functools import lru_cache
from mori.overview_data import metrics, divide
from mori.overview_presenter import whole, whole_cash
from mori.money_display import money_html, money_text
from mori.region_reports import summaries, REGION_ORDER

PLATFORMS = {'雙平台': None, 'Meta': 'meta', 'Google': 'google'}


def scope_rows(frame, choice='雙平台', missing_platforms=(), prepared=None, *, reports=None, period=None):
    combined, platforms = prepared if prepared is not None else summaries(frame, missing_platforms, reports=reports, period=period)
    platform = PLATFORMS[choice]
    if platform is None:
        return combined
    from mori.report_exports import precision_frame
    work = precision_frame(frame[frame.platform == platform])
    totals = {currency: metrics(rows,reports=reports,period=period) for currency, rows in work.groupby('currency')}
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


ZONES = (('北區', ('新北','桃園','新竹')), ('中區', ('台中',)), ('南區', ('台南','高雄')))


def zone_groups(rows):
    index = {r['region']:r for r in rows}
    groups = [(name, [index[r] for r in regions if r in index]) for name,regions in ZONES]
    other = [r for r in visible_rows(rows) if r['region'] not in {x for _,regions in ZONES for x in regions}]
    if other:
        groups.append(('全門店與其他',other))
    return groups


def zone_total(rows):
    active=[r for r in rows if r['status']!='no_matching_ads']
    def total(field):
        values=[r.get(field) for r in active]
        return sum(values,Decimal(0)) if values and all(v is not None for v in values) else None
    spend,bookings=total('spend'),total('bookings')
    return {'spend':spend,'bookings':bookings,'cpa':divide(spend,bookings),
        'spend_share':total('spend_share'),'booking_share':total('booking_share')}


@lru_cache(maxsize=2)
def logo_data(platform):
    import base64
    from pathlib import Path
    path=Path(__file__).resolve().parents[1]/'assets'/('meta-logo.svg' if platform=='meta' else 'google-ads-logo.svg')
    data=path.read_bytes()
    if platform=='google':
        import re
        embedded=re.search(r'xlink:href="(data:image/png;base64,[^"]+)"',data.decode())
        if embedded:return embedded.group(1)
    return 'data:image/svg+xml;base64,'+base64.b64encode(data).decode()


def render_platform_switch():
    import streamlit as st
    choice=st.session_state.get('region_platform','雙平台')
    def select(label):st.session_state.region_platform=label
    # Put branding inside the native click target; never add a second logo card.
    styles=[]
    for key,logos in [('combined',('meta','google')),('meta',('meta',)),('google',('google',))]:
        urls=','.join('url("'+logo_data(p)+'")' for p in logos)
        positions='left center,right center' if key=='combined' else 'center'
        styles.append('.st-key-region_platform_'+key+' button::before{background-image:'+urls+';background-position:'+positions+';width:'+('56px' if key=='combined' else '26px')+';}')
    st.html('<style>'+''.join(styles)+'</style>')
    with st.container(key='region_platform_tabs'):
        for col,label,key in zip(st.columns(3),PLATFORMS,('combined','meta','google')):
            with col:
                st.button('Google Ads' if label=='Google' else label,key='region_platform_'+key,
                    on_click=select,args=(label,),width='stretch',type='primary' if label==choice else 'secondary')
    return choice


def _metric(label,amount,share):
    return '<div class="mori-atlas-metric"><span>'+label+'</span><strong>'+amount+'</strong><small>占專案 '+percent(share)+'</small><div class="mori-atlas-track"><i style="width:'+bar_width(share)+'%"></i></div></div>'


def board_html(rows, choice, currency):
    platform=PLATFORMS[choice] or 'combined'
    sections=[]
    for zone,parts in zone_groups(rows):
        total=zone_total(parts)
        summary='<div class="mori-atlas-summary"><div><small>廣告花費</small><strong>'+money_html(total['spend'],platform)+'</strong><span>占專案 '+percent(total['spend_share'])+'</span></div><div><small>訂位組數</small><strong>'+whole(total['bookings'])+'</strong><span>占專案 '+percent(total['booking_share'])+'</span></div><div><small>區域 CPA</small><strong>'+whole_cash(total['cpa'])+'</strong></div></div>'
        cities=[]
        for r in parts:
            status={'partial':'資料未完整','no_matching_ads':'無符合廣告','ok':''}[r['status']]
            cities.append('<article class="mori-atlas-city"><header><div><h4>'+escape(r['region'])+'</h4>'+('<small>'+status+'</small>' if status else '')+'</div><div class="mori-atlas-cpa"><small>CPA</small><strong>'+whole_cash(r['cpa'])+'</strong></div></header><div class="mori-atlas-measures">'
                +_metric('廣告花費',money_html(r['spend'],platform),r['spend_share'])
                +_metric('訂位組數',whole(r['bookings'])+('<em> 組</em>' if r['bookings'] is not None else ''),r['booking_share'])+'</div></article>')
        sections.append('<section class="mori-atlas-zone'+(' mori-atlas-other' if zone=='全門店與其他' else '')+'"><div class="mori-atlas-overview"><header class="mori-atlas-zone-heading"><h3>'+zone+'</h3><span>'+('獨立認列' if zone=='全門店與其他' else '區域合計')+'</span></header>'+summary+'</div>'+('<div class="mori-atlas-detail-label">縣市明細</div>' if zone!='全門店與其他' else '')+'<div class="mori-atlas-cities">'+''.join(cities)+'</div></section>')
    currency_label='' if currency=='TWD' else ' '+currency
    return '<div class="mori-region-board mori-atlas" aria-label="'+escape(choice+currency_label+' 地區成效')+'">'+''.join(sections)+'</div>'


def board_svg(rows, choice, currency, title='', period=()):
    """Three geographic panels with the same summaries and city figures as UI."""
    groups=zone_groups(rows)
    main=[(z,p) for z,p in groups if z!='全門店與其他']
    other=next((p for z,p in groups if z=='全門店與其他'),[])
    main_height=252+max((len(p) for z,p in main),default=0)*164
    extra_height=95+len(other)*90 if other else 0
    height=180+main_height+extra_height+65
    text=lambda x,y,value,size=20,color='#17421E':f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}">{escape(str(value))}</text>'
    currency_label='' if currency=='TWD' else '｜'+currency
    body=[text(40,52,title or '地區成效',30),text(40,94,choice+currency_label+'｜'+' — '.join(map(str,period)),18,'#526a60')]
    for j,p in enumerate(('meta','google') if choice=='雙平台' else (PLATFORMS[choice],)):
        body.append('<image x="'+str(1240+j*76)+'" y="20" width="64" height="64" href="'+logo_data(p)+'"/>')
    platform=PLATFORMS[choice] or 'combined'
    for i,(zone,parts) in enumerate(main):
        x=40+i*460; y=145; total=zone_total(parts)
        body += [f'<rect x="{x}" y="{y}" width="438" height="{main_height}" rx="20" fill="#ffffff" stroke="#dce5de"/>',
            f'<rect x="{x+1}" y="{y+1}" width="436" height="212" rx="20" fill="#eaf2e9"/>',
            text(x+24,y+42,zone,28),text(x+305,y+40,'區域合計',16),text(x+24,y+235,'縣市明細',16,'#526a60'),text(x+24,y+82,'區域投入',16,'#526a60'),text(x+24,y+116,money_text(total['spend'],platform),25),text(x+24,y+148,'花費占比 '+percent(total['spend_share']),17,'#526a60'),
            text(x+24,y+185,'訂位 '+whole(total['bookings'])+' 組 · 占比 '+percent(total['booking_share']),17),text(x+285,y+185,'CPA '+whole_cash(total['cpa']),17)]
        for k,r in enumerate(parts):
            cy=y+250+k*164
            body += [f'<path d="M{x+24} {cy}h390" stroke="#e5ebe5"/>',text(x+24,cy+35,r['region'],23),text(x+295,cy+35,'CPA '+whole_cash(r['cpa']),18),
                text(x+24,cy+70,money_text(r['spend'],platform),22),text(x+236,cy+70,whole(r['bookings'])+(' 組' if r['bookings'] is not None else ''),22),
                text(x+24,cy+100,'花費占比 '+percent(r['spend_share']),16,'#526a60'),text(x+236,cy+100,'訂位占比 '+percent(r['booking_share']),16,'#526a60')]
            for bx,share in [(x+24,r['spend_share']),(x+236,r['booking_share'])]:
                body += [f'<rect x="{bx}" y="{cy+116}" width="166" height="6" rx="3" fill="#eef2ee"/>',f'<rect x="{bx}" y="{cy+116}" width="{float(bar_width(share))*1.66}" height="6" rx="3" fill="#17421E"/>']
            if r['status']!='ok':body.append(text(x+24,cy+145,'資料未完整' if r['status']=='partial' else '無符合廣告',16,'#526a60'))
    if other:
        y=165+main_height
        body += [text(40,y+30,'全門店與其他｜獨立認列',24)]
        for i,r in enumerate(other):
            ry=y+68+i*90
            body += [text(40,ry,r['region'],22),text(290,ry,money_text(r['spend'],platform)),text(560,ry,'花費占比 '+percent(r['spend_share']),18),text(810,ry,whole(r['bookings'])+' 組 · '+percent(r['booking_share']),18),text(1220,ry,'CPA '+whole_cash(r['cpa']),18)]
    body.append(text(40,height-24,'占比以所選平台的專案總量計算；全門店不分攤。未稅花費，雙平台訂位未去重。',17,'#526a60'))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="{height}" style="font-family:Microsoft JhengHei,sans-serif"><rect width="1440" height="{height}" fill="#f3f6f2"/>'+''.join(body)+'</svg>'
