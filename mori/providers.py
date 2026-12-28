from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

import requests

from mori.core import AppError, TAIPEI, conversion_ready, number
from mori.google_creatives import cost_from_micros
from mori.interaction_metrics import meta_interaction_fields, normalize_interaction_row, ACTION_TYPES, PARTS


def request_json(session, method, url, **kwargs):
    try:
        response = session.request(method, url, timeout=60, **kwargs)
        data = response.json()
    except (requests.RequestException, ValueError):
        raise AppError("廣告平台連線失敗或回傳格式不正確，資料未被當成零值。") from None
    if not response.ok or (isinstance(data, dict) and data.get("error")):
        # 不回傳 request URL、原始錯誤或 response body，避免把 token 印進網頁或紀錄。
        if url.startswith('https://googleads.googleapis.com/'):
            # searchStream can return an error envelope in a JSON array. Only
            # expose enum codes; messages, query strings and identifiers stay private.
            envelopes=data if isinstance(data,list) else [data]
            codes=[]
            for envelope in envelopes[:10]:
                error=envelope.get('error',{}) if isinstance(envelope,dict) else {}
                if not isinstance(error,dict):continue
                for detail in error.get('details',[]):
                    if not isinstance(detail,dict):continue
                    for item in detail.get('errors',[]):
                        if not isinstance(item,dict):continue
                        fields=item.get('errorCode',{})
                        if not isinstance(fields,dict):continue
                        for kind,value in fields.items():
                            if re.fullmatch(r'[a-zA-Z]{1,60}',str(kind)) and re.fullmatch(r'[A-Z][A-Z0-9_]{0,100}',str(value)):
                                codes.append(str(kind)+':'+str(value))
            safe='；'.join(dict.fromkeys(codes))[:500]
            if safe:
                raise AppError(f'Google Ads查詢失敗（HTTP {response.status_code}，{safe}）；未顯示原始回應或憑證。')
        code = data.get("error", {}).get("code", "") if isinstance(data, dict) and isinstance(data.get("error"), dict) else ""
        if 'graph.facebook.com' in url and str(code) == '100':
            raise AppError(f"Meta 查詢參數或指定物件無效（HTTP {response.status_code}，代碼 100）；這不是權杖失效的判定。")
        if 'graph.facebook.com' in url and str(code) == '190':
            raise AppError('Meta 權杖無效或已失效（代碼 190）；請至「帳號與串接」更新連線。')
        if 'graph.facebook.com' in url and str(code) in ('4', '17'):
            raise AppError(f"Meta API 請求量已達限制（代碼 {code}）；請稍後再按「重新讀取」。這不是權杖失效訊息。")
        raise AppError(f"廣告平台拒絕請求（HTTP {response.status_code}，代碼 {code}）；請檢查授權、帳號與 API 存取。")
    return data


def check_dates(start, end):
    start, end = date.fromisoformat(str(start)), date.fromisoformat(str(end))
    if end < start or (end - start).days > 1095:
        raise AppError("查詢區間不正確，單次最多三年；實際歷史範圍仍受平台限制。")
    return start.isoformat(), end.isoformat()


def google_id(value):
    value = str(value).replace("-", "").strip()
    if not re.fullmatch(r"\d+", value):
        raise AppError("Google Ads 客戶 ID 必須是數字。")
    return value


DEFAULT_META_API_VERSION = "v26.0"


