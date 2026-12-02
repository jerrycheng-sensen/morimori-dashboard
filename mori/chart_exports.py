"""Download the displayed chart, lazily, without re-reading advertising APIs."""
import base64
from copy import deepcopy
import hashlib
from html import escape, unescape
import io
import json
import re
import inspect
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def register_fonts():
    import vl_convert as vlc
    for directory in ("/usr/share/fonts/opentype/noto", "/usr/share/fonts/truetype/noto"):
        if Path(directory).is_dir():vlc.register_font_directory(directory)
from mori.report_exports import exact


def raster_bytes(source,kind='PNG',svg=False):
    import vl_convert as vlc
    from PIL import Image
    register_fonts()
    if svg:
        png=vlc.svg_to_png(source,scale=2)
    else:
        spec=deepcopy(source);spec['width']=1200
        def fonts(value):
            if isinstance(value,dict):return {k:fonts(v) for k,v in value.items()}
            if isinstance(value,list):return [fonts(v) for v in value]
            return 'Microsoft JhengHei, Noto Sans CJK TC, sans-serif' if value=='Microsoft JhengHei' else value
        spec=fonts(spec)
        def legend(value):
            if isinstance(value,dict):
                color=value.get('encoding',{}).get('color')
                if isinstance(color,dict) and color.get('legend') is None and color.get('field'):
                    color['legend']={'title':None,'orient':'top','labelFontSize':18}
                for v in value.values():legend(v)
            elif isinstance(value,list):
                for v in value:legend(v)
        legend(spec)
        spec['autosize']={'type':'pad','contains':'padding'}
        # Export is self-contained, never resolve URLs or external data.
        def local(value):
            if isinstance(value,dict):
                if 'url' in value:raise ValueError('圖片匯出僅接受已載入資料。')
                for v in value.values():local(v)
            elif isinstance(value,list):
                for v in value:local(v)
        local(spec)
        png=vlc.vegalite_to_png(spec,scale=2,allowed_base_urls=[])
    if kind=='PNG':return png
    image=Image.open(io.BytesIO(png)).convert('RGBA')
    canvas=Image.new('RGB',image.size,'white');canvas.paste(image,mask=image.getchannel('A'))
    buffer=io.BytesIO();canvas.save(buffer,format='JPEG',quality=95);return buffer.getvalue()


def image_download(source,key,svg=False,label='下載圖表圖片',inline=False):
    import streamlit as st
    from contextlib import nullcontext
    with nullcontext() if inline else st.popover(label,icon=':material/image:',width='content'):
        kind=st.radio('圖片格式',['PNG','JPG'],horizontal=True,key=key+'_format')
        st.caption('依目前圖表資料產生高解析圖片；含平均線與標示。字型依伺服器可用字型。')
        digest=hashlib.sha256((source if svg else json.dumps(source,sort_keys=True)).encode()).hexdigest()
        if st.button('產生圖片',key=key+'_prepare'):
            try:
                data=raster_bytes(source,kind,svg)
                st.session_state[key+'_image']=((digest,kind),data)
            except Exception:
                st.error('圖片暫時無法產生，請重新整理後重試；原圖與資料保留。')
        cached=st.session_state.get(key+'_image')
        if cached and cached[0]==(digest,kind):
            st.download_button('下載 '+kind,cached[1],key+'.'+kind.lower(),'image/png' if kind=='PNG' else 'image/jpeg',key=key+'_save',on_click='ignore')


def render_chart(data=None,spec=None,**kwargs):
    import streamlit as st
    # Keep the native renderer and its responsive sizing.
    st.vega_lite_chart(data=data,spec=spec,**kwargs)
    export=deepcopy(spec or {})
    if data is not None:
        rows=data.to_dict('records') if hasattr(data,'to_dict') else data
        export['data']={'values':exact(rows)}
    export=exact(export)
    caller=inspect.currentframe().f_back
    location=caller.f_code.co_filename.rsplit('/',1)[-1]+str(caller.f_lineno)
    digest=hashlib.sha256((location+json.dumps(export,sort_keys=True)).encode()).hexdigest()[:16]
    image_download(export,'chart_'+digest)


def panel_downloads(html,key):
    """Export ring plus the same card's visible title, values and legend."""
    import streamlit as st
    panels=[]
    for article in re.findall(r'<article\b[^>]*>(.*?)</article>',html,re.S):
        match=re.search(r'src="data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)"',article)
        if not match:continue
        ring=base64.b64decode(match[1]).decode()
        article=re.sub(r'<span class="mori-money-fraction">([^<]+)</span>',r'\1',article)
        labels=[unescape(re.sub('<[^>]+>','',s)).strip() for s in re.findall(r'>([^<>]+)<',article)]
        labels=[s for s in labels if s.strip()]
        # Exclude presentation-only % fraction separation; retain all actual card text.
        if not labels:continue
        inner=re.sub(r'^<svg[^>]*>|</svg>$','',ring.strip())
        texts=''.join(f'<text x="330" y="{50+i*33}" font-size="22">{escape(label)}</text>' for i,label in enumerate(labels))
        height=max(340,75+len(labels)*33)
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="1050" height="{height}" viewBox="0 0 1050 {height}"><rect width="100%" height="100%" fill="white"/><svg x="15" y="35" width="280" height="280" viewBox="0 0 220 220">{inner}</svg><g font-family="Microsoft JhengHei,Noto Sans CJK TC,sans-serif" fill="#17421E">{texts}</g></svg>'
        panels.append((labels[0],svg))
    if not panels:return
    with st.popover('下載組成圖 PNG／JPG',icon=':material/image:'):
        selection=st.selectbox('選擇組成圖',range(len(panels)),format_func=lambda i:panels[i][0],key=key+'_panel')
        image_download(panels[selection][1],key+'_'+str(selection),svg=True,label='圖片格式與下載',inline=True)
