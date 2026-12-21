"""Snapshot-only tables shared by overview, drilldown and exports.

Never add unique reach or average a ratio. Budget/status are current object
settings, kept separate from historical spend. No model prediction is made here.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

import pandas as pd

from mori.overview_data import activity_type, strategy, metrics, divide, reach_for, known_sum


def numeric(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def share_text(value, lower_bound=True):
    value = numeric(value)
    if value is None or value < 0 or value > 1:
        return '未取得'
    if lower_bound and value == Decimal('.0999'):
        return '<10%'
    if value == Decimal('.9001'):
        return '>90%'
    return f'{value * 100:.2f}%'


def campaign_shares(frame, reports, period=None):
    """Original campaign/day shares only when every unit in that day is selected."""
    output = []
    for report in reports:
        source = report.get('share_period_metrics', []) if period else report.get('search_metrics', [])
        for item in source:
            key, cid = report.get('account_key'), str(item['campaign_id'])
            if period and (item.get('since'), item.get('until')) != tuple(map(str, period)):
                continue
            day = '整段走期' if period else str(item['date'])
            part = frame[(frame.account_key == key) & (frame.campaign_id.astype(str) == cid)]
            whole = [r for r in report.get('rows', []) if str(r['campaign_id']) == cid]
            if not period:
                part = part[part.date.astype(str) == day]
                whole = [r for r in whole if str(r['date']) == day]
            def unit(row):
                for field in ('asset_group_id', 'ad_id', 'campaign_id'):
                    value = row.get(field)
                    if value is not None and pd.notna(value) and str(value):
                        return str(value)
                return ''
            signature = lambda rows: {(unit(r), str(r['date'])) for r in rows}
            if part.empty or len(part) != len(whole) or signature(whole) != signature(part.to_dict('records')):
                continue
            is_pmax = part.channel.iloc[0] == 'PERFORMANCE_MAX'
            output.append({'活動': str(part.campaign_name.iloc[0]), '類型': 'PMAX' if is_pmax else '搜尋',
                           '日期': day, '搜尋聯播網曝光比重': share_text(item.get('searchImpressionShare')),
                           '搜尋錯失曝光比重（預算）': '不適用' if is_pmax else share_text(item.get('searchBudgetLostImpressionShare'), False),
                           '搜尋錯失曝光比重（排名）': share_text(item.get('searchRankLostImpressionShare'), False)})
    return output


def result_metric(frame, m, reach):
    kinds = {activity_type(r) for r in frame.to_dict('records')}
    goals = {str(v) for v in frame.get('optimization_goal', pd.Series(dtype=str)).dropna() if str(v)}
    if len(kinds) != 1:
        return '不同成果，分開查看', None, None
    kind = next(iter(kinds))
    if len(goals) > 1 and kind != '互動':
        return '不同成果，分開查看', None, None
    goal = next(iter(goals), '')
    if kind == '轉換':
        label, value = '訂位（購買）', m['bookings']
    elif kind == '曝光':
        label, value = ('曝光次數', m['impressions']) if goal == 'IMPRESSIONS' else ('觸及人數', reach)
    elif kind == '流量':
        label, value = ('連結點擊', m['clicks']) if goal == 'LINK_CLICKS' else ('連結頁面瀏覽', m['landing'])
    elif kind == '互動':
        label, value = '互動次數', m['engagement']
    else:
        return '待分類', None, None
    if not goal and kind not in ('轉換', '互動'):
        label += '（參考）'
    return label, value, divide(m['spend'], value)


STATUS = {'ACTIVE': '啟用', 'ENABLED': '啟用', 'PAUSED': '已暫停', 'REMOVED': '已移除',
          'DELETED': '已刪除', 'ARCHIVED': '已封存', 'CAMPAIGN_PAUSED': '活動已暫停',
          'ADSET_PAUSED': '廣告組合已暫停', 'UNKNOWN': '未取得'}


def budget_settings(frame, reports):
    """One current budget per owner, never sum duplicated child budgets."""
    output, seen = [], set()
    for report in reports:
        part = frame[frame.account_key == report.get('account_key')]
        if part.empty:
            continue
        for item in report.get('budget_metrics', []):
            owner, identifier = item['scope'], str(item['id'])
            field = 'adset_id' if owner == 'adset' else 'campaign_id'
            if field not in part or identifier not in set(part[field].astype(str)):
                continue
            identity = (report.get('account_key'), item.get('budget_id') or owner + ':' + identifier)
            # Shared Google budgets show once and name every participating campaign.
            peers = [x for x in report.get('budget_metrics', []) if x.get('budget_id')
                     and x.get('budget_id') == item.get('budget_id')]
            campaign_ids = {str(x['id']) for x in peers} if peers else {identifier}
            names = part[part[field].astype(str).isin(campaign_ids)].campaign_name.unique()
            if identity in seen:
                continue
            seen.add(identity)
            amount = numeric(item.get('amount'))
            output.append({'平台': 'Meta' if part.platform.iloc[0] == 'meta' else 'Google Ads',
                           '活動': '／'.join(str(x) for x in names),
                           '預算設定層級': {'campaign': '活動', 'adset': '廣告組合'}[owner],
                           '名稱': item.get('name') or identifier,
                           '目前預算': amount, '預算方式': item.get('period', '未取得'),
                           '共享預算': '是' if item.get('shared') else '否',
                           '狀態': STATUS.get(item.get('status'), item.get('status') or '未取得'),
                           '投放診斷': '、'.join(item.get('reasons') or []) or item.get('primary_status') or '—',
                           '讀取時間': item.get('read_at', '未取得')})
    return output


def performance_rows(frame, reports, period, cash=False, cfg=None, level='campaign'):
    output = []
    for (platform, currency), part in frame.groupby(['platform', 'currency']):
        part = part.copy()
        for field in ('adset_id', 'asset_group_id', 'ad_id', 'adset_name', 'asset_group_name', 'ad_name'):
            if field not in part:
                part[field] = ''
            part[field] = part[field].fillna('').astype(str)
        fields = ['account_key', 'campaign_id']
        if level == 'adset':
            part['_group_unit'] = part['asset_group_id'].where(part.asset_group_id != '', part.adset_id)
            fields += ['_group_unit']
        elif level == 'ad':
            fields += ['ad_id', 'asset_group_id']
        scope = part.copy()
        for field in fields:
            if field not in scope:
                scope[field] = ''
            scope[field] = scope[field].fillna('').astype(str)
        for _, group in scope.groupby(fields, dropna=False, sort=False):
            row = group.iloc[0]
            m = metrics(group, cash, cfg, reports=reports, period=period)
            reach = reach_for(group, reports, period) if platform == 'meta' else None
            common = {'平台': 'Meta' if platform == 'meta' else 'Google Ads',
                      '活動': str(row.campaign_name),
                      '類型': '／'.join(sorted({activity_type(r) for r in group.to_dict('records')})),
                      '用途': '／'.join(sorted({strategy(r) for r in group.to_dict('records')})),
                      '花費金額': m['spend'], '訂位次數': m['bookings'], '訂位 CPA': m['cpa']}
            if frame.currency.nunique() > 1:
                common['幣別'] = currency
            candidates = [item for report in reports if report.get('account_key') == row.account_key
                          for item in report.get('budget_metrics', [])
                          if (item['scope'] == 'campaign' and str(item['id']) == str(row.campaign_id))
                          or (item['scope'] == 'adset' and group.adset_id.nunique() == 1
                              and str(item['id']) == str(row.adset_id))]
            # A campaign budget is shared by its children, not added to adset budgets.
            owned = [x for x in candidates if x['scope'] == 'campaign'] or candidates
            if len(owned) == 1 and numeric(owned[0].get('amount')) is not None:
                item = owned[0]
                common['目前預算設定'] = f"${numeric(item['amount']):,.2f}／{item.get('period', '未取得')}" + ('（活動共用）' if item['scope'] == 'campaign' else '（廣告組合）')
            else:
                common['目前預算設定'] = '依廣告組合／未取得'
            if level != 'campaign':
                common['廣告組合／群組'] = row.get('adset_name') if platform == 'meta' else row.get('asset_group_name') or row.get('adset_name', '')
            if level == 'ad':
                common['廣告／素材群組'] = row.get('ad_name') if platform == 'meta' else row.get('asset_group_name') or row.get('ad_name', '')
            if platform == 'meta':
                label, value, cost = result_metric(group, m, reach)
                common.update({'成果類型': label, '成果': value, '每次成果成本': cost,
                               '互動次數': m['engagement'], '每次互動成本': m['cpe'],
                               '互動口徑': '心情／按讚＋留言＋分享＋收藏；不含觀看與點擊',
                               '購買次數': m['bookings'], '觸及人數': reach,
                               '頻率': divide(m['impressions'], numeric(reach)),
                               '連外點擊次數': m['outbound_clicks'], '連結頁面瀏覽次數': m['landing'],
                               '全部點擊次數': m['all_clicks'], 'CPC（全部點擊）': m['all_cpc'],
                               'CPC（連結點擊）': m['cpc'], 'CPC（連外點擊）': m['outbound_cpc'],
                               '連外 CTR': m['outbound_ctr'], 'CPM': m['cpm']})
            if platform == 'meta':
                from mori.interaction_metrics import normalize_interaction_row, PARTS
                normalized = pd.DataFrame([normalize_interaction_row(r) for r in group.to_dict('records')])
                for field, title in zip(PARTS, ('心情／按讚次數','留言次數','分享次數','收藏次數')):
                    common[title] = known_sum(normalized, field)
            common.update({'曝光次數': m['impressions'], '連結點擊次數' if platform == 'meta' else '點擊次數': m['clicks']})
            if platform == 'google':
                common.update({'CTR': m['ctr'], 'CPC': m['cpc']})
            states = {str(r['current_status']) for r in group.to_dict('records')
                      if r.get('current_status') is not None and pd.notna(r.get('current_status'))}
            common['狀態'] = '／'.join(sorted(STATUS.get(value, value) for value in states)) or '未取得'
            output.append(common)
    return output


def basic_demand_rows(frame, period, cash=False, cfg=None, *, reports=None):
    """Observed cost/day only; not a demand cap, forecast or deduplicated outcome."""
    if frame.currency.nunique() > 1:
        return [{**row, '幣別': currency} for currency, part in frame.groupby('currency')
                for row in basic_demand_rows(part, period, cash, cfg, reports=reports)]
    groups = {'Meta 再行銷': [], 'Google 品牌搜尋': []}
    for index, row in frame.iterrows():
        kind = strategy(row.to_dict())
        if row.platform == 'meta' and kind == '再行銷':
            groups['Meta 再行銷'].append(index)
        elif row.platform == 'google' and activity_type(row.to_dict()) == '搜尋' and kind.startswith('品牌'):
            groups['Google 品牌搜尋'].append(index)
    days = Decimal(max(0, (date.fromisoformat(str(period[1])) - date.fromisoformat(str(period[0]))).days + 1))
    output = []
    for label, indices in groups.items():
        part = frame.loc[indices]
        m = metrics(part, cash, cfg, reports=reports, period=period)
        output.append({'基本需求來源': label, '狀態': '已有辨識資料' if indices else '未辨識到符合廣告',
                       '花費': m['spend'] if indices else None, '平台回報訂位': m['bookings'] if indices else None,
                       'CPA': m['cpa'] if indices else None, '觀測日數': int(days),
                       '實際有花費日數': int(part[part.spend > 0].date.nunique()) if indices else 0,
                       '平均每日花費': divide(m['spend'], days) if indices else None,
                       '平均每日回報訂位': divide(m['bookings'], days) if indices else None})
    return output
