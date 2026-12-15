import copy
from decimal import Decimal
from unittest.mock import Mock, patch
from concurrent.futures import ThreadPoolExecutor
import pytest
from mori.overview_snapshots import SnapshotCache, snapshot_key
from mori.report_exports import DeferredExport, bundle

class Store:
    def __init__(self):self.data={};self.reads=0;self.writes=0
    def read(self,path,default):
        self.reads+=1
        return copy.deepcopy(self.data.get(path,default)),str(self.writes) if path in self.data else None
    def write(self,path,value,sha,**kwargs):
        assert sha==(str(self.writes) if path in self.data else None)
        self.writes+=1;self.data[path]=copy.deepcopy(value)
        return str(self.writes)


def test_persistent_snapshot_survives_browser_restart_and_preserves_precision():
    store=Store();cache=SnapshotCache(store,{})
    assert cache.get('scope') is None
    view={'reports':[{'rows':[{'spend':Decimal('123.00000000000000000001')}]}], 'at':'original', 'token':'secret'}
    assert cache.put('scope',view)
    assert cache.get('scope')['reports']==view['reports']
    assert 'secret' not in str(store.data)
    fresh=SnapshotCache(store,{})
    got=fresh.get('scope')
    assert got['at']=='original' and got['reports'][0]['rows'][0]['spend']==Decimal('123.00000000000000000001')
    got['reports'].clear()
    assert fresh.get('scope')['reports'] and store.reads==2
    assert fresh.put('scope',{'at':'new'}) and SnapshotCache(store,{}).get('scope')['at']=='new'


def test_partial_failure_cannot_replace_successful_snapshot():
    store=Store();cache=SnapshotCache(store,{})
    cache.get('key');cache.put('key',{'at':'good'})
    assert not cache.put('key',{'at':'bad','errors':['failed']},complete=False)
    assert cache.get('key')=={'at':'good'} and store.writes==1
    store.data['overview-snapshots/key.json']['sha256']='corrupt'
    fresh=SnapshotCache(store,{})
    assert fresh.get('key') is None and fresh.warning
    assert fresh.get('key') is None and store.reads==2


def test_write_failure_keeps_current_view_and_reports_failure():
    store=Store();store.write=Mock(side_effect=RuntimeError('PRIVATE_TOKEN'))
    cache=SnapshotCache(store,{})
    assert not cache.put('x',{'at':'new'})
    assert cache.get('x')=={'at':'new'} and '永久保存' in cache.warning and 'PRIVATE_TOKEN' not in cache.warning


def test_cache_scope_isolated_by_account_conversion_dates_and_project_but_not_finance():
    settings={'accounts':[{'key':'m','account_id':'1','meta_action_type':'purchase'}],
        'projects':[{'id':'p','account_key':'m','name':'title','budget':100,'start':'2026-01-01'}]}
    key=lambda s=settings,period=('2026-01-01','2026-01-07'),selected='p',ctx='credential-a':snapshot_key(s,['m'],period,selected,ctx)
    first=key();changed=copy.deepcopy(settings)
    changed['festival_model']={'economics':{'ticket':2000}};changed['projects'][0]['budget']=300
    assert key(changed)==first
    assert key(ctx='credential-b')!=first and key(selected='all')!=first
    assert key(period=('2026-01-01','2026-01-08'))!=first
    changed['accounts'][0]['meta_action_type']='other'
    assert key(changed)!=first


def test_native_downloads_appear_without_building_and_source_change_invalidates():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_string('''
import streamlit as st
from mori.report_exports import render_direct_downloads,bundle
source=st.selectbox('來源',['first','second'])
render_direct_downloads(lambda:bundle({'source':source},{'rows':[{'spend':'10.123456789'}]}),source,key='direct',inline=True)
''').run()
    assert not app.exception and len(app.get('download_button'))==3
    first=app.session_state['direct_deferred'][1]
    assert first.report is None and not first.files
    with ThreadPoolExecutor(3) as pool:
        files=list(pool.map(first.data,['CSV','CSV','JSON']))
    assert files[0]==files[1] and b'10.123456789' in files[0]
    app.run();assert app.session_state['direct_deferred'][1] is first
    app.selectbox[0].set_value('second').run()
    assert app.session_state['direct_deferred'][1] is not first
    assert app.session_state['direct_deferred'][1].report is None


