"""Shared navigation chrome. Local page changes never read advertising APIs."""
from html import escape

import streamlit as st

from mori.interface import brand_html

APP_VERSION = '2026.12.31.105'
PAGES = (
    ('數據總覽', 'space_dashboard'),
    ('專案預算', 'account_balance_wallet'),
    ('異常規則', 'tune'),
    ('通知排程', 'notifications_active'),
    ('執行紀錄', 'history'),
    ('帳號與串接', 'hub'),
    ('API 與權杖設定', 'key'),
)


def navigate(page):
    if page in dict(PAGES):
        st.session_state.navigation_page = page


def render_workspace_shell(*, demo=False):
    """Use labelled native buttons so focus, selection and callbacks stay real."""
    if st.session_state.get('navigation_page') not in dict(PAGES):
        st.session_state.navigation_page = PAGES[0][0]
    page = st.session_state.navigation_page
    with st.sidebar:
        st.html('<div class="mori-rail-heading"><span>工作空間</span><strong>功能選單</strong></div>')
        with st.container(key='workspace_navigation'):
            for index, (label, icon) in enumerate(PAGES):
                st.button(label, key=f'workspace_nav_{index}', icon=f':material/{icon}:',
                          type='primary' if label == page else 'secondary', width='stretch',
                          on_click=navigate, args=(label,))
    with st.container(key='workspace_topbar'):
        brand, context, overview, budget, guide = st.columns([1.55, 1.5, 1, 1, .95], gap='small', vertical_alignment='center')
        with brand:
            st.html(brand_html())
        with context:
            st.html('<div class="mori-workspace-location"><span>森森燒肉 / 工作空間</span><strong>' +
                    escape(page) + ('<em>示範模式</em>' if demo else '') + '</strong></div>')
        overview.button('數據總覽', key='workspace_quick_overview', icon=':material/space_dashboard:',
                        width='stretch', on_click=navigate, args=('數據總覽',))
        budget.button('專案預算', key='workspace_quick_budget', icon=':material/account_balance_wallet:',
                      width='stretch', on_click=navigate, args=('專案預算',))
        with guide.popover('使用說明', icon=':material/help_outline:', width='stretch'):
            st.markdown('**廣告智慧儀表板**')
            st.write('左側切換功能；頂端捷徑可快速返回數據總覽或專案預算。')
            st.write('已有數據快照時，重整與切頁會沿用資料。需要更新廣告數據，請到數據總覽按「重新讀取歷史數據」。')
            st.caption('「重新載入設定」只更新設定，不等於更新廣告數據。')
            st.caption('系統版本：' + APP_VERSION)
    return page