class MetaProvider:
    def __init__(self, credentials, session=None):
        self.session = session or requests.Session()
        token, version = credentials.get("META_ACCESS_TOKEN"), (credentials.get("META_API_VERSION") or DEFAULT_META_API_VERSION)
        if not token:
            raise AppError("尚未設定 META_ACCESS_TOKEN。")
        if not re.fullmatch(r"v\d+\.0", version):
            raise AppError("Meta API 版本格式不正確，請聯繫系統管理員檢查進階設定。")
        self.root = f"https://graph.facebook.com/{version}"
        self.headers = {"Authorization": f"Bearer {token}"}

    def _get(self, path, params):
        if not path and 'ids' in params:
            return self._read_objects(params)
        return request_json(self.session, "GET", f"{self.root}/{path}", headers=self.headers, params=params)

    def _read_objects(self, params):
        """Independent ID reads: an inaccessible old ad cannot poison its batch.

        Keep tokens in the Authorization header and never follow response URLs.
        The returned ID-keyed shape is shared with the name enrichment helper.
        """
        identifiers = params['ids'].split(',')
        if not identifiers or len(identifiers) > 50 or any(not value.isdigit() for value in identifiers):
            raise AppError('Meta 名稱查詢的 ID 或筆數不正確。')
        fields = {key: value for key, value in params.items() if key != 'ids'}
        batch = [{'method': 'GET', 'relative_url': identifier + '?' + urlencode(fields)}
                 for identifier in identifiers]
        try:
            response = request_json(self.session, 'POST', self.root + '/', headers=self.headers,
                                    data={'batch': json.dumps(batch), 'include_headers': 'false'})
        except AppError as exc:
            # Do not repeat every call when authentication or quota has failed.
            if any(code in str(exc) for code in ('代碼 190', '代碼 4', '代碼 17')):
                raise
            return self._read_objects_individually(identifiers, fields)
        if not isinstance(response, list) or len(response) != len(identifiers):
            raise AppError('Meta 名稱查詢回傳筆數不符，未使用不完整名稱。')
        result = {}
        for identifier, item in zip(identifiers, response):
            if not isinstance(item, dict):
                continue
            try:
                body = json.loads(item.get('body', ''))
            except (TypeError, ValueError):
                continue
            code = item.get('code')
            if not isinstance(body, dict) or not isinstance(code, int):
                continue
            if 200 <= code < 300 or isinstance(body.get('error'), dict):
                result[identifier] = body
        return result

    def _read_objects_individually(self, identifiers, fields):
        result = {}
        for identifier in identifiers:
            try:
                result[identifier] = self._get(identifier, fields)
            except AppError as exc:
                if any(code in str(exc) for code in ('代碼 190', '代碼 4', '代碼 17')):
                    raise
                # Redacted exception only, never retain response bodies or tokens.
                result[identifier] = {'lookup_issue': str(exc)}
        return result

    def fetch(self, account, start, end):
        return self._fetch(account, start, end, budget=False)

    def fetch_model(self, account, start, end):
        """Daily outcome series plus authoritative whole-period Meta costs."""
        if not conversion_ready(account):
            raise AppError('尚未設定 Meta 訂位事件，不能建立檔期模型。')
        daily = self.fetch(account, start, end)
        whole = self.fetch_budget(account, start, end)
        verified = {str(r['ad_id']): r for r in whole['rows']}
        fields = ('ad_name','adset_name','campaign_name','names_verified','verified_name_fields',
                  'name_lookup_issue','current_status','name_source')
        for row in daily['rows']:
            current = verified.get(str(row.get('ad_id')), {})
            row.update({key: current[key] for key in fields if key in current})
            if not current:
                row.update(names_verified=False, verified_name_fields=[], name_lookup_issue='未取得整段核對資料。')
        daily['event_rows']=[{'campaign_id':str(r['campaign_id']),'unit_id':str(r['ad_id']),'date':r['date'],'event_id':eid,'value':v} for r in daily['rows'] for eid,v in r.get('actions_raw',{}).items()]
        daily['whole_rows'] = whole['rows']
        daily['attribution_detail'] = True
        daily['model_basis'] = 'Meta 整段花費核對＋逐日指定訂位事件'
        # Share the same objective classification with the overview.
        try:
            objectives = self._fetch(account, start, end, budget=False, overview=True)
            lookup = {(str(r['ad_id']), r['date']): r for r in objectives['rows']}
            for row in daily['rows']:
                extra = lookup.get((str(row['ad_id']), row['date']), {})
                for key in ('campaign_objective', 'meta_interactions', 'meta_interaction_basis', *PARTS, 'landing_views', 'video_thruplays'):
                    if key in extra:row[key] = extra[key]
        except AppError:
            daily.setdefault('overview_warnings', []).append('活動目標指標未完整取得，類型保留待分類。')
        return daily

    def fetch_overview(self, account, start, end):
        warnings = []
        try:
            report = self._fetch(account, start, end, budget=False, overview=True)
        except AppError as exc:
            if any(code in str(exc) for code in ('代碼 190', '代碼 4', '代碼 17')):
                raise
            # Optional classification/engagement fields must not take away core KPIs.
            report = self.fetch(account, start, end)
            warnings.append('Meta 活動目標／互動資料未讀取成功；基本花費與訂位仍可查看。')
        if report['rows']:
            from mori.meta_names import refresh_names
            refresh_names(self._get, account, report['rows'])
        if any(row.get('meta_interactions') is None for row in report['rows']):
            warnings.append('Meta 互動分項未完整取得；互動次數與成本保留空值，不以貼文互動或觀看替代。')
        report['budget_metrics'] = []
        checked = datetime.now(TAIPEI).isoformat(timespec='seconds')
        for scope, field in (('campaign', 'campaign_id'), ('adset', 'adset_id')):
            identifiers = sorted({str(r[field]) for r in report['rows'] if r.get(field)})
            for offset in range(0, len(identifiers), 50):
                try:
                    fields = 'id,account_id,name,status,daily_budget,lifetime_budget'
                    if scope == 'adset':
                        fields += ',optimization_goal'
                    objects = self._get('', {'ids': ','.join(identifiers[offset:offset+50]), 'fields': fields})
                    for identifier in identifiers[offset:offset+50]:
                        obj = objects.get(identifier, {})
                        if (str(obj.get('id')) != identifier or obj.get('error')
                                or str(obj.get('account_id')) != str(account['account_id']).removeprefix('act_')):
                            continue
                        if scope == 'adset':
                            for row in report['rows']:
                                if str(row.get(field)) == identifier:
                                    row['optimization_goal'] = obj.get('optimization_goal', '')
                        daily, lifetime = obj.get('daily_budget'), obj.get('lifetime_budget')
                        amount = daily if daily is not None and Decimal(str(daily)) > 0 else lifetime
                        if amount is None or Decimal(str(amount)) <= 0:
                            continue
                        report['budget_metrics'].append({'scope': scope, 'id': identifier, 'name': obj.get('name', ''),
                            'amount': str(Decimal(str(amount)) / 100), 'period': '每日' if amount == daily else '總額',
                            'status': obj.get('status'), 'read_at': checked})
                except (AppError, InvalidOperation, TypeError, ValueError):
                    warnings.append('部分 Meta 目前預算／最佳化目標未取得；歷史花費仍可查看。')
        report['attribution_detail'] = True
        for row in report['rows']:
            row['attribution_detail'] = True
        report['reach_metrics'] = []
        for level in ('account', 'campaign', 'adset', 'ad'):
            try:
                fields = {'account': 'reach', 'campaign': 'reach,campaign_id',
                          'adset': 'reach,campaign_id,adset_id', 'ad': 'reach,campaign_id,adset_id,ad_id'}[level]
                params = {'level': level, 'fields': fields,
                          'time_increment': 'all_days', 'time_range': json.dumps({'since': str(start), 'until': str(end)}), 'limit': 500}
                collected, cursors = [], set()
                while True:
                    data = self._get('act_' + str(account['account_id']).removeprefix('act_') + '/insights', params)
                    if not isinstance(data.get('data'), list):
                        raise AppError('觸及資料格式不完整。')
                    for item in data['data']:
                        collected.append({'scope':level,'campaign_id':str(item.get('campaign_id','')),
                                          'adset_id': str(item.get('adset_id', '')), 'ad_id': str(item.get('ad_id', '')),
                                          'reach':number(item['reach']) if item.get('reach') is not None else None,
                                          'since':str(start),'until':str(end)})
                    if not data.get('paging', {}).get('next'):
                        break
                    cursor = data.get('paging', {}).get('cursors', {}).get('after')
                    if not cursor or cursor in cursors:
                        raise AppError('觸及分頁資料不完整。')
                    cursors.add(cursor)
                    params['after'] = cursor
                if level == 'account' and len(collected) > 1:
                    raise AppError('帳號觸及回傳重複。')
                if len({(r['scope'],r.get({'account':'scope','campaign':'campaign_id','adset':'adset_id','ad':'ad_id'}[level])) for r in collected}) != len(collected):
                    raise AppError('活動觸及回傳重複。')
                report['reach_metrics'].extend(collected)
            except AppError as exc:
                warnings.append('Meta 整段' + {'account':'帳號','campaign':'活動','adset':'廣告組合','ad':'廣告'}[level] + '觸及未完整回報；不以每日觸及相加替代。')
                if any(code in str(exc) for code in ('代碼 190', '代碼 4', '代碼 17')):
                    break
        report['overview_warnings'] = warnings
        return report

    def fetch_selection_reach(self, account, ad_ids, start, end):
        """One deduplicated query per exact displayed selection; no daily sum."""
        identifiers = sorted(set(str(x) for x in ad_ids))
        if not identifiers or len(identifiers) > 500 or any(not x.isdigit() for x in identifiers):
            return None
        data = self._get('act_' + str(account['account_id']).removeprefix('act_') + '/insights', {
            'level': 'account', 'fields': 'reach', 'time_increment': 'all_days',
            'time_range': json.dumps({'since': str(start), 'until': str(end)}),
            'filtering': json.dumps([{'field': 'ad.id', 'operator': 'IN', 'value': identifiers}])})
        rows = data.get('data')
        if not isinstance(rows, list) or len(rows) > 1 or data.get('paging', {}).get('next'):
            raise AppError('選定廣告的觸及資料不完整。')
        return {'scope': 'selection', 'ad_ids': identifiers, 'since': str(start), 'until': str(end),
                'reach': number(rows[0]['reach']) if rows and 'reach' in rows[0] else None}

    def fetch_selection_daily_reach(self,account,ad_ids,start,end):
        identifiers=sorted(set(str(x) for x in ad_ids))
        if not identifiers or len(identifiers)>500 or any(not x.isdigit() for x in identifiers):return None
        params={'level':'account','fields':'reach,date_start','time_increment':1,'limit':500,
            'time_range':json.dumps({'since':str(start),'until':str(end)}),
            'filtering':json.dumps([{'field':'ad.id','operator':'IN','value':identifiers}])}
        values={};cursors=set()
        while True:
            result=self._get('act_'+str(account['account_id']).removeprefix('act_')+'/insights',params)
            if not isinstance(result.get('data'),list):raise AppError('每日觸及資料格式不完整。')
            for item in result['data']:
                day=item.get('date_start')
                if not day or not str(start)<=day<=str(end) or day in values or item.get('reach') is None:
                    raise AppError('每日觸及缺值、日期不符或重複。')
                values[day]=number(item['reach'])
            if not result.get('paging',{}).get('next'):break
            cursor=result.get('paging',{}).get('cursors',{}).get('after')
            if not cursor or cursor in cursors:raise AppError('每日觸及分頁不完整。')
            cursors.add(cursor);params['after']=cursor
        return {'ad_ids':identifiers,'since':str(start),'until':str(end),'values':values}

    def fetch_account_spend(self, account, start, end):
        start, end = check_dates(start, end)
        account_id = 'act_' + str(account['account_id']).removeprefix('act_')
        if not re.fullmatch(r'act_\d+', account_id):
            raise AppError('Meta 帳號 ID 不正確。')
        info = self._get(account_id, {'fields': 'name,currency,timezone_name'})
        if not info.get('currency'):
            raise AppError('Meta 未回傳帳號幣別，已停止加總。')
        data = self._get(f'{account_id}/insights', {'level': 'account', 'fields': 'spend,date_start,date_stop',
                         'time_increment': 'all_days', 'time_range': json.dumps({'since': start, 'until': end})})
        rows = data.get('data')
        if not isinstance(rows, list) or len(rows) > 1 or data.get('paging', {}).get('next'):
            raise AppError('Meta 帳號總花費回傳格式不正確，未使用不完整數據。')
        amount = Decimal('0')
        if rows:
            row = rows[0]
            if row.get('date_start') != start or row.get('date_stop') != end:
                raise AppError('Meta 帳號花費回傳期間與查詢不一致。')
            try:
                amount = Decimal(str(row['spend']))
            except (KeyError, InvalidOperation):
                raise AppError('Meta 帳號花費未回傳有效金額。') from None
        if not amount.is_finite() or amount < 0:
            raise AppError('Meta 帳號花費回傳金額不正確。')
        return {'spend_raw': str(amount), 'currency': info['currency'],
                'timezone': info.get('timezone_name', '未回傳'), 'since': start, 'until': end}

    def fetch_budget(self, account, start, end):
        """Read each ad's whole-period cost, rather than adding daily costs."""
        return self._fetch(account, start, end, budget=True)

    def _fetch(self, account, start, end, budget, overview=False):
        start, end = check_dates(start, end)
        account_id = "act_" + str(account["account_id"]).removeprefix("act_")
        if not re.fullmatch(r"act_\d+", account_id):
            raise AppError("Meta 帳號 ID 不正確。")
        info = self._get(account_id, {"fields": "name,currency,timezone_name"})
        currency = info.get("currency")
        if not currency:
            raise AppError("Meta 未回傳帳號幣別，已停止加總。")
        params = {"level": "ad", "fields": "date_start,campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,spend,impressions,inline_link_clicks,actions,action_values",
                  "time_range": json.dumps({"since": start, "until": end}), "time_increment": "all_days" if budget else 1,
                  "use_unified_attribution_setting": "true", "action_report_time": "impression", "limit": 500}
        if overview:
            params['fields'] += ',objective,video_thruplay_watched_actions,outbound_clicks,clicks'
        if budget:
            params['fields'] = 'date_start,date_stop,campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,spend'
        rows, seen_cursors = [], set()
        seen_ads = set()
        action = account.get("meta_action_type", "").strip()
        while True:
            data = self._get(f"{account_id}/insights", params)
            for item in data.get("data", []):
                if budget:
                    ad_id = item.get('ad_id')
                    if not ad_id or ad_id in seen_ads:
                        raise AppError('Meta 整段花費缺少廣告 ID 或重複回傳，已停止加總。')
                    seen_ads.add(ad_id)
                    if item.get('date_start') != start or item.get('date_stop') != end:
                        raise AppError('Meta 回傳走期與查詢區間不同，已停止加總。')
                    try:
                        cost = Decimal(str(item['spend']))
                    except (KeyError, InvalidOperation, ValueError):
                        raise AppError('Meta 未回傳有效花費，未當成零值。') from None
                    if not cost.is_finite() or cost < 0:
                        raise AppError('Meta 回傳非有效或負數花費，已停止加總。')
                actions = {}
                for entry in item.get("actions", []):
                    try:
                        actions[entry["action_type"]] = number(entry.get("value"))
                    except (AppError, TypeError, ValueError):
                        if entry.get("action_type") not in ACTION_TYPES:
                            raise
                        # Malformed optional interaction data must not hide spend/bookings.
                values = {x["action_type"]: number(x.get("value")) for x in item.get("action_values", [])}
                rows.append({"account_key": account["key"], "platform": "meta", "date": item["date_start"],
                             "campaign_id": item.get("campaign_id"), "campaign_name": item.get("campaign_name", ""),
                             "adset_id": item.get("adset_id"), "adset_name": item.get("adset_name", ""),
                             "ad_id": item.get("ad_id"), "ad_name": item.get("ad_name", ""), "channel": "META",
                             "currency": currency, "spend": number(item.get("spend")),
                             "impressions": number(item.get("impressions")), "clicks": number(item.get("inline_link_clicks")),
                             "conversions": actions.get(action, 0.0) if action and not budget else None,
                             "conversion_value": values.get(action, 0.0) if action and not budget else None,
                             "available_actions": sorted(actions)})
                if not budget:
                    rows[-1]['actions_raw'] = {x['action_type']:str(x.get('value','0')) for x in item.get('actions',[])}
                    rows[-1].update(meta_interaction_fields(item.get('actions', [])))
                    rows[-1]['spend_raw'] = item.get('spend')
                    rows[-1]['conversion_raw'] = next((x.get('value') for x in item.get('actions', []) if x.get('action_type') == action), '0') if action else None
                if overview:
                    rows[-1].update(campaign_objective=item.get('objective', ''),
                                    all_clicks=number(item.get('clicks', 0)),
                                    landing_views=actions.get('landing_page_view', 0.),
                                    outbound_clicks=sum(number(v.get('value')) for v in item.get('outbound_clicks', [])),
                                    video_thruplays=sum(number(v.get('value')) for v in item.get('video_thruplay_watched_actions', [])))
                if budget:
                    rows[-1].update(spend_raw=str(item['spend']), date_stop=end,
                                    attribution_unit='每則廣告／整段走期')
            paging = data.get("paging", {})
            if not paging.get("next"):
                break
            cursor = paging.get("cursors", {}).get("after")
            if not cursor or cursor in seen_cursors:
                raise AppError("Meta 分頁游標異常，未使用不完整數據。")
            seen_cursors.add(cursor)
            # 不跟隨含權杖的 next URL；只在同一官方 endpoint 更新 cursor。
            params["after"] = cursor
        if budget and rows:
            from mori.meta_names import refresh_names
            refresh_names(self._get, account, rows)
        return {"rows": rows, "currency": currency, "timezone": info.get("timezone_name", "未提供"),
                "account_name": info.get("name", account["name"]), "conversion_ready": conversion_ready(account) if not budget else False,
                "spend_basis": "meta_ad_whole_period" if budget else "daily"}