def test_download_threads_share_one_factory_and_sanitize_failures():
    factory=Mock(return_value=bundle({}, {'rows':[{'a':'1'}]}));holder=DeferredExport(factory)
    with ThreadPoolExecutor(3) as pool:list(pool.map(holder.data,['CSV','JSON','CSV']))
    factory.assert_called_once()
    broken=DeferredExport(Mock(side_effect=ValueError('PRIVATE_TOKEN')))
    with pytest.raises(RuntimeError,match='下載檔案產生失敗') as exc:broken.data('CSV')
    assert 'PRIVATE_TOKEN' not in str(exc.value)


def test_app_navigation_reuses_snapshot_and_force_is_explicit(monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('DEMO_MODE','true')
    app=AppTest.from_file(str(Path(__file__).parents[1]/'app.py'),default_timeout=25).run()
    app.button(key='overview_read').click().run()
    assert not app.exception
    original=app.session_state['report_view']['at']
    with patch('mori.providers.provider_for',side_effect=AssertionError('No API on navigation')):
        app.radio(key='overview_report_mode').set_value('地區成效').run()
        app.radio(key='overview_report_mode').set_value('專案成效').run()
        app.button(key='overview_read').click().run()
    assert not app.exception and app.session_state['report_view']['at']==original
    assert app.session_state['overview_using_snapshot']
    app.button(key='overview_force_refresh').click().run()
    assert not app.exception and app.session_state['report_view']['at']!=original


def test_live_reopen_restores_private_snapshot_without_ad_api_and_failed_refresh_keeps_it(monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from mori.storage import GitHubStore
    app_path=str(Path(__file__).parents[1]/'app.py')
    monkeypatch.setenv('DEMO_MODE','true')
    demo=AppTest.from_file(app_path,default_timeout=25).run()
    demo.button(key='overview_read').click().run()
    from mori.core import default_settings
    settings=default_settings()
    settings['accounts']=[{'key':'demo_meta','name':'Meta','platform':'meta','account_id':'123456','meta_action_type':'purchase'},
        {'key':'demo_google','name':'Google','platform':'google','account_id':'1234567890','google_conversion_mode':'selected','google_action_ids':['123']}]
    reports=copy.deepcopy(demo.session_state['report_view']['reports'])
    monkeypatch.setenv('DEMO_MODE','false')
    disk=Store()
    def open_app():
        app=AppTest.from_file(app_path,default_timeout=25)
        app.secrets.update({'STATE_REPO':'owner/private','STATE_TOKEN':'test-only'})
        return app.run()
    with patch.object(GitHubStore,'settings',return_value=(settings,None)), \
         patch.object(GitHubStore,'read',side_effect=disk.read), \
         patch.object(GitHubStore,'write',side_effect=disk.write), \
         patch('mori.vault.resolve_credentials',return_value={}), \
         patch('mori.ui_performance.fetch_accounts',return_value=(reports,[])) as fetch:
        first=open_app()
        assert not first.exception and fetch.call_count==0
        first.button(key='overview_read').click().run()
        assert not first.exception and fetch.call_count==1 and disk.writes==1
        original=first.session_state['report_view']['at']
        reopened=open_app()
        assert not reopened.exception and fetch.call_count==1
        assert reopened.session_state['report_view']['at']==original
        reopened.radio(key='overview_report_mode').set_value('地區成效').run()
        assert not reopened.exception and fetch.call_count==1
        fetch.return_value=(reports[:1],['讀取失敗'])
        reopened.button(key='overview_force_refresh').click().run()
        assert not reopened.exception and fetch.call_count==2 and disk.writes==1
        assert reopened.session_state['report_view']['at']==original
        assert reopened.session_state['report_view']['refresh_errors']==['讀取失敗']
        assert any('保留上次完整快照' in x.value for x in reopened.warning)
