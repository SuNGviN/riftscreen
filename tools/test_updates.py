# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Checks the update notice: version comparison, the test parameter, hiding a version and
turning the check off. No network: GitHub's answer is faked."""
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
import app  # noqa: E402

fails = 0


def check(what, ok):
    global fails
    print(('ok   ' if ok else 'FAIL ') + what)
    fails += not ok


check('versions are read', app.parse_version('v1.2.4') == (1, 2, 4) and app.parse_version('1.10') == (1, 10))
check('not a version is ignored', app.parse_version('latest') is None)
check('1.10.0 is newer than 1.9.9', app.parse_version('1.10.0') > app.parse_version('1.9.9'))

answer = {}


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


app.urllib.request.urlopen = lambda req, timeout: Resp(json.dumps(answer).encode())

a = app.App.__new__(app.App)
a.version = '1.2.4'
a.update = None
a.settings = app.Settings.__new__(app.Settings)
dict.update(a.settings, app.DEFAULTS)
a.settings.path = os.path.join(tempfile.mkdtemp(), 'settings.json')
a.settings.save = lambda: None

answer = {'tag_name': 'v1.2.5', 'html_url': 'https://github.com/SuNGviN/riftscreen/releases/tag/v1.2.5'}
a.check_updates()
check('a newer release shows the notice', a.update_notice() == {'version': '1.2.5', 'current': '1.2.4', 'quiet': False})
check('the release page link is kept', a.update['url'].endswith('/releases/tag/v1.2.5'))

a.update = None
answer = {'tag_name': 'v1.2.4', 'html_url': 'https://github.com/SuNGviN/riftscreen/releases/tag/v1.2.4'}
a.check_updates()
check('the same version shows nothing', a.update_notice() is None)

a.update = None
answer = {'tag_name': 'v2.0.0', 'html_url': 'https://example.com/evil'}
a.check_updates()
check('a link elsewhere is replaced by the releases page', a.update['url'] == app.RELEASES_URL)

a.settings['update_skip'] = '2.0.0'
check('a hidden version keeps a quiet button', a.update_notice()['quiet'] is True)
a.settings['update_skip'] = ''

a.settings['check_updates'] = False
check('the check turned off shows nothing', a.update_notice() is None)
a.settings['check_updates'] = True

a.update = None
sys.argv.extend(['--fake-update', '1.3.0'])
a.check_updates()
check('--fake-update shows that version', a.update_notice() == {'version': '1.3.0', 'current': '1.2.4', 'quiet': False})

print('ok: all checks passed' if not fails else f'{fails} check(s) failed')
sys.exit(1 if fails else 0)
