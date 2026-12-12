"""Offline messages for the Windows entry points and the local server."""
import argparse
import json
import locale
import os
import re
import sys
from functools import lru_cache
from importlib.resources import files

import trackplayer_config as config

language = 'en'  # Library callers and machine-readable errors stay stable.


def resolve(preference=None, system=None):
    if preference in ('en', 'zh-CN'):
        return preference
    if system is None:
        system = locale.getlocale()[0] or ''
        if os.name == 'nt':
            import ctypes
            system = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), system)
    return 'zh-CN' if system.lower().startswith(('zh', 'chinese')) else 'en'


def configure():
    global language
    language = resolve(os.getenv('TRACKPLAYER_LANG') or config.load_config().get('language'))
    return language


@lru_cache(maxsize=2)
def catalog(name='python.json'):
    return json.loads(files('trackplayer_assets').joinpath(name).read_text(encoding='utf8'))


def tr(key, **params):
    pair = catalog().get(key, {})
    return (pair.get(language) or pair.get('en') or key).format(**params)


def preset(label):
    pair = config.preset_alias(label)
    return pair[0 if language == 'en' else 1] if pair else label


def error_code(message):
    return next((key for key, value in catalog().items()
                 if key.startswith('error.') and message == value['en']), None)


def localize(message):
    text = str(message)
    if language == 'en':
        return text
    code = error_code(text if not text.startswith('--') else 'error: ' + text)
    if code:
        return tr(code)
    session = re.fullmatch(r'device (.+) \| (\d+) points \| (.+) km \| (.+) s track', text)
    if session:
        return tr('cli.summary', device=session[1], n=session[2], km=session[3], seconds=session[4])
    for key, item in catalog().items():
        if key.startswith('log.') and text.startswith(item['en']):
            return item[language] + text[len(item['en']):]
    match = re.match(r'error: leg (\d+) ', text)
    if match:
        return tr('segment.error', number=match[1]) + ' ' + text
    if text.startswith('error:'):
        return '错误：' + text[6:].strip()
    return text


class Parser(argparse.ArgumentParser):
    """Translate argparse's headings without modifying global gettext state."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if language == 'zh-CN':
            self._positionals.title = '位置参数'
            self._optionals.title = '选项'
            for action in self._actions:
                if action.dest == 'help':
                    action.help = '查看帮助并退出'

    def format_usage(self):
        return super().format_usage().replace('usage: ', tr('cli.usage'), 1)

    def format_help(self):
        return super().format_help().replace('usage: ', tr('cli.usage'), 1)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, self.prog + ': ' + tr('cli.invalid') + localize(message) + '\n')


def parser(**kwargs):
    # Resolve before argparse prints --help. Keep all existing command names intact.
    global language
    configure()
    flags = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    flags.add_argument('--lang', choices=('en', 'zh-CN'))
    selected, _ = flags.parse_known_args()
    if selected.lang:
        language = selected.lang
    result = Parser(**{key: tr(value) if key in ('description', 'epilog') else value
                       for key, value in kwargs.items()})
    result.add_argument('--lang', choices=('en', 'zh-CN'), help=tr('cli.language'))
    return result
