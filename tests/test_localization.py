import json
import os
import re
import sys
import unittest
from html.parser import HTMLParser
from importlib.resources import files
from unittest.mock import patch

import trackplayer_config as config
import trackplayer_i18n as i18n
import trackplayer_web as web


class TemplateText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ('aria-label', 'title', 'placeholder', 'data-tip') and value:
                self.handle_data(value)

    def handle_data(self, data):
        if re.search('[一-鿿]', data):
            self.labels.add(data.strip())


class LocalizationTests(unittest.TestCase):
    def test_translations_cover_template_and_scripts(self):
        html = TemplateText()
        html.feed(web.INDEX_HTML)
        ui = i18n.catalog('locales.json')
        self.assertEqual(html.labels - {v['zh-CN'] for v in ui.values()}, set())
        for asset in web.STATIC_FILES:
            if asset.endswith('.js'):
                code = web._asset_text(asset)
                keys = set(re.findall(r"\bt\('([^']+)'", code))
                self.assertFalse(keys - ui.keys(), (asset, keys - ui.keys()))

    def test_both_languages_share_all_placeholders(self):
        for name in ('python.json', 'locales.json'):
            for key, item in i18n.catalog(name).items():
                with self.subTest(key=key):
                    self.assertEqual(set(item), {'en', 'zh-CN'})
                    self.assertTrue(all(v.strip() for v in item.values()))
                    self.assertEqual(*[sorted(re.findall(r'{(\w+)', v)) for v in item.values()])

    def test_language_precedence_and_fallback(self):
        self.assertEqual(i18n.resolve(None, 'zh_Hans_CN'), 'zh-CN')
        self.assertEqual(i18n.resolve('en', 'zh_CN'), 'en')
        self.assertEqual(i18n.resolve('bad', 'fr_FR'), 'en')
        with patch.object(i18n, 'language', 'zh-CN'), patch.dict(os.environ, TRACKPLAYER_LANG='en'):
            self.assertEqual(i18n.configure(), 'en')
            with patch.object(sys, 'argv', ['trackplayer', '--lang', 'zh-CN']):
                parser = i18n.parser(description='cli.description')
                self.assertIn('轨迹', parser.format_help())
                self.assertIn('重试', i18n.localize('warning: location clear is pending; reconnect the iPhone and retry.'))
                self.assertEqual(i18n.tr('missing.key'), 'missing.key')

    def test_legacy_and_custom_speed_presets(self):
        for english, chinese in config.PRESET_NAMES:
            original = config.find_preset(chinese, config.DEFAULT_CONFIG)
            self.assertIsNotNone(original)
            self.assertEqual(config.find_preset(english.upper(), config.DEFAULT_CONFIG), original)
        custom = {'speed_presets': [{'label': '跑步', 'kmh': 7}, {'label': 'Run', 'kmh': 8}]}
        self.assertEqual(config.find_preset('run', custom)['kmh'], 8)
        self.assertEqual(config.find_preset('跑步', custom)['kmh'], 7)

    def test_offline_assets(self):
        folder = files('trackplayer_assets')
        for name in re.findall(r'(?:src|href)="/assets/([^"]+)"', web.INDEX_HTML):
            self.assertTrue(folder.joinpath(*name.split('/')).is_file(), name)
            if not name.startswith('leaflet/'):
                self.assertIn(name, web.STATIC_FILES)
        self.assertIn(json.dumps('ui.settings'), web.LOCALE_JS)
        self.assertIn('function switchLanguage', web.LOCALE_JS)