DEFAULT_GOOGLE_API_VERSION = "v26"


class GoogleProvider:
    def __init__(self, credentials, session=None):
        self.credentials = credentials
        self.session = session or requests.Session()
        for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"):
            if not credentials.get(key):
                raise AppError(f"尚未設定 {key}。")
        version = credentials.get("GOOGLE_API_VERSION") or DEFAULT_GOOGLE_API_VERSION
        if not re.fullmatch(r"v\d+", version):
            raise AppError("GOOGLE_API_VERSION 格式不正確。")
        self.root = f"https://googleads.googleapis.com/{version}"
        self._access_token = None

    def headers(self):
        if self._access_token is None:
            data = request_json(self.session, "POST", "https://oauth2.googleapis.com/token", data={
                "grant_type": "refresh_token", "client_id": self.credentials["GOOGLE_CLIENT_ID"],
                "client_secret": self.credentials["GOOGLE_CLIENT_SECRET"], "refresh_token": self.credentials["GOOGLE_REFRESH_TOKEN"]})
            self._access_token = data.get("access_token")
            if not self._access_token:
                raise AppError("Google 未回傳 access token，請重新授權。")
        headers = {"Authorization": f"Bearer {self._access_token}", "Content-Type": "application/json"}
        if self.credentials.get("GOOGLE_LOGIN_CUSTOMER_ID"):
            headers["login-customer-id"] = google_id(self.credentials["GOOGLE_LOGIN_CUSTOMER_ID"])
        # API access is managed by the OAuth client's Google Cloud project.
        # Developer tokens were sunset; do not send legacy credentials.
        return headers

    def query(self, account, query):
        customer_id = google_id(account["account_id"])
        data = request_json(self.session, "POST", f"{self.root}/customers/{customer_id}/googleAds:searchStream",
                            headers=self.headers(), json={"query": query})
        if isinstance(data, dict):
            data = [data]
        return [row for batch in data for row in batch.get("results", [])]

    def conversion_actions(self, account):
        rows = self.query(account, "SELECT conversion_action.id, conversion_action.name, conversion_action.status, conversion_action.primary_for_goal FROM conversion_action WHERE conversion_action.status != 'REMOVED'")
        return [{"id": str(x["conversionAction"]["id"]), "name": x["conversionAction"].get("name", ""),
                 "primary": x["conversionAction"].get("primaryForGoal", False)} for x in rows]

    def fetch(self, account, start, end):
        start, end = check_dates(start, end)
        infos = self.query(account, "SELECT customer.currency_code, customer.time_zone, customer.descriptive_name FROM customer LIMIT 1")
        if not infos or not infos[0].get("customer", {}).get("currencyCode"):
            raise AppError("Google 未回傳帳號幣別，已停止加總。")
        info = infos[0]["customer"]
        category = account.get('google_booking_category') == 'BOOK_APPOINTMENT'
        selected = account.get("google_conversion_mode", "selected") == "selected" and not category
        where = f"segments.date BETWEEN '{start}' AND '{end}'"
        # 先查成本，不能將 cost 跟 conversion_action 分段查詢混在一起，避免漏成本或重複加總。
        raw = self.query(account, "SELECT campaign.id, campaign.name, campaign.advertising_channel_type, segments.date, metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions, metrics.conversions_value FROM campaign WHERE " + where)
        conversion_map = {}
        ids = account.get("google_action_ids", [])
        if category:
            conversions = self.query(account, "SELECT campaign.id, segments.date, segments.conversion_action_category, metrics.conversions, metrics.conversions_value FROM campaign WHERE " + where + " AND segments.conversion_action_category = 'BOOK_APPOINTMENT'")
            seen = set()
            for row in conversions:
                if row.get('segments',{}).get('conversionActionCategory') != 'BOOK_APPOINTMENT':
                    raise AppError('Google 預約類別回傳不符，未混入其他轉換。')
                key = (str(row['campaign']['id']), row['segments']['date'])
                if key in seen: raise AppError('Google 預約類別資料重複，已停止加總。')
                seen.add(key)
                conversion_map[key] = (number(row.get('metrics',{}).get('conversions')), number(row.get('metrics',{}).get('conversionsValue')))
        if selected and ids:
            if any(not str(x).isdigit() for x in ids):
                raise AppError("Google 轉換動作 ID 不正確。")
            conversions = self.query(account, "SELECT campaign.id, segments.date, segments.conversion_action, metrics.all_conversions, metrics.all_conversions_value FROM campaign WHERE " + where)
            for row in conversions:
                if row["segments"]["conversionAction"].split("/")[-1] not in ids:
                    continue
                key = (str(row["campaign"]["id"]), row["segments"]["date"])
                total, value = conversion_map.get(key, (0.0, 0.0))
                conversion_map[key] = (total + number(row.get("metrics", {}).get("allConversions")),
                                       value + number(row.get("metrics", {}).get("allConversionsValue")))
        rows = []
        for row in raw:
            campaign, metrics = row["campaign"], row.get("metrics", {})
            key = (str(campaign["id"]), row["segments"]["date"])
            if category:
                total, value = conversion_map.get(key, (0., 0.))
            elif selected:
                total, value = conversion_map.get(key, (0.0, 0.0)) if ids else (None, None)
            else:
                total, value = number(metrics.get("conversions")), number(metrics.get("conversionsValue"))
            rows.append({"account_key": account["key"], "platform": "google", "date": key[1],
                         "campaign_id": key[0], "campaign_name": campaign.get("name", ""),
                         "adset_id": "", "adset_name": "", "ad_id": "", "ad_name": "",
                         "channel": campaign.get("advertisingChannelType", "UNKNOWN"), "currency": info["currencyCode"],
                         "spend": float(cost_from_micros(metrics)), "spend_raw": str(cost_from_micros(metrics)),
                         "impressions": number(metrics.get("impressions")), "clicks": number(metrics.get("clicks")),
                         "conversions": total, "conversion_value": value})
        return {"rows": rows, "currency": info["currencyCode"], "timezone": info.get("timeZone", "未提供"),
                "account_name": info.get("descriptiveName", account["name"]), "conversion_ready": category or conversion_ready(account)}

    def fetch_booking_model(self, account, start, end):
        """Dashboard/model policy: BOOK_APPOINTMENT category, Conversions column."""
        return self.fetch_model({**account, 'google_booking_category': 'BOOK_APPOINTMENT'}, start, end)

    def fetch_model(self, account, start, end):
        """Join selected booking events to the same ad/asset-group daily units.

        Costs are never queried together with conversion_action segmentation.
        An unsupported conversion query fails this model source, not the overview.
        """
        category = account.get('google_booking_category') == 'BOOK_APPOINTMENT'
        if not category and not conversion_ready(account):
            raise AppError('尚未設定 Google 訂位事件，不能建立檔期模型。')
        report = self.fetch_budget(account, start, end)
        selected = account.get('google_conversion_mode','selected') == 'selected' and not category
        allowed = set(map(str,account.get('google_action_ids',[])))
        ids_seen = set()
        all_seen=set();event_rows=[]
        values = {}
        for resource, unit, response_key in [('ad_group_ad','ad_group_ad.ad.id','adGroupAd'),
                                               ('asset_group','asset_group.id','assetGroup')]:
            is_asset = resource == 'asset_group'
            if not any((r.get('channel') == 'PERFORMANCE_MAX') == is_asset for r in report['rows']):
                continue
            fields = ['campaign.id',unit,'segments.date']
            fields += ['segments.conversion_action','metrics.all_conversions'] if selected else ['metrics.conversions']
            if category: fields += ['segments.conversion_action_category']
            sql = 'SELECT ' + ', '.join(fields) + ' FROM ' + resource + f" WHERE segments.date BETWEEN '{start}' AND '{end}'"
            sql += " AND campaign.advertising_channel_type " + ("= 'PERFORMANCE_MAX'" if is_asset else "!= 'PERFORMANCE_MAX'")
            if category: sql += " AND segments.conversion_action_category = 'BOOK_APPOINTMENT'"
            for item in self.query(account,sql):
                action = item.get('segments',{}).get('conversionAction','').split('/')[-1] if selected else 'BOOK_APPOINTMENT' if category else 'primary'
                if category and item.get('segments',{}).get('conversionActionCategory') != 'BOOK_APPOINTMENT':
                    raise AppError('Google 廣告明細的預約類別回傳不符。')
                uid = str(item[response_key]['id'] if is_asset else item[response_key]['ad']['id'])
                key = (str(item['campaign']['id']),uid,item['segments']['date'],is_asset)
                raw_event=Decimal(str(item.get('metrics',{}).get('allConversions' if selected else 'conversions',0)))
                if not raw_event.is_finite() or raw_event<0: raise AppError('歷史訂位事件數值不正確。')
                if (*key,action) in all_seen: raise AppError('Google 歷史事件明細重複。')
                all_seen.add((*key,action))
                event_rows.append({'campaign_id':key[0],'unit_id':uid,'date':key[2],'event_id':action,'value':str(raw_event)})
                if selected and action not in allowed:
                    continue
                if (*key,action) in ids_seen:
                    raise AppError('Google 模型訂位明細重複，已停止加總。')
                ids_seen.add((*key,action))
                raw = Decimal(str(item.get('metrics',{}).get('allConversions' if selected else 'conversions',0)))
                if not raw.is_finite() or raw < 0:
                    raise AppError('Google 訂位資料尚有無效值或負向調整，暫不建立模型。')
                values[key] = values.get(key,Decimal(0)) + raw
        known = set()
        for row in report['rows']:
            is_asset = bool(row.get('asset_group_id'))
            key = (str(row['campaign_id']),str(row.get('asset_group_id') or row.get('ad_id')),row['date'],is_asset)
            known.add(key)
            row['conversions'] = float(values.get(key,Decimal(0)))
            row['conversion_raw'] = str(values.get(key,Decimal(0)))
        if any(v != 0 for key,v in values.items() if key not in known):
            raise AppError('Google 訂位明細有尚未對應的廣告單位，模型暫不加總，避免漏列。')
        detailed = {}
        for row in report['rows']:
            key = (str(row['campaign_id']),row['date'])
            detailed[key] = detailed.get(key,Decimal(0)) + Decimal(row['conversion_raw'])
        for row in report['campaign_rows']:
            if row.get('conversions') is None or abs(detailed.get((str(row['campaign_id']),row['date']),Decimal(0))-Decimal(str(row['conversions']))) > Decimal('.000001'):
                raise AppError('Google 活動與廣告明細的訂位尚未同步，模型保留上次成功結果，稍後重新核對。')
        report['event_rows']=event_rows
        if category:
            report.update(booking_category='BOOK_APPOINTMENT', category_reconciled=True,
                          events_audited=True, event_catalog=[{'id':'BOOK_APPOINTMENT','name':'預約類別（轉換）'}],
                          model_basis='Google 預約類別（轉換）＋同一廣告／素材群組逐日花費')
            for row in report['rows']:row['booking_category']='BOOK_APPOINTMENT'
            return report
        try:
            metadata=self.query(account,'SELECT conversion_action.id, conversion_action.name, conversion_action.status FROM conversion_action')
            report['event_catalog']=[{'id':str(r['conversionAction']['id']),'name':r['conversionAction'].get('name','')} for r in metadata]
            report['events_audited']=True
        except Exception:
            report['event_catalog']=[];report['events_audited']=False
        report['model_basis'] = 'Google 同一廣告／素材群組逐日花費與指定訂位事件'
        return report

    def fetch_overview(self, account, start, end):
        # Project budget attribution needs ad / asset-group rows, not campaign totals.
        report = self.fetch_booking_model(account, start, end)
        for row in report['rows']:
            row['attribution_detail'] = True
        report['overview_warnings'] = []
        # Google interactions are intentionally not queried or persisted.
        report.pop('campaign_metrics', None)
        report['rows'] = [normalize_interaction_row(row) for row in report['rows']]
        try:
            share_rows = self.query(account, "SELECT campaign.id, segments.date, metrics.impressions, metrics.search_impression_share, metrics.search_budget_lost_impression_share, metrics.search_rank_lost_impression_share FROM campaign WHERE "
                                    + f"segments.date BETWEEN '{start}' AND '{end}' AND campaign.advertising_channel_type = 'SEARCH'")
            report['search_metrics'] = [{'campaign_id': str(r['campaign']['id']), 'date': r['segments']['date'],
                                        **r.get('metrics', {})} for r in share_rows]
        except AppError:
            report['overview_warnings'].append('搜尋曝光占比未取得；訂位與花費仍可查看。')
        # PMax supports its search share/rank view separately from Search;
        # never request or manufacture a PMax lost-budget share.
        try:
            rows = self.query(account, "SELECT campaign.id, segments.date, metrics.search_impression_share, metrics.search_rank_lost_impression_share FROM campaign WHERE "
                              + f"segments.date BETWEEN '{start}' AND '{end}' AND campaign.advertising_channel_type = 'PERFORMANCE_MAX'")
            report.setdefault('search_metrics', []).extend({'campaign_id': str(r['campaign']['id']),
                'date': r['segments']['date'], **r.get('metrics', {})} for r in rows)
        except AppError:
            report['overview_warnings'].append('PMAX 搜尋曝光／排名占比未取得；訂位與花費仍可查看。')
        report['share_period_metrics'] = []
        for channel in ('SEARCH', 'PERFORMANCE_MAX'):
            try:
                fields = 'campaign.id, metrics.search_impression_share, metrics.search_rank_lost_impression_share'
                if channel == 'SEARCH':
                    fields += ', metrics.search_budget_lost_impression_share'
                rows = self.query(account, 'SELECT ' + fields + ' FROM campaign WHERE '
                    + f"segments.date BETWEEN '{start}' AND '{end}' AND campaign.advertising_channel_type = '{channel}'")
                report['share_period_metrics'].extend({'campaign_id': str(r['campaign']['id']),
                    'since': str(start), 'until': str(end), **r.get('metrics', {})} for r in rows)
            except AppError:
                report['overview_warnings'].append(('搜尋' if channel == 'SEARCH' else 'PMAX') + '整段曝光占比未取得；仍可核對每日原始值。')
        report['budget_metrics'] = []
        try:
            rows = self.query(account, 'SELECT campaign.id, campaign.name, campaign.status, campaign.primary_status, campaign.primary_status_reasons, '
                'campaign_budget.id, campaign_budget.name, campaign_budget.amount_micros, campaign_budget.explicitly_shared, campaign_budget.period FROM campaign')
            checked = datetime.now(TAIPEI).isoformat(timespec='seconds')
            for item in rows:
                campaign, budget = item['campaign'], item.get('campaignBudget', {})
                identifier = str(campaign['id'])
                report['budget_metrics'].append({'scope': 'campaign', 'id': identifier,
                    'name': campaign.get('name'), 'budget_id': str(budget.get('id', '')),
                    'amount': str(cost_from_micros({'costMicros': budget['amountMicros']})) if budget.get('amountMicros') is not None else None,
                    'period': {'DAILY': '每日', 'CUSTOM_PERIOD': '自訂期間'}.get(budget.get('period'), budget.get('period', '未取得')),
                    'shared': budget.get('explicitlyShared', False), 'status': campaign.get('status'),
                    'primary_status': campaign.get('primaryStatus'), 'reasons': campaign.get('primaryStatusReasons', []), 'read_at': checked})
                for row in report['rows']:
                    if str(row['campaign_id']) == identifier:
                        row['current_status'] = campaign.get('status')
        except AppError:
            report['overview_warnings'].append('Google 目前預算／投放狀態未取得；歷史花費仍可查看。')
        return report

    def fetch_account_spend(self, account, start, end):
        start, end = check_dates(start, end)
        infos = self.query(account, 'SELECT customer.currency_code, customer.time_zone FROM customer LIMIT 1')
        if not infos or not infos[0].get('customer', {}).get('currencyCode'):
            raise AppError('Google 未回傳帳號幣別，已停止加總。')
        rows = self.query(account, "SELECT metrics.cost_micros FROM customer WHERE segments.date BETWEEN '" + start + "' AND '" + end + "'")
        if len(rows) > 1:
            raise AppError('Google 帳號總花費回傳多筆資料，已停止加總。')
        amount = Decimal(0)
        if rows:
            try:
                raw = str(rows[0]['metrics']['costMicros'])
                if not re.fullmatch(r'\d+', raw):
                    raise ValueError()
                amount = Decimal(raw) / Decimal(1_000_000)
            except (KeyError, ValueError, InvalidOperation):
                raise AppError('Google 帳號花費未回傳有效整數 micros。') from None
        return {'spend_raw': str(amount), 'currency': infos[0]['customer']['currencyCode'],
                'timezone': infos[0]['customer'].get('timeZone', '未回傳'), 'since': start, 'until': end}

    def fetch_budget(self, account, start, end):
        """Non-PMax ad/day and PMax asset-group/day cost, joined to current copy."""
        from mori.google_creatives import normalize, query_fields, reconcile
        start, end = check_dates(start, end)
        read_started = datetime.now(TAIPEI).isoformat(timespec="seconds")
        report = self.fetch(account, start, end)
        campaign_rows = report['rows']
        rows = []
        where = f"segments.date BETWEEN '{start}' AND '{end}'"
        common = ['campaign.id', 'campaign.name', 'campaign.advertising_channel_type',
                  'segments.date', 'metrics.cost_micros', 'metrics.impressions', 'metrics.clicks']

        def cost_row(item):
            campaign, metrics = item['campaign'], item.get('metrics', {})
            return {'account_key': account['key'], 'platform': 'google',
                    'date': item['segments']['date'], 'campaign_id': str(campaign['id']),
                    'campaign_name': campaign.get('name', ''),
                    'channel': campaign.get('advertisingChannelType', 'UNKNOWN'),
                    'currency': report['currency'], 'spend': float(cost_from_micros(metrics)), 'spend_raw': str(cost_from_micros(metrics)),
                    'impressions': number(metrics.get('impressions')), 'clicks': number(metrics.get('clicks')),
                    'conversions': None, 'conversion_value': None}

        if any(r['channel'] != 'PERFORMANCE_MAX' for r in campaign_rows):
            fields = common + ['ad_group.id', 'ad_group.name', 'ad_group_ad.ad.id', 'ad_group_ad.ad.type'] + query_fields()
            query = ('SELECT ' + ', '.join(fields) + ' FROM ad_group_ad WHERE ' + where +
                     " AND campaign.advertising_channel_type != 'PERFORMANCE_MAX'")
            for item in self.query(account, query):
                group, ad = item.get('adGroup', {}), item['adGroupAd']['ad']
                rows.append({**cost_row(item), **normalize(ad),
                             'adset_id': str(group.get('id', '')), 'adset_name': group.get('name', ''),
                             'ad_id': str(ad['id']), 'ad_name': 'ID ' + str(ad['id']),
                             'ad_type': ad.get('type', 'UNKNOWN'), 'attribution_unit': '廣告',
                             'asset_group_id': '', 'asset_group_name': ''})

        if any(r['channel'] == 'PERFORMANCE_MAX' for r in campaign_rows):
            # Read text independently of metrics. Multiple matching assets must never
            # multiply the daily cost of an asset group.
            assets = self.query(account,
                "SELECT asset_group.id, asset_group_asset.field_type, asset.text_asset.text "
                "FROM asset_group_asset WHERE campaign.advertising_channel_type = 'PERFORMANCE_MAX' "
                "AND asset_group_asset.status != 'REMOVED' "
                "AND asset_group_asset.field_type IN ('HEADLINE', 'LONG_HEADLINE', 'DESCRIPTION', 'LONG_DESCRIPTION')")
            copy = {}
            for item in assets:
                group_id = str(item['assetGroup']['id'])
                text = item.get('asset', {}).get('textAsset', {}).get('text')
                if not text:
                    continue
                role = item['assetGroupAsset'].get('fieldType')
                key = 'headlines' if role in ('HEADLINE', 'LONG_HEADLINE') else 'descriptions'
                copy.setdefault(group_id, {'headlines': [], 'descriptions': []})[key].append(text)
            fields = common + ['asset_group.id', 'asset_group.name', 'asset_group.path1', 'asset_group.path2']
            query = ('SELECT ' + ', '.join(fields) + ' FROM asset_group WHERE ' + where +
                     " AND campaign.advertising_channel_type = 'PERFORMANCE_MAX'")
            for item in self.query(account, query):
                group = item['assetGroup']
                group_id = str(group['id'])
                texts = copy.get(group_id, {'headlines': [], 'descriptions': []})
                rows.append({**cost_row(item),
                             'adset_id': '', 'adset_name': '', 'ad_id': '', 'ad_name': '',
                             'asset_group_id': group_id, 'asset_group_name': group.get('name', ''),
                             'ad_type': 'PERFORMANCE_MAX', 'attribution_unit': '素材群組',
                             'headlines': sorted(set(texts['headlines'])),
                             'descriptions': sorted(set(texts['descriptions'])),
                             'paths': [p for p in [group.get('path1'), group.get('path2')] if p],
                             'available_fields': ['headlines', 'descriptions', 'paths']})
        report['warnings'] = reconcile(campaign_rows, rows, live_date=datetime.now(TAIPEI).date())
        report['campaign_rows'] = campaign_rows
        report['read_started'] = read_started
        report['read_finished'] = datetime.now(TAIPEI).isoformat(timespec='seconds')
        report['rows'] = rows
        report['attribution_detail'] = True
        return report


def provider_for(account, credentials, session=None):
    if account["platform"] == "meta":
        return MetaProvider(credentials, session)
    if account["platform"] == "google":
        return GoogleProvider(credentials, session)
    raise AppError("不支援的廣告平台。")

