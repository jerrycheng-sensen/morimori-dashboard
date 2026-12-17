from pathlib import Path
import subprocess
import shutil
import xml.etree.ElementTree as ET
from copy import deepcopy
from streamlit.testing.v1 import AppTest
from mori.design_system import stylesheet
from mori.interface import brand_html
from mori.workspace_shell import PAGES

ROOT=Path(__file__).parents[1]


def test_glyph_is_the_original_last_four_logo_paths_and_brand_has_landing_target():
    paths=lambda file:[e.attrib for e in ET.parse(file).getroot().iter() if e.tag.endswith('}path')]
    assert paths(ROOT/'assets/mori-meat-glyph.svg')==paths(ROOT/'assets/mori-logo-white.svg')[-4:]
    assert 'id="mori-brand-target"' in brand_html() and 'data:image/svg+xml;base64,' in brand_html()
    from mori.interface import asset_uri
    assert asset_uri('mori-logo-white.svg') in brand_html()
    assert '<strong>森森燒肉</strong>' not in brand_html()
    css=stylesheet()
    assert 'prefers-reduced-motion' in css and 'mori-brand-shell' in css


def test_client_motion_timers_skip_replay_and_reduced_motion():
    assert shutil.which('node'),'Node is required for client animation checks.'
    result=subprocess.run(['node','--test',str(ROOT/'tests/interface_motion.test.mjs')],capture_output=True,text=True,encoding='utf-8',timeout=30)
    assert result.returncode==0,result.stdout+'\n'+result.stderr


def test_motion_preferences_and_all_native_pages_keep_the_loaded_business_snapshot(monkeypatch):
    monkeypatch.setenv('DEMO_MODE','true')
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=20).run()
    app.button(key='overview_read').click().run()
    snapshot=deepcopy(app.session_state['report_view'])
    app.toggle(key='appearance_intro').set_value(False).run()
    app.toggle(key='appearance_reduce_motion').set_value(True).run()
    assert app.button(key='appearance_replay').disabled
    app.toggle(key='appearance_intro').set_value(True).run()
    app.toggle(key='appearance_reduce_motion').set_value(False).run()
    app.button(key='appearance_replay').click().run()
    assert not app.exception and app.session_state['report_view']==snapshot
    assert app.session_state['appearance_replay_id']==1
    for page in ['專案預算','異常規則','通知排程','執行紀錄','帳號與串接','API 與權杖設定','數據總覽']:
        app.button(key='workspace_nav_' + str([label for label, _ in PAGES].index(page))).click().run()
        assert not app.exception,page
        assert app.session_state['report_view']==snapshot
    assert app.session_state['appearance_reduce_motion'] is False


def test_workspace_shortcuts_keep_loaded_reports_and_track_selected_native_button(monkeypatch):
    monkeypatch.setenv('DEMO_MODE', 'true')
    app=AppTest.from_file(str(ROOT/'app.py'), default_timeout=20).run()
    app.button(key='overview_read').click().run()
    snapshot=deepcopy(app.session_state['report_view'])
    for shortcut, page in [('workspace_quick_budget', '專案預算'), ('workspace_quick_overview', '數據總覽')]:
        app.button(key=shortcut).click().run()
        assert not app.exception
        assert app.session_state['navigation_page'] == page
        assert app.session_state['report_view'] == snapshot
        navigation=[app.button(key=f'workspace_nav_{i}') for i in range(len(PAGES))]
        assert [b.label for b in navigation] == [label for label, _ in PAGES]
        assert [b.label for b in navigation if b.proto.type == 'primary'] == [page]
    app.session_state['overview_budget_target']='demo-project'
    app.run()
    assert not app.exception
    assert app.session_state['navigation_page'] == '專案預算'
    assert 'overview_budget_target' not in app.session_state
    assert app.session_state['budget_selected_project'] == 'all'  # Unknown project safely falls back.
    assert app.session_state['report_view'] == snapshot
