"""Shared brand shell and client-only motion. Never fetch or mutate business data."""
from functools import lru_cache
from pathlib import Path
import base64
import streamlit as st

ASSETS=Path(__file__).resolve().parents[1]/'assets'


def asset_uri(name):
    return 'data:image/svg+xml;base64,'+base64.b64encode((ASSETS/name).read_bytes()).decode('ascii')


def brand_html():
    return ('<div class="mori-brand mori-brand-shell"><img id="mori-brand-target" class="mori-brand-mark" '
        'alt="森森燒肉肉字標誌" src="'+asset_uri('mori-meat-glyph.svg')+'">'
        '<div class="mori-brand-copy"><strong>森森燒肉</strong><span>廣告智慧儀表板</span></div></div>')


@lru_cache(maxsize=1)
def motion_component():
    return st.components.v2.component('mori_interface_motion',
        html=(ASSETS/'brand-intro.html').read_text(encoding='utf-8'),
        css=(ASSETS/'brand-intro.css').read_text(encoding='utf-8'),
        js=(ASSETS/'interface-motion.js').read_text(encoding='utf-8'))


def motion_preferences():
    st.toggle('播放品牌開場',value=True,key='appearance_intro')
    st.toggle('減少動態效果',value=False,key='appearance_reduce_motion')
    if st.button('重播品牌開場',key='appearance_replay',disabled=not st.session_state.get('appearance_intro',True) or st.session_state.get('appearance_reduce_motion',False)):
        st.session_state.appearance_replay_id=st.session_state.get('appearance_replay_id',0)+1
    st.caption('同一分頁首次開啟播放；切頁、篩選與讀取資料不重播。動畫約 2.6 秒，可按 Escape 或跳過，並尊重裝置的減少動態設定。')


def render_motion(page):
    token='|'.join(str(v) for v in (page,st.session_state.get('overview_mode','廣告成效') if page=='數據總覽' else '',
                                   st.session_state.get('budget_section','overview') if page=='專案預算' else ''))
    motion_component()(key='mori_motion',height=0,width='stretch',data={
        'page':token,'enabled':st.session_state.get('appearance_intro',True),
        'reduced':st.session_state.get('appearance_reduce_motion',False),
        'replay':st.session_state.get('appearance_replay_id',0),
        'logo':asset_uri('mori-logo-white.svg'),'glyph':asset_uri('mori-meat-glyph.svg')})
