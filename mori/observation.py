"""Project observation policy. Platform attribution is never reassigned here."""
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from mori.core import AppError, TAIPEI


def policy(group, today=None):
    cfg = group.get('reporting', {})
    first = cfg.get('flight_start') or group.get('start')
    last = cfg.get('flight_end') or group.get('end')
    mode = cfg.get('mode', 'fixed')
    until = str(today or datetime.now(TAIPEI).date()) if mode == 'rolling' else cfg.get('until') or last
    return {'mode':mode, 'flight_start':first, 'flight_end':last,
            'until':max(last, until) if last and until else last}


def validate(settings):
    for group in settings.get('project_groups', []):
        if 'reporting' not in group:
            continue
        cfg = group['reporting']
        if not isinstance(cfg, dict) or cfg.get('mode') not in ('fixed', 'rolling'):
            raise AppError('報表觀察模式不正確。')
        p = policy(group)
        try:
            first, last = date.fromisoformat(p['flight_start']), date.fromisoformat(p['flight_end'])
            until = date.fromisoformat(cfg.get('until') or p['flight_end'])
        except (ValueError, TypeError):
            raise AppError('報表觀察日期不正確。') from None
        if first > last or (p['mode'] == 'fixed' and until < last):
            raise AppError('觀察截止日不可早於檔期結束日。')


def reporting_plan(plan, settings=None):
    group = next((g for g in (settings or {}).get('project_groups', [])
                  if g['id'] == plan.get('group_id')), {})
    if not group:
        return plan
    p = policy(group)
    return {**plan, 'report_end':max(plan['end'], p['until'] or plan['end']),
            'flight_start':p['flight_start'], 'flight_end':p['flight_end'],
            'reporting_mode':p['mode']}


def unit(row):
    def present(v):
        return v is not None and str(v) not in ('', 'nan', 'None', '<NA>')
    for field in ('asset_group_id', 'ad_id'):
        if present(row.get(field)):
            return field, str(row.get('campaign_id') or ''), str(row[field])
    return None


def has_delivery(row):
    for field in ('spend_raw', 'spend', 'impressions', 'clicks'):
        try:
            value = Decimal(str(row.get(field)))
            if value.is_finite() and value > 0:
                return True
        except (InvalidOperation, ValueError, TypeError):
            pass
    return False


def summary(settings, selected, view):
    import pandas as pd
    from mori.overview_data import project_groups, project_slice, metrics
    group = project_groups(settings).get(selected)
    if not group:
        return []
    definition = {**group['group']}
    definition.setdefault('start', min(plan['start'] for plan in group['plans']))
    definition.setdefault('end', max(plan['end'] for plan in group['plans']))
    p = policy(definition)
    rows = [r for report in view.get('reports', []) for r in report.get('rows', [])]
    if not rows:
        return []
    frame = pd.DataFrame(rows)
    first = min(plan['start'] for plan in group['plans'])
    through = (view.get('source_period') or view.get('period') or (first,p['until']))[1]
    part, issue = project_slice(frame, group['plans'], (first,through), settings)
    if issue:
        return [{'issue':issue}]
    output = []
    for platform, section in part.groupby('platform'):
        pre = section[section.date.astype(str) < p['flight_start']]
        flight = section[(section.date.astype(str) >= p['flight_start']) & (section.date.astype(str) <= p['flight_end'])]
        tail = section[section.date.astype(str) > p['flight_end']]
        output.append({'platform':platform, 'mode':p['mode'], 'flight_start':p['flight_start'],
                       'flight_end':p['flight_end'], 'observed_through':str(through),
                       'preheat_bookings':metrics(pre)['bookings'] if not pre.empty else Decimal(0),
                       'flight_bookings':metrics(flight)['bookings'] if not flight.empty else Decimal(0),
                       'postflight_reported_bookings':metrics(tail)['bookings'] if not tail.empty else Decimal(0),
                       'project_bookings':metrics(section)['bookings'],
                       'basis':'platform attributed reporting dates; not deduplicated customers; not an incrementality claim'})
    return output


def render(settings, selected, view, save_settings=None):
    import streamlit as st
    group = next((g for g in settings.get('project_groups', []) if g['id'] == selected), None)
    if group is None or not group.get('start') or not group.get('end'):
        return
    p = policy(group)
    if p['mode'] == 'rolling' and view.get('source_period'):
        st.caption('這份專案快照觀察至 ' + str(view['source_period'][1]) +
                   '；持續觀察採手動更新，重整、切頁或隔日開啟仍沿用同一批資料。')
    with st.expander('歸因回補與專案累積', expanded=False):
        st.caption('上方主數字依目前查詢日期呈現；下表使用完整專案快照。平台更正也可能回補到原日期，並非全部出現在檔期後。')
        values = summary(settings, selected, view)
        if values and values[0].get('issue'):
            st.warning(values[0]['issue'])
        elif values:
            st.dataframe([{'平台':'Meta' if r['platform']=='meta' else 'Google Ads',
                '預熱購買／訂位':str(r['preheat_bookings']), '檔期內購買／訂位':str(r['flight_bookings']),
                '檔期後平台回報':str(r['postflight_reported_bookings']), '專案累積':str(r['project_bookings']),
                '資料觀察至':r['observed_through']} for r in values], hide_index=True, width='stretch')
        st.caption('認列沿用平台歸因設定，不擅自加長歸因窗口；更新時重查完整專案。匯出含批次與讀取時間，請保留結案版本。')
        if save_settings:
            with st.popover('認列與回補設定', icon=':material/settings:', width='content'):
                with st.form('observation_'+selected):
                    first = st.date_input('正式檔期開始',date.fromisoformat(p['flight_start']))
                    last = st.date_input('正式檔期結束',date.fromisoformat(p['flight_end']))
                    mode = st.selectbox('觀察模式',['fixed','rolling'],index=int(p['mode']=='rolling'),
                        format_func=lambda x:'固定觀察截止日' if x=='fixed' else '持續觀察至更新當日')
                    until = st.date_input('固定模式的觀察截止日',date.fromisoformat(group.get('reporting',{}).get('until') or p['flight_end']))
                    st.caption('只在按讀取／重新讀取時更新 API，切頁不重查。固定截止日並不會禁止平台事後更正。')
                    if st.form_submit_button('儲存認列設定'):
                        updated = deepcopy(settings)
                        target = next(g for g in updated['project_groups'] if g['id']==selected)
                        target['reporting'] = {'mode':mode,'flight_start':str(first),'flight_end':str(last),'until':str(until)}
                        try:
                            validate(updated)
                        except AppError as exc:
                            st.error(str(exc))
                        else:
                            save_settings(updated)
