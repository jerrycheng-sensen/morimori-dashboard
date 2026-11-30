"""A calendar-first range picker; local changes never fetch advertising APIs."""
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import streamlit as st

from mori.core import AppError

PRESETS = ('今天', '昨天', '過去 7 天', '過去 14 天', '過去 28 天', '過去 30 天',
           '過去 90 天', '本週', '上週', '本月', '上個月', '專案完整走期')


def preset_range(label, today, project_period=None):
    yesterday = today - timedelta(days=1)
    if label == '專案完整走期':
        if not project_period:
            raise AppError('請先選擇專案，再使用專案完整走期。')
        start, end = map(lambda value: date.fromisoformat(str(value)), project_period)
        return start, min(today, end)
    if label == '今天': return today, today
    if label == '昨天': return yesterday, yesterday
    if label.startswith('過去 '):
        return today-timedelta(days=int(label.split()[1])), yesterday
    monday = today-timedelta(days=today.weekday())
    if label == '本週': return monday, today
    if label == '上週': return monday-timedelta(days=7), monday-timedelta(days=1)
    if label == '本月': return today.replace(day=1), today
    if label == '上個月':
        end=today.replace(day=1)-timedelta(days=1)
        return end.replace(day=1), end
    raise AppError('查詢期間選項不正確。')


def validate_range(selection, today):
    try:
        start, end = date.fromisoformat(selection['start']), date.fromisoformat(selection['end'])
    except (TypeError, KeyError, ValueError):
        raise AppError('請選擇完整的開始與結束日期。') from None
    if start > end or end > today or (end-start).days > 1095:
        raise AppError('日期需先後正確、不超過今天，單次查詢最多三年。')
    return start, end


@lru_cache(maxsize=1)
def calendar_component():
    assets=Path(__file__).resolve().parents[1]/'assets'
    return st.components.v2.component('mori_date_range',
        html=(assets/'date-range.html').read_text(encoding='utf-8'),
        css=(assets/'date-range.css').read_text(encoding='utf-8'),
        js=(assets/'date-range.js').read_text(encoding='utf-8'))


def date_picker(today, project_period=None, project_id='all'):
    ranges=[]
    for label in PRESETS:
        if label=='專案完整走期' and not project_period:
            continue
        start,end=preset_range(label,today,project_period)
        if start <= end:
            ranges.append({'label':label,'start':str(start),'end':str(end)})
    default_label='專案完整走期' if project_period else '過去 7 天'
    initial=next((item for item in ranges if item['label']==default_label),next(item for item in ranges if item['label']=='過去 7 天'))
    component_key='overview_calendar_'+project_id
    current=st.session_state.get(component_key,{})
    current=current.get('selection') if hasattr(current,'get') else None
    if current:
        validate_range(current,today)
        initial=current
    result=calendar_component()(key=component_key,
        data={'today':str(today),'initial':initial,'presets':ranges,'reduced':st.session_state.get('appearance_reduce_motion',False)},
        default={'selection':initial},on_selection_change=lambda: None,
        width='stretch',height='content')
    selection=result.selection or initial
    start,end=validate_range(selection,today)
    st.session_state.overview_period_preset=selection.get('label','自訂日期')
    return start,end
