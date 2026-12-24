"""Compare raw daily spend with separately fetched, exact-period ad spend.

The comparison never reallocates/rounds source rows and never asserts Meta's
internal cause (rounding vs subsequent corrections) from a difference alone.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from mori.core import AppError, TAIPEI

FIELDS = ('ad_id', 'ad_name', 'adset_id', 'campaign_id', 'date', 'date_stop', 'spend_raw')


def amount(row):
    raw = row.get('spend_raw')
    if raw is None or str(raw) in ('', 'nan'):
        raw = row.get('spend')
    try:
        value = Decimal(str(raw))
        if value.is_finite() and value >= 0:
            return value
    except (InvalidOperation, ValueError, TypeError):
        pass
    raise AppError('Meta 花費核對缺少有效原始金額。')


def explicit_zero_cost(row):
    """Absent cost rows require raw evidence, never a display/default zero."""
    try:
        value = Decimal(str(row['spend_raw']))
        return value.is_finite() and value == 0
    except (KeyError, InvalidOperation, ValueError, TypeError):
        return False


def collect(report, account, provider, windows):
    """Called only inside an explicit read, and saved with the same snapshot."""
    if not hasattr(provider, 'fetch_budget'):
        return
    audits = report.setdefault('meta_spend_audits', [])
    for since, until in sorted(set(windows)):
        if since > until:
            continue
        record = {'since': since, 'until': until, 'status': 'unavailable'}
        try:
            whole = provider.fetch_budget(account, since, until)
            if (whole.get('spend_basis') != 'meta_ad_whole_period'
                    or whole.get('currency') != report.get('currency')
                    or not report.get('timezone') or report.get('timezone') == '未提供'
                    or whole.get('timezone') != report.get('timezone')):
                raise AppError('Meta 整段花費的幣別、時區或來源不一致。')
            seen, safe = set(), []
            for row in whole['rows']:
                identifier = str(row.get('ad_id') or '')
                if (not identifier or identifier in seen or row.get('date') != since
                        or row.get('date_stop') != until):
                    raise AppError('Meta 整段花費有重複廣告或走期不一致。')
                seen.add(identifier)
                safe.append({**{k: row.get(k) for k in FIELDS}, 'ad_id': identifier,
                             'spend_raw': str(amount(row))})
            record.update(status='ready', rows=safe, currency=whole['currency'],
                          timezone=whole.get('timezone'))
        except (AppError, KeyError, TypeError, ValueError) as exc:
            record['issue'] = str(exc) if isinstance(exc, AppError) else 'Meta 整段花費資料格式不完整。'
            report.setdefault('overview_warnings', []).append('Meta 整段花費未完成核對：' + record['issue'])
        record['read_at'] = datetime.now(TAIPEI).isoformat(timespec='seconds')
        audits.append(record)


def reconcile(frame, reports, period):
    """Read-only evidence for exactly the selected ad/day set, never a clip estimate."""
    output, details = [], []
    if frame.empty or 'platform' not in frame:
        return output, details
    meta = frame[frame.platform == 'meta']
    period = tuple(map(str, period))
    for (key, currency), selected in meta.groupby(['account_key', 'currency'], dropna=False):
        summary = {'account_key': str(key), 'currency': str(currency), 'status': '未核對',
                   'daily_spend': None, 'period_spend': None, 'difference': None,
                   'daily_read_started_at': None, 'period_read_at': None,
                   'since': period[0], 'until': period[1]}
        try:
            selected_rows = selected.to_dict('records')
            summary['daily_spend'] = str(sum((amount(r) for r in selected_rows), Decimal(0)))
            if any(not r.get('ad_id') for r in selected_rows):
                raise AppError('缺少廣告 ID，不能對照整段花費。')
            identities = {(str(r['ad_id']), str(r['date'])) for r in selected_rows}
            if len(identities) != len(selected_rows):
                raise AppError('逐日資料包含重複廣告／日期，停止核對。')
            ids = {str(r['ad_id']) for r in selected_rows}
            matches = [r for r in reports if r.get('account_key') == key]
            if len(matches) != 1:
                raise AppError('帳號讀取資料缺少或重複，停止核對。')
            report = matches[0]
            summary['daily_read_started_at'] = report.get('read_started_at')
            candidates = sorted(report.get('meta_spend_audits', []),
                                key=lambda a: (a.get('since'), a.get('until')) != period)
            chosen = None
            for audit in candidates:
                if (audit.get('status') != 'ready' or audit.get('currency') != currency
                        or audit.get('timezone') != report.get('timezone')):
                    continue
                start, end = audit['since'], audit['until']
                if not period[0] <= start <= end <= period[1]:
                    continue
                expected = [r for r in report['rows'] if str(r.get('ad_id')) in ids
                            and start <= str(r['date']) <= end]
                expected_ids = {(str(r['ad_id']), str(r['date'])) for r in expected}
                if identities != expected_ids or len(expected_ids) != len(expected):
                    continue
                source = [r for r in report['rows'] if start <= str(r['date']) <= end]
                source_ids = {str(r.get('ad_id')) for r in source}
                # A positive whole-period ad missing in the daily response is not
                # silently dropped, even if it is outside the selected project.
                if any(str(r['ad_id']) not in source_ids and amount(r) > 0 for r in audit['rows']):
                    continue
                lookup = {str(r['ad_id']): r for r in audit['rows']}
                if len(lookup) != len(audit['rows']):
                    continue
                # A spend-only Insights response can omit ads with no delivery
                # in this window even though the full-cohort action rows retain
                # bookings for those ads. Require every daily raw cost for an
                # omitted ad to be exactly zero; missing/positive costs still
                # fail. Never synthesize an API row or drop its bookings.
                missing = ids - set(lookup)
                if any(not explicit_zero_cost(r) for r in selected_rows if str(r['ad_id']) in missing):
                    continue
                if any(r.get('date') != start or r.get('date_stop') != end for r in lookup.values()):
                    continue
                chosen = audit, lookup
                break
            if chosen is None:
                raise AppError('缺少同一廣告與完整日期範圍的整段核對資料；請按「重新讀取歷史數據」。')
            audit, lookup = chosen
            ad_details = []
            for identifier in sorted(ids):
                daily = sum((amount(r) for r in selected_rows if str(r['ad_id']) == identifier), Decimal(0))
                cost_row = lookup.get(identifier)
                whole = amount(cost_row) if cost_row is not None else Decimal(0)
                ad_details.append({'account_key': str(key), 'currency': str(currency),
                    'ad_id': identifier, 'ad_name': cost_row.get('ad_name', '') if cost_row is not None else
                        next((r.get('ad_name', '') for r in selected_rows if str(r['ad_id']) == identifier), ''),
                    'since': audit['since'], 'until': audit['until'],
                    'daily_spend': str(daily), 'period_spend': str(whole),
                    'period_spend_basis': 'period_api_row' if cost_row is not None else
                        'complete_period_cost_response_absent_and_all_daily_costs_zero',
                    'difference': str(daily - whole)})
            total = sum((Decimal(r['period_spend']) for r in ad_details), Decimal(0))
            delta = Decimal(summary['daily_spend']) - total
            differing_ads = sum(Decimal(r['difference']) != 0 for r in ad_details)
            summary.update(period_spend=str(total), difference=str(delta),
                           status='逐日與整段不同' if differing_ads else '一致',
                           differing_ads=differing_ads,
                           zero_cost_action_ads=sum(r['period_spend_basis'] != 'period_api_row' for r in ad_details),
                           period_read_at=audit.get('read_at'),
                           since=audit['since'], until=audit['until'])
            details.extend(ad_details)
        except AppError as exc:
            summary['issue'] = str(exc)
        output.append(summary)
    return output, details


def render(frame, reports, period):
    import streamlit as st
    from mori.money_display import money_text
    summary, rows = reconcile(frame, reports, period)
    if not summary:
        return
    pending = any(s['period_spend'] is None for s in summary)
    if pending:
        st.warning('Meta 整段花費尚未完整取得，花費、CPA 與相關成本暫不顯示；不以每日加總代替。請按「重新讀取歷史數據」重試。')
    different = [s for s in summary if s.get('differing_ads', 0)]
    if different and not pending:
        st.caption('Meta 逐日與整段花費有差異：整檔花費與 CPA 已採核對後的整段 API；每日趨勢保留原始值，差異可展開核對。')
    with st.expander('Meta 花費核對｜逐日加總與整段 API', expanded=False):
        st.caption('比較專案來源中相同廣告 ID、幣別、時區及完整期間的兩份 API 回傳；各自讀取時間列於下方，不修改逐日資料、不補差額。')
        st.caption('總覽、整檔分類／地區及匯出彙總採已核對的整段 API；daily_ads、daily_platform 與每日財務保留原始逐日值。')
        for item in summary:
            if item['period_spend'] is None:
                st.info(item.get('issue', '尚未核對。'))
                continue
            st.write(f"{item['since']} — {item['until']} · 帳號 {item['account_key']} · {item['currency']}")
            st.write('逐日加總 ' + money_text(item['daily_spend'], 'meta') +
                     ' ／整段 API ' + money_text(item['period_spend'], 'meta') +
                     ' ／差額（逐日－整段） ' + money_text(item['difference'], 'meta'))
            st.caption('逐日讀取開始：' + str(item.get('daily_read_started_at') or '未記錄') +
                       '；整段核對讀取：' + str(item.get('period_read_at') or '未記錄'))
            if item.get('zero_cost_action_ads'):
                st.caption('另有 ' + str(item['zero_cost_action_ads']) +
                           ' 則廣告逐日原始花費皆為 0，完整整段花費回傳未列成本列；訂位仍保留，不會因沒有花費而刪除。')
        if rows:
            st.dataframe([{'帳號': r['account_key'], '廣告 ID': r['ad_id'], '廣告名稱': r['ad_name'],
                           '逐日加總（原始值）': r['daily_spend'], '整段核對花費': r['period_spend'],
                           '成本依據': '整段 API 金額' if r['period_spend_basis'] == 'period_api_row' else
                               '完整花費回傳無成本列，逐日原始花費皆為 0',
                           '差額（逐日－整段）': r['difference']} for r in rows], hide_index=True, width='stretch')
        st.caption('若兩份 API 金額不同，可確認逐日與整段回傳不一致；僅憑差額仍無法判定 Meta 內部取整、更正或兩次請求之間的更新時差。')
