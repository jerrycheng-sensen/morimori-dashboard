from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from streamlit.testing.v1 import AppTest
from mori.storage import GitHubStore


def test_masked_form_saves_applies_and_platform_fields_switch():
    saved = {}
    def read(self, path, default=None):
        return saved.get(path, default), ('sha' if path in saved else None)
    def write(self, path, data, sha, **kwargs):
        saved[path] = data
        return 'sha'
    at = AppTest.from_file(str(Path(__file__).parents[1] / 'app.py'), default_timeout=20)
    at.secrets.update({'APP_PASSWORD': 'test-password-12345', 'STATE_REPO': 'owner/private',
                       'STATE_TOKEN': 'test-bootstrap', 'CREDENTIALS_KEY': Fernet.generate_key().decode()})
    with patch.object(GitHubStore, 'read', read), patch.object(GitHubStore, 'write', write):
        at.run()
        next(b for b in at.sidebar.button if b.label == 'API 與權杖設定').click().run()
        assert not at.exception
        assert not any(w.label in {'Meta API 版本', 'Google API 版本', '舊制開發人員權杖（已停用，不需填寫）'} for w in at.text_input)
        assert any('系統預設，免填' in d.value.to_string() for d in at.dataframe)
        token_field = next(w for w in at.text_input if w.label == 'Meta 廣告讀取權杖')
        assert token_field.proto.type == token_field.proto.PASSWORD
        token_field.set_value('secret-only-in-memory')
        next(b for b in at.button if b.label == '加密儲存並套用').click().run()
        assert not at.exception
        assert 'credentials.encrypted.json' in saved
        assert 'secret-only-in-memory' not in str(saved)
        token_field = next(w for w in at.text_input if w.label == 'Meta 廣告讀取權杖')
        assert token_field.value == ''
        assert any('加密表單' in d.value.to_string() for d in at.dataframe)
        next(b for b in at.sidebar.button if b.label == '帳號與串接').click().run()
        assert not any('訂位轉換動作 ID' in w.label for w in at.text_input)
        at.selectbox(key='account_platform_new').set_value('google').run()
        assert not at.exception
        assert not any('訂位轉換動作 ID' in w.label for w in at.text_input)
        assert any('預約類別的「轉換」' in w.value for w in at.caption)
        assert not any('訂位事件代碼' in w.label for w in at.text_input)
        at.text_input(key='account_name_new').set_value('Synthetic Google')
        at.text_input(key='account_id_new').set_value('123456')
        next(b for b in at.button if b.label == '新增帳號').click().run()
        assert not at.exception
        account = saved['settings.json']['accounts'][0]
        assert account['google_booking_category'] == 'BOOK_APPOINTMENT'
        assert account['google_action_ids'] == []


def test_first_use_generates_one_stable_key_and_unlocks_after_deployment_setup():
    def panel():
        from mori.connection_ui import connection_panel
        connection_panel(None, {}, lambda key: "", [], False)
    at = AppTest.from_function(panel, default_timeout=15).run()
    assert not at.exception
    assert next(b for b in at.button if b.label == '加密儲存並套用').disabled
    at.button(key='generate_vault_key').click().run()
    assert not at.exception
    assert 'CREDENTIALS_KEY' in at.code[0].value
    first = at.code[0].value
    at.button(key='generate_vault_key').click().run()
    assert at.code[0].value == first
