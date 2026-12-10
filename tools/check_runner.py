"""Offline smoke test using only requirements-runner.txt, before UI packages install."""
from __future__ import annotations

import copy
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mori.core import default_settings, validate_settings
from mori import runner, festival_model


class OfflineStore:
    def __init__(self, *args, **kwargs):
        self.config = default_settings()
        self.config['festival_model'] = {'enabled': False}

    def settings(self):
        return copy.deepcopy(self.config), None

    def runtime(self):
        return {'completed_slots': [], 'receipts': {}, 'runs': []}, None

    def read(self, path, default=None):
        assert path == 'credentials.encrypted.json'
        return copy.deepcopy(default), None


def check():
    validate_settings(default_settings())
    with patch.dict(os.environ, {}, clear=True), \
         patch('mori.runner.GitHubStore', OfflineStore), \
         patch('mori.storage.GitHubStore', OfflineStore), \
         patch.object(sys, 'argv', ['runner']):
        assert runner.main() == 0, 'Disabled monitor must exit normally.'
        assert festival_model.main() == 0, 'Disabled model must exit normally.'
    assert 'pandas' not in sys.modules, 'Schedulers must not import table rendering dependencies.'
    assert 'streamlit' not in sys.modules, 'Schedulers must not import web UI dependencies.'
    print('Runner smoke passed: settings, disabled monitor and disabled model; no network or notifications.')


if __name__ == '__main__':
    check()
