"""Private compressed read snapshots; no time-based advertising refresh."""
import base64
import copy
import gzip
import hashlib
import json
import math
from datetime import date, datetime
from decimal import Decimal

from mori.core import AppError


def _plain(value):
    if isinstance(value, dict):
        return {str(k): _plain(v) for k,v in value.items()
                if not any(word in str(k).lower() for word in ('token','secret','password','authorization','credentials'))}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return {'__mori_decimal__':str(value)} if value.is_finite() else None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise AppError('快照含不支援的資料格式，未寫入。')


def _restore(value):
    if isinstance(value, dict):
        if set(value)=={'__mori_decimal__'}:
            return Decimal(value['__mori_decimal__'])
        return {k:_restore(v) for k,v in value.items()}
    if isinstance(value,list):
        return [_restore(v) for v in value]
    return value


def snapshot_key(settings, keys, period, selected, context):
    # Finance/display changes reuse raw ads; attribution and conversion changes do not.
    accounts = [a for a in settings.get('accounts', []) if a['key'] in keys]
    relevant = [p for p in settings.get('projects', []) if p.get('account_key') in keys]
    rules = [{k:v for k,v in p.items() if k not in ('budget','name','status')} for p in relevant]
    payload = [accounts, rules, settings.get('festival_model', {}).get('booking_timelines', {}),
               settings.get('project_groups',[]), sorted(keys), list(map(str,period)), selected, context]
    return hashlib.sha256(json.dumps(payload,sort_keys=True,default=str).encode()).hexdigest()


class SnapshotCache:
    def __init__(self, store, memory, limit=4):
        self.store, self.memory, self.limit = store, memory, limit
        self.warning = ''

    def _remember(self, key, value, sha):
        self.memory.pop(key, None)
        self.memory[key] = (copy.deepcopy(value), sha)
        while len(self.memory)>self.limit:
            self.memory.pop(next(iter(self.memory)))

    def get(self, key):
        if key in self.memory:
            return copy.deepcopy(self.memory[key][0])
        if self.store is None:
            self._remember(key,None,None)
            return None
        sha = None
        try:
            envelope, sha = self.store.read('overview-snapshots/'+key+'.json', {})
            if not envelope:
                self._remember(key,None,sha)
                return None
            if envelope.get('schema_version')!=1 or envelope.get('key')!=key:
                raise ValueError()
            packed=base64.b64decode(envelope['gzip_base64'],validate=True)
            if len(packed)>850_000:
                raise ValueError()
            import io
            with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream:
                raw=stream.read(64_000_001)
            if len(raw)>64_000_000 or hashlib.sha256(raw).hexdigest()!=envelope['sha256']:
                raise ValueError()
            result=json.loads(raw,object_hook=lambda obj: Decimal(obj['__mori_decimal__']) if set(obj)=={'__mori_decimal__'} else obj)
            if not isinstance(result,dict):
                raise ValueError()
            self._remember(key,result,sha)
            return result
        except Exception:
            self.warning='保存快照暫時無法讀取；不會自行重查廣告平台。可重新整理重試，或按重新讀取歷史數據。'
            self._remember(key,None,sha)
            return None

    def put(self, key, payload, complete=True):
        if not complete:
            return False  # Never replace a successful snapshot with partial/failed data.
        try:
            value=_plain(payload)
            sha=self.memory.get(key,(None,None))[1]
            self._remember(key,_restore(value),sha)
            if self.store is None:
                return False
            raw=json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
            if len(raw)>64_000_000:
                raise ValueError()
            envelope={'schema_version':1,'key':key,'sha256':hashlib.sha256(raw).hexdigest(),
                'gzip_base64':base64.b64encode(gzip.compress(raw,compresslevel=6,mtime=0)).decode()}
            if len(json.dumps(envelope).encode())>850_000:
                raise ValueError()
            new_sha=self.store.write('overview-snapshots/'+key+'.json',envelope,sha,
                message='保存廣告資料快照 [skip ci]')
            self._remember(key,_restore(value),new_sha)
            return True
        except Exception:
            self.warning='本次資料可使用，但未能永久保存快照；重新開啟後可能需要再次讀取。'
            return False
