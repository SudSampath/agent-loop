"""Read-only model discovery checks for local Headroom routes."""
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import json
import os
import re
from urllib.parse import urlsplit

try:
    import tomllib
except ImportError:  # The portable harness also runs on Python 3.10.
    tomllib = None

LABELS = {'codex': 'Codex', 'claude': 'Claude Code'}
BASE_URL_ENV = {'codex': 'OPENAI_BASE_URL', 'claude': 'ANTHROPIC_BASE_URL'}
DEFAULT_URLS = {'codex': 'https://api.openai.com/v1', 'claude': 'https://api.anthropic.com'}
PROJECT_PREFIX = r'(?:/p/(?:[A-Za-z0-9_.~-]|%[0-9A-Fa-f]{2})+)?'
MAX_BODY = 8 * 1024 * 1024


def observed_route(agent, home, explicit_url):
    if explicit_url is not None:
        return explicit_url, 'explicit URL'
    variable = BASE_URL_ENV[agent]
    if os.environ.get(variable):
        return os.environ[variable], variable

    if agent == 'codex':
        config = home / 'config.toml'
        if config.exists():
            if tomllib is None:
                return None, 'reading Codex config.toml requires Python 3.11 or later'
            data = tomllib.loads(config.read_text(encoding='utf-8'))
            if data.get('model_provider', 'openai') != 'openai':
                return None, 'a custom Codex provider is configured'
            if data.get('openai_base_url'):
                return data['openai_base_url'], 'user config.toml'
    else:
        config = home / 'settings.json'
        settings_env = json.loads(config.read_text(encoding='utf-8')).get('env', {}) if config.exists() else {}
        if settings_env.get(variable):
            return settings_env[variable], 'user settings.json'
        alternate = ('CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_FOUNDRY', 'CLAUDE_CODE_USE_VERTEX')
        if any((os.environ.get(key) or settings_env.get(key)) == '1' for key in alternate):
            return None, 'an alternate Claude Code provider is configured'
    return DEFAULT_URLS[agent], 'terminal and user config'


def get_json(host, port, endpoint, headers=None):
    # A direct loopback socket avoids environment proxies and redirect handling.
    with closing(HTTPConnection(host, port, timeout=3)) as connection:
        connection.request('GET', endpoint, headers=headers or {})
        with connection.getresponse() as response:
            if response.status != 200:
                return response.status, None
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                return 200, None
            try:
                data = json.loads(body)
            except ValueError:
                data = None
            return 200, data if isinstance(data, dict) else None


def read_optional_json(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def catalog_headers(agent, home):
    if agent == 'codex':
        headers = {'originator': 'codex_cli_rs'}
        auth = read_optional_json(home / 'auth.json')
        tokens = auth.get('tokens', {})
        token = tokens.get('access_token') if isinstance(tokens, dict) else None
        if auth.get('auth_mode') in (None, 'chatgpt') and isinstance(token, str) and token:
            headers['Authorization'] = f'Bearer {token}'
            if isinstance(account := tokens.get('account_id'), str) and account:
                headers['ChatGPT-Account-Id'] = account
        else:
            key = os.environ.get('OPENAI_API_KEY') or auth.get('OPENAI_API_KEY')
            if isinstance(key, str) and key:
                headers['Authorization'] = f'Bearer {key}'
        return headers

    headers = {'anthropic-version': '2023-06-01'}
    if token := os.environ.get('ANTHROPIC_AUTH_TOKEN'):
        headers['Authorization'] = f'Bearer {token}'
    elif key := os.environ.get('ANTHROPIC_API_KEY'):
        headers['x-api-key'] = key
    else:
        auth = read_optional_json(home / '.credentials.json').get('claudeAiOauth')
        saved_token = auth.get('accessToken') if isinstance(auth, dict) else None
        token = os.environ.get('CLAUDE_CODE_OAUTH_TOKEN') or saved_token
        if isinstance(token, str) and token:
            headers['Authorization'] = f'Bearer {token}'
            headers['anthropic-beta'] = 'oauth-2025-04-20'
    return headers


def check_routing(agent, home, explicit_url):
    label = LABELS[agent]
    retry_hint = f'Pass --{agent}-base-url with the base URL shown by the launcher.'
    try:
        base_url, source = observed_route(agent, home, explicit_url)
        if base_url is None:
            print(f'UNVERIFIED {label} route ({source}). {retry_hint}')
            return False
        url = urlsplit(base_url.strip().rstrip('/'))
        port = url.port if url.port is not None else 80
    except (OSError, ValueError, AttributeError):
        print(f'UNVERIFIED {label} route. {retry_hint}')
        return False
    if url.geturl() == DEFAULT_URLS[agent]:
        print(f'OK      {label} route: direct ({source}). Local model catalog check skipped.')
        return True

    suffix = '/v1' if agent == 'codex' else ''
    if (url.scheme != 'http' or url.hostname not in ('127.0.0.1', '::1', 'localhost') or port == 0
            or url.username is not None or url.query or url.fragment
            or not re.fullmatch(PROJECT_PREFIX + suffix, url.path)):
        print(f'UNVERIFIED {label} route ({source}). Expected a local HTTP Headroom URL. {retry_hint}')
        return False

    host = '127.0.0.1' if url.hostname == 'localhost' else url.hostname
    print(f'        {label} route: loopback port {port} ({source}).')
    try:
        status, health = get_json(host, port, '/health')
    except (HTTPException, OSError, ValueError):
        print(f'FAIL    {label} Headroom proxy unreachable.')
        return False
    if (status != 200 or not health or health.get('service') != 'headroom-proxy'
            or health.get('status') != 'healthy' or health.get('ready') is False):
        print(f'FAIL    {label} endpoint did not report a ready Headroom proxy (HTTP {status}).')
        return False
    print(f'OK      {label} Headroom proxy is ready.')

    catalog_path = url.path + ('/models' if agent == 'codex' else '/v1/models')
    if agent == 'codex':
        version = read_optional_json(home / 'models_cache.json').get('client_version')
        if isinstance(version, str) and re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9.-]*', version):
            catalog_path += f'?client_version={version}'
        else:
            print('        Codex client version cache unavailable. Checking the proxy default catalog.')
    try:
        status, catalog = get_json(host, port, catalog_path, catalog_headers(agent, home))
    except (HTTPException, OSError, ValueError):
        print(f'FAIL    {label} model catalog request could not complete.')
        return False
    if status in (401, 403):
        print(f'UNVERIFIED {label} model catalog (HTTP {status}). Check sign-in or credentials available to doctor.')
        return False
    key, id_key = ('models', 'slug') if agent == 'codex' else ('data', 'id')
    models = catalog.get(key) if catalog else None
    if (not isinstance(models, list) or not models
            or any(not isinstance(item, dict) or not isinstance(item.get(id_key), str)
                   or not item[id_key].strip() for item in models)):
        print(f'FAIL    {label} model catalog missing, empty, or invalid (HTTP {status}).')
        return False
    count = f'{len(models)} entries' if len(models) != 1 else '1 entry'
    print(f'OK      {label} model catalog ({count}).')
    return True
