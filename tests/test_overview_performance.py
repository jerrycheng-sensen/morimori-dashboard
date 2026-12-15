"""Regression tests for eliminated automatic work, not arbitrary latency targets."""
from datetime import date
from unittest.mock import Mock
from mori.overview_performance import optional_benchmarks, export_signature


def test_history_is_opt_in_session_scoped_and_invalidated_by_settings_or_credentials(monkeypatch):
    collector = Mock(return_value={'projects':[{'name':'歷史檔期'}], 'errors':[]})
    monkeypatch.setattr('mori.overview_benchmarks.collect_benchmarks', collector)
    state={};settings={'projects':[]};fetch=Mock()
    assert optional_benchmarks(state,settings,['m'],date(2026,12,15),fetch)['not_loaded']
    collector.assert_not_called()
    first=optional_benchmarks(state,settings,['m'],date(2026,12,15),fetch,refresh=True,context='account-a')
    assert 'updated_at' in first and collector.call_count==1
    assert optional_benchmarks(state,settings,['m'],date(2026,12,16),fetch,context='account-a')==first
    assert collector.call_count==1
    assert optional_benchmarks(state,{'projects':[{'id':'changed'}]},['m'],date(2026,12,16),fetch,context='account-a')['not_loaded']
    assert optional_benchmarks(state,settings,['m'],date(2026,12,16),fetch,context='account-b')['not_loaded']
    assert optional_benchmarks({},settings,['m'],date(2026,12,16),fetch,context='account-a')['not_loaded']
    fetch.assert_not_called()


def test_export_key_changes_with_snapshot_project_period_finance_and_completeness():
    settings={};view={'at':'first','keys':['m']};period=('2026-10-01','2026-10-31')
    base=export_signature(settings,'f',period,view)
    assert export_signature(settings,'f',period,view)==base
    assert export_signature({'overview_economics':{'f':{'ticket':'1500'}}},'f',period,view)!=base
    assert export_signature(settings,'other',period,view)!=base
    assert export_signature(settings,'f',('2026-10-01','2026-10-30'),view)!=base
    assert export_signature(settings,'f',period,{**view,'at':'refreshed'})!=base
    assert export_signature(settings,'f',period,view,extra=['meta'])!=base


def export_app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_string('''
import streamlit as st
from mori.report_exports import render_lazy_downloads, bundle
source=st.selectbox('來源',['first','second'],key='source')
def build():
    st.session_state.calls=st.session_state.get('calls',0)+1
    if st.session_state.get('fail'):raise RuntimeError('DO_NOT_DISCLOSE_SECRET')
    return bundle({'source':source},{'rows':[{'spend':'100.123456789'}]})
render_lazy_downloads(build,source,key='test_export',inline=True)
''',default_timeout=20)


def test_exports_do_not_build_on_navigation_and_format_switch_only_uses_prepared_report():
    app=export_app();app.run()
    assert not app.exception and 'calls' not in app.session_state
    assert len(app.get('download_button'))==0
    app.button(key='test_export_prepare').click().run()
    assert not app.exception and app.session_state.calls==1
    assert len(app.get('download_button'))==1
    app.radio(key='test_export_format').set_value('CSV').run()
    assert not app.exception and app.session_state.calls==1
    assert b'100.123456789' in app.session_state['test_export_cache'][1]
    app.selectbox(key='source').set_value('second').run()
    assert not app.exception and app.session_state.calls==1
    assert len(app.get('download_button'))==0
    app.button(key='test_export_prepare').click().run()
    assert not app.exception and app.session_state.calls==2


def test_export_failure_does_not_expose_exception_or_offer_old_download():
    app=export_app();app.run()
    app.button(key='test_export_prepare').click().run()
    app.session_state['fail']=True
    app.button(key='test_export_prepare').click().run()
    assert not app.exception and len(app.get('download_button'))==0
    assert app.error and 'DO_NOT_DISCLOSE_SECRET' not in str(app.error)
