import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import shutil
import socket
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == 'nt'


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='agent loop test ')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.prefix = self.base / 'install'
        self.codex = self.base / 'codex'
        self.claude = self.base / 'claude'
        self.bin = self.base / 'bin'
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'])
        for key in ('CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'OPENAI_BASE_URL', 'OPENAI_API_KEY',
                    'ANTHROPIC_BASE_URL', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDE_CODE_OAUTH_TOKEN',
                    'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_FOUNDRY', 'CLAUDE_CODE_USE_VERTEX'):
            self.env.pop(key, None)
        for name in ('codex', 'claude', 'headroom', 'rtk'):
            p = self.bin / name
            p.write_text('#!' + sys.executable + '\nimport os,sys,json\nprint(json.dumps({"args":sys.argv[1:],"codex_home":os.getenv("CODEX_HOME"),"claude_home":os.getenv("CLAUDE_CONFIG_DIR"),"orca":os.getenv("ORCA_TEST")}))\n')
            p.chmod(0o700)
            if WINDOWS:
                shim = self.bin / (name + '.ps1')
                quote = lambda value: "'" + str(value).replace("'", "''") + "'"
                shim.write_text("$PSNativeCommandArgumentPassing = 'Standard'\n& " + quote(sys.executable) + ' ' + quote(p) + ' @args\nexit $LASTEXITCODE\n', encoding='utf-8')

    def launcher(self, agent):
        p = self.prefix / 'bin' / ('agent-loop-' + agent + ('.ps1' if WINDOWS else ''))
        return [shutil.which('pwsh'), '-NoProfile', '-File', str(p)] if WINDOWS else [str(p)]

    def install(self, *extra, ok=True):
        result = subprocess.run([sys.executable, str(ROOT / 'bootstrap.py'), 'install',
            '--workspace', str(self.base), '--prefix', str(self.prefix),
            '--codex-home', str(self.codex), '--claude-home', str(self.claude), *extra],
            capture_output=True, text=True, encoding='utf-8', env=self.env)
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
        return result

    def test_repeat_install_preserves_existing_instructions(self):
        """Given existing instructions, when installed twice, then preserve them without duplicates."""
        self.codex.mkdir()
        p = self.codex / 'AGENTS.md'
        p.write_text('Existing project-independent rules\n')
        self.install()
        first = p.read_bytes()
        self.install()
        self.assertEqual(first, p.read_bytes())
        self.assertTrue(p.read_text().startswith('Existing project-independent rules'))
        self.assertEqual(len(list(self.codex.glob('AGENTS.md.agent-loop-backup-*'))), 1)

    def test_preview_and_skill_conflict_make_no_install(self):
        """Given preview or conflicting skills, when installing, then leave destinations untouched."""
        self.install('--dry-run')
        self.assertFalse(self.prefix.exists())
        p = self.codex / 'skills/draft-prd/SKILL.md'
        p.parent.mkdir(parents=True)
        p.write_text('Different local version')
        self.install(ok=False)
        self.assertFalse(self.prefix.exists())
        self.assertFalse((self.codex / 'AGENTS.md').exists())
        self.assertEqual(p.read_text(), 'Different local version')

    def test_spaces_and_injected_runtime_home(self):
        """Given Orca environment and spaced paths, when launched, then forward arguments and load runtime context."""
        self.install()
        active = self.base / 'orca runtime'
        env = dict(self.env, CODEX_HOME=str(active), ORCA_TEST='preserve')
        result = subprocess.run([*self.launcher('codex'), 'a prompt with spaces', '--search'],
                                env=env, capture_output=True, text=True, encoding='utf-8', check=True)
        out = json.loads(result.stdout)
        self.assertEqual(out['args'], ['a prompt with spaces', '--search'])
        self.assertEqual(out['orca'], 'preserve')
        self.assertEqual(out['codex_home'], str(active))
        self.assertTrue((active / 'AGENTS.md').exists())
        self.assertTrue((active / 'skills/draft-prd/SKILL.md').exists())

    def test_default_claude_home_keeps_regular_login(self):
        """Given the standard Claude home, when launched, then leave CLAUDE_CONFIG_DIR unset; pass custom or injected homes on."""
        def claude_home(**extra):
            result = subprocess.run(self.launcher('claude'), env=dict(self.env, **extra),
                                    capture_output=True, text=True, encoding='utf-8', check=True)
            return json.loads(result.stdout)['claude_home']

        user = self.base / 'home'
        user.mkdir()
        self.env.update(HOME=str(user), USERPROFILE=str(user))
        self.install()
        self.assertEqual(claude_home(), str(self.claude.resolve()))
        self.claude = user / '.claude'
        self.install()
        self.assertIsNone(claude_home())
        self.assertTrue((self.claude / 'CLAUDE.md').exists())
        active = self.base / 'orca runtime'
        self.assertEqual(claude_home(CLAUDE_CONFIG_DIR=str(active)), str(active))
        self.assertTrue((active / 'CLAUDE.md').exists())

    def test_help_does_not_mutate_runtime(self):
        """Given a fresh runtime home, when help is requested, then no configuration is created."""
        self.install()
        active = self.base / 'unused'
        subprocess.run([*self.launcher('codex'), '--help'],
                       env=dict(self.env, CODEX_HOME=str(active)), capture_output=True, check=True)
        self.assertFalse(active.exists())

    @unittest.skipIf(WINDOWS, 'Optional POSIX optimizer integration')
    def test_optional_hooks_preserve_orca_and_do_not_duplicate(self):
        """Given Orca hooks, when optimizers are installed twice, then keep them and add only one RTK hook."""
        self.codex.mkdir()
        p = self.codex / 'hooks.json'
        old = {'hooks': {'Stop': [{'hooks': [{'command': 'orca-stop'}]}],
                         'PreToolUse': [{'hooks': [{'command': 'orca-tool'}]}]}}
        p.write_text(json.dumps(old))
        self.install('--optimizers')
        self.install('--optimizers')
        data = json.loads(p.read_text())
        self.assertEqual(data['hooks']['Stop'], old['hooks']['Stop'])
        self.assertEqual(data['hooks']['PreToolUse'][0], old['hooks']['PreToolUse'][0])
        self.assertEqual(len(data['hooks']['PreToolUse']), 2)
        result = subprocess.run([*self.launcher('claude'), 'hello'], env=self.env,
                                capture_output=True, text=True, encoding='utf-8', check=True)
        self.assertEqual(json.loads(result.stdout)['args'], ['wrap', 'claude', '--port', '8787', '--code-memory', 'none', '--', 'hello'])

    def test_invalid_vault_and_malformed_block(self):
        """Given invalid input, when installing, then fail before changing other destinations."""
        self.install('--vault', str(self.base), ok=False)
        self.codex.mkdir()
        (self.codex / 'AGENTS.md').write_text('<!-- agent-loop:start -->')
        self.install(ok=False)
        self.assertFalse(self.prefix.exists())

    def test_work_folder_routes_employer_notes(self):
        """Given a vault with an employer folder, when installing with --work-folder, then both agents are told to write employer notes there and doctor checks it."""
        vault = self.base / 'my vault'
        (vault / 'acme corp').mkdir(parents=True)
        (vault / 'INDEX.md').write_text('# Index\n')
        self.install('--vault', str(vault), '--work-folder', 'acme corp')
        line = f'Current work folder: `{(vault / "acme corp").resolve()}`'
        self.assertIn(line, (self.codex / 'AGENTS.md').read_text(encoding='utf-8'))
        self.assertIn(line, (self.claude / 'CLAUDE.md').read_text(encoding='utf-8'))
        result = subprocess.run([sys.executable, str(ROOT / 'bootstrap.py'), 'doctor', '--prefix', str(self.prefix)],
                                env=self.env, capture_output=True, text=True, encoding='utf-8')
        self.assertIn('OK      work folder', result.stdout)

    def test_invalid_work_folder_changes_nothing(self):
        """Given a missing, escaping, or vault-less work folder, when installing, then fail before any write."""
        vault = self.base / 'vault'
        vault.mkdir()
        (vault / 'INDEX.md').write_text('# Index\n')
        (self.base / 'outside').mkdir()
        self.install('--work-folder', 'acme', ok=False)
        self.install('--vault', str(vault), '--work-folder', 'missing', ok=False)
        self.install('--vault', str(vault), '--work-folder', '../outside', ok=False)
        self.install('--vault', str(vault), '--work-folder', '.', ok=False)
        self.assertFalse(self.prefix.exists())

    def test_doctor_checks_installed_state(self):
        """Given a complete local fixture, when doctor runs, then report success without authentication claims."""
        self.install()
        result = self.doctor()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('require the live smoke checks', result.stdout)

    def doctor(self, *extra, env=None):
        return subprocess.run([sys.executable, str(ROOT / 'bootstrap.py'), 'doctor', '--prefix', str(self.prefix), *extra],
                              env=self.env if env is None else env, capture_output=True, text=True, encoding='utf-8', timeout=10)

    def model_proxy(self, responses):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                requests.append((self.path, {key.lower(): value for key, value in self.headers.items()}))
                status, payload = responses[self.path]
                self.send_response(status)
                if status == 302:
                    self.send_header('Location', '/unexpected-redirect')
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode())

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_port}', requests

    def test_doctor_reports_missing_and_modified_skills(self):
        """Given missing and modified skill files, when doctor runs, then report each mismatch without editing it."""
        self.install()
        missing = self.codex / 'skills/dream/SKILL.md'
        modified = self.claude / 'skills/draft-gtm/references/pattern.md'
        missing.unlink()
        modified.write_bytes(b'Local revision')
        result = self.doctor()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('MISSING codex skill dream/SKILL.md', result.stdout)
        self.assertIn('MODIFIED claude skill draft-gtm/references/pattern.md', result.stdout)
        self.assertNotIn('MISSING claude', result.stdout)
        self.assertFalse(missing.exists())
        self.assertEqual(modified.read_bytes(), b'Local revision')

    def test_doctor_checks_both_routed_catalogs_only_when_requested(self):
        """Given two loopback catalogs, when routing checks are enabled, then use the observed endpoints and credential headers."""
        self.install()
        codex_path = '/p/test-worktree/v1/models?client_version=0.172.0'
        url, requests = self.model_proxy({
            '/health': (200, {'service': 'headroom-proxy', 'status': 'healthy', 'ready': True}),
            codex_path: (200, {'models': [{'slug': 'private-codex-model'}]}),
            '/v1/models': (200, {'data': [{'id': 'private-claude-model'}]}),
        })
        active_codex = self.base / 'orca-codex-home'
        active_codex.mkdir()
        (active_codex / 'auth.json').write_text(json.dumps({
            'auth_mode': 'chatgpt', 'tokens': {'access_token': 'synthetic-codex-token', 'account_id': 'synthetic-account'},
        }), encoding='utf-8')
        (active_codex / 'models_cache.json').write_text('{"client_version":"0.172.0"}', encoding='utf-8')
        active_claude = self.base / 'orca-claude-home'
        active_claude.mkdir()
        (active_claude / 'settings.json').write_text(json.dumps({'env': {'ANTHROPIC_BASE_URL': url}}), encoding='utf-8')
        (active_claude / '.credentials.json').write_text(json.dumps({
            'claudeAiOauth': {'accessToken': 'synthetic-claude-token'},
        }), encoding='utf-8')
        env = dict(self.env, CODEX_HOME=str(active_codex), OPENAI_BASE_URL=url + '/p/test-worktree/v1',
                   CLAUDE_CONFIG_DIR=str(active_claude))
        self.assertEqual(self.doctor(env=env).returncode, 0)
        self.assertEqual(requests, [])

        result = self.doctor('--codex-routing', '--claude-routing', env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for label in ('Codex', 'Claude Code'):
            self.assertIn(f'{label} model catalog (1 entry)', result.stdout)
        self.assertIn('user settings.json', result.stdout)
        self.assertNotIn('synthetic-', result.stdout + result.stderr)
        self.assertNotIn('private-', result.stdout + result.stderr)
        self.assertEqual([path for path, _ in requests], ['/health', codex_path, '/health', '/v1/models'])
        self.assertNotIn('authorization', requests[0][1])
        self.assertEqual(requests[1][1]['authorization'], 'Bearer synthetic-codex-token')
        self.assertEqual(requests[1][1]['chatgpt-account-id'], 'synthetic-account')
        self.assertNotIn('authorization', requests[2][1])
        self.assertEqual(requests[3][1]['authorization'], 'Bearer synthetic-claude-token')
        self.assertEqual(requests[3][1]['anthropic-beta'], 'oauth-2025-04-20')
        self.assertEqual(requests[3][1]['anthropic-version'], '2023-06-01')

    def test_doctor_reads_codex_user_config_without_environment_override(self):
        """Given a user-level Codex route, when no URL is supplied, then check it or explain the Python version requirement."""
        self.install()
        url, requests = self.model_proxy({
            '/health': (200, {'service': 'headroom-proxy', 'status': 'healthy'}),
            '/v1/models': (200, {'models': [{'slug': 'available-model'}]}),
        })
        (self.codex / 'config.toml').write_text(f'openai_base_url = "{url}/v1"\n', encoding='utf-8')
        result = self.doctor('--codex-routing')
        if sys.version_info >= (3, 11):
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('user config.toml', result.stdout)
            self.assertEqual([path for path, _ in requests], ['/health', '/v1/models'])
        else:
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn('requires Python 3.11 or later', result.stdout)
            self.assertEqual(requests, [])

    def test_doctor_checks_direct_and_unverified_routes_without_requests(self):
        """Given direct or unsupported routes, when checking, then skip HTTP and report action for the unsupported URL."""
        self.install()
        result = self.doctor('--codex-routing', '--claude-routing')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('Codex route: direct', result.stdout)
        self.assertIn('Claude Code route: direct', result.stdout)
        result = self.doctor('--codex-base-url', 'https://example.invalid/v1?secret=synthetic')
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('UNVERIFIED Codex route', result.stdout)
        self.assertIn('Pass --codex-base-url', result.stdout)
        self.assertNotIn('synthetic', result.stdout + result.stderr)

    def test_doctor_reports_failed_catalogs_and_does_not_follow_redirects(self):
        """Given healthy Headroom, when catalog discovery fails, then report the reason without treating it as a proxy outage."""
        self.install()
        responses = {'/health': (200, {'service': 'headroom-proxy', 'status': 'healthy'})}
        url, requests = self.model_proxy(responses)
        for status, payload, summary in [(401, {}, 'UNVERIFIED Claude Code model catalog (HTTP 401)'),
                                         (200, {'data': []}, 'Claude Code model catalog missing, empty, or invalid (HTTP 200)'),
                                         (302, {}, 'Claude Code model catalog missing, empty, or invalid (HTTP 302)')]:
            with self.subTest(status=status):
                responses['/v1/models'] = status, payload
                requests.clear()
                result = self.doctor('--claude-base-url', url)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('Headroom proxy is ready', result.stdout)
                self.assertIn(summary, result.stdout)
                self.assertEqual([path for path, _ in requests], ['/health', '/v1/models'])

    def test_doctor_with_unreachable_or_wrong_service(self):
        """Given an unavailable or unrelated local service, when doctor checks it, then skip authenticated discovery."""
        self.install()
        with socket.socket() as bound:
            bound.bind(('127.0.0.1', 0))
            result = self.doctor('--codex-base-url', f'http://127.0.0.1:{bound.getsockname()[1]}/v1')
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('Codex Headroom proxy unreachable', result.stdout)
        url, requests = self.model_proxy({'/health': (200, {'service': 'other', 'status': 'healthy'})})
        result = self.doctor('--codex-base-url', url + '/v1')
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('did not report a ready Headroom proxy', result.stdout)
        self.assertEqual([path for path, _ in requests], ['/health'])

    def test_hook_passes_through_bad_input(self):
        """Given malformed hook input, when adapter runs, then leave normal tool execution usable."""
        result = subprocess.run([sys.executable, str(ROOT / 'runtime/rtk_hook.py')], input='not json',
                                capture_output=True, text=True, encoding='utf-8', env=self.env)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')

    @unittest.skipIf(WINDOWS, 'Optional POSIX optimizer integration')
    def test_hook_rewrite_preserves_other_tool_fields(self):
        """Given a recognized command, when RTK rewrites it, then preserve unrelated tool input."""
        (self.bin / 'rtk').write_text('#!/bin/sh\nprintf "rtk git status\\n"\nexit 3\n')
        event = {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash',
                 'tool_input': {'command': 'git status', 'timeout_ms': 1000}}
        result = subprocess.run([sys.executable, str(ROOT / 'runtime/rtk_hook.py')], input=json.dumps(event),
                                capture_output=True, text=True, encoding='utf-8', env=self.env, check=True)
        output = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(output['updatedInput'], {'command': 'rtk git status', 'timeout_ms': 1000})

    @unittest.skipIf(WINDOWS, 'Optional POSIX optimizer integration')
    def test_invalid_hook_config_stops_before_install(self):
        """Given malformed existing hook configuration, when installing, then preserve it and stop."""
        self.codex.mkdir()
        p = self.codex / 'hooks.json'
        p.write_text('{broken')
        self.install('--optimizers', ok=False)
        self.assertEqual(p.read_text(), '{broken')
        self.assertFalse(self.prefix.exists())

    def orca_shell(self, *extra, ok=True):
        result = subprocess.run([sys.executable, str(ROOT / 'bootstrap.py'), 'orca-shell',
            '--prefix', str(self.prefix), '--rc', str(self.base / 'shell rc'), *extra],
            capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
        return result

    @unittest.skipIf(WINDOWS, 'Optional Bash/Zsh integration')
    def test_orca_worktree_shell_routes_through_optimizers(self):
        """Given a new Git worktree in Orca, when bare agents start, then wrap them and retain RTK and Orca hooks."""
        self.install('--optimizers')
        self.orca_shell()
        repo, worktree = self.base / 'repo', self.base / 'new worktree'
        subprocess.run(['git', 'init', str(repo)], capture_output=True, check=True)
        subprocess.run(['git', '-C', str(repo), '-c', 'user.name=Fixture', '-c',
                        'user.email=fixture@example.invalid', 'commit', '--allow-empty', '-m', 'fixture'],
                       capture_output=True, check=True)
        subprocess.run(['git', '-C', str(repo), 'worktree', 'add', '-b', 'fixture', str(worktree)],
                       capture_output=True, check=True)
        active = self.base / 'active runtime'
        active.mkdir()
        old = {'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'command': 'orca-tool'}]}]}}
        (active / 'hooks.json').write_text(json.dumps(old))
        shells = [shutil.which(name) for name in ('bash', 'zsh') if shutil.which(name)]
        self.assertTrue(shells)
        import shlex
        rc = shlex.quote(str(self.base / 'shell rc'))
        prompt = 'spaces; $(never-execute) "quotes"'
        for shell in shells:
            for agent in ('codex', 'claude'):
                with self.subTest(shell=shell, agent=agent):
                    env = dict(self.env, ORCA_WORKTREE_ID=str(worktree), ORCA_TEST='preserve',
                               CODEX_HOME=str(active), CLAUDE_CONFIG_DIR=str(active))
                    result = subprocess.run([shell, '-c', f'. {rc}; {agent} "$1"', 'fixture', prompt],
                                            cwd=worktree, env=env, capture_output=True, text=True, check=True)
                    out = json.loads(result.stdout)
                    self.assertEqual(out['args'], ['wrap', agent, '--port', '8787', '--code-memory', 'none', '--', prompt])
                    self.assertEqual(out['orca'], 'preserve')
                    self.assertEqual(out['codex_home'], str(active))
        hooks = json.loads((active / 'hooks.json').read_text())['hooks']['PreToolUse']
        self.assertEqual(hooks[0], old['hooks']['PreToolUse'][0])
        self.assertEqual(len(hooks), 2)
        self.assertIn('rtk_hook.py', hooks[1]['hooks'][0]['command'])

    @unittest.skipIf(WINDOWS, 'Optional Bash/Zsh integration')
    def test_orca_shell_preserves_external_shell_and_help(self):
        """Given shell routing, when outside Orca or requesting help, then avoid optimizer startup and home mutations."""
        self.install('--optimizers')
        self.orca_shell()
        import shlex
        rc = shlex.quote(str(self.base / 'shell rc'))
        env = {k: v for k, v in self.env.items() if not k.startswith('ORCA_')}
        unused = self.base / 'unused runtime'
        env['CODEX_HOME'] = str(unused)
        for shell in filter(None, (shutil.which('bash'), shutil.which('zsh'))):
            for marker, arg in [({}, 'hello'), ({'ORCA_TAB_ID': 'fixture'}, '--help')]:
                result = subprocess.run([shell, '-c', f'. {rc}; codex "$1"', 'fixture', arg],
                                        env=dict(env, **marker), capture_output=True, text=True, check=True)
                self.assertEqual(json.loads(result.stdout)['args'], [arg])
                self.assertFalse(unused.exists())
            launcher = self.prefix / 'bin/agent-loop-codex'
            content = launcher.read_bytes()
            launcher.unlink()
            result = subprocess.run([shell, '-c', f'. {rc}; codex hello'],
                                    env=dict(env, ORCA_TAB_ID='fixture'), capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)  # Never silently fall back to an unwrapped launch.
            self.assertEqual(result.stdout, '')
            launcher.write_bytes(content)
            launcher.chmod(0o700)

    @unittest.skipIf(WINDOWS, 'Optional Bash/Zsh integration')
    def test_orca_shell_skip_permissions_is_opt_in_and_keeps_help_direct(self):
        """Given routing with --skip-permissions, when agents start in Orca, then bypass approvals but not for help or external shells."""
        self.install('--optimizers')
        self.orca_shell('--skip-permissions')
        import shlex
        rc = shlex.quote(str(self.base / 'shell rc'))
        env = {k: v for k, v in self.env.items() if not k.startswith('ORCA_')}
        for shell in filter(None, (shutil.which('bash'), shutil.which('zsh'))):
            for agent, flag in [('codex', '--dangerously-bypass-approvals-and-sandbox'),
                                ('claude', '--dangerously-skip-permissions')]:
                with self.subTest(shell=shell, agent=agent):
                    run = lambda marker, arg: json.loads(subprocess.run(
                        [shell, '-c', f'. {rc}; {agent} "$1"', 'fixture', arg], env=dict(env, **marker),
                        capture_output=True, text=True, check=True).stdout)['args']
                    self.assertEqual(run({'ORCA_TAB_ID': 'fixture'}, 'a b')[-3:], ['--', flag, 'a b'])
                    self.assertEqual(run({'ORCA_TAB_ID': 'fixture'}, '--version'), ['--version'])
                    self.assertEqual(run({}, 'a b'), ['a b'])
        self.orca_shell()
        self.assertNotIn('dangerously', (self.base / 'shell rc').read_text())

    @unittest.skipIf(WINDOWS, 'Optional Bash/Zsh integration')
    def test_orca_shell_preview_preservation_and_validation(self):
        """Given existing startup files, when routing is installed, then preview safely, preserve content, and validate all files first."""
        self.install('--optimizers')
        rc = self.base / 'shell rc'
        rc.write_text('# existing startup\nexport KEEP=unchanged\n')
        before = rc.read_bytes()
        self.orca_shell('--dry-run')
        self.assertEqual(rc.read_bytes(), before)
        self.orca_shell()
        first = rc.read_bytes()
        self.orca_shell()
        self.assertEqual(rc.read_bytes(), first)
        self.assertTrue(first.startswith(before))
        self.assertEqual(len(list(self.base.glob('shell rc.agent-loop-backup-*'))), 1)
        malformed = self.base / 'broken rc'
        malformed.write_text('# >>> agent-loop Orca routing >>>')
        self.orca_shell('--rc', str(malformed), ok=False)
        self.assertEqual(rc.read_bytes(), first)
        self.orca_shell('--codex-launcher', str(self.bin / 'codex'), ok=False)
        link = self.base / 'rc link'
        link.symlink_to(rc)
        self.orca_shell('--rc', str(link), ok=False)

    def test_writing_rules_reach_both_clients(self):
        """Given the shared template, when the harness is installed, then both clients load the planning and Slack rules."""
        self.install()
        for path in (self.codex / 'AGENTS.md', self.claude / 'CLAUDE.md'):
            text = path.read_text(encoding='utf-8')
            for term in ('Never use the word "gate"', '"Proof of work:"', '`me/CORE-PREFERENCES.md`',
                         '"Send" a Slack message means draft it'):
                self.assertIn(term, text)

    def dream_schedule(self, *extra, ok=True):
        result = subprocess.run([sys.executable, str(ROOT / 'bootstrap.py'), 'dream-schedule',
            '--prefix', str(self.prefix), '--no-load', *extra],
            capture_output=True, text=True, env=dict(self.env, HOME=str(self.base / 'home')))
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr)
        return result

    @unittest.skipIf(WINDOWS, 'Optional launchd/systemd integration')
    def test_dream_schedule_runs_unattended_dream_nightly(self):
        """Given an installed harness with a vault, when Dream is scheduled, then run it nightly in auto mode from the workspace through the launcher."""
        vault = self.base / 'my vault'
        vault.mkdir()
        (vault / 'INDEX.md').write_text('# Index\n')
        self.install('--vault', str(vault))
        self.dream_schedule('--dry-run', '--hour', '4', '--minute', '30')
        script = self.prefix / 'lib/agent-loop/dream-nightly.sh'
        self.assertFalse(script.exists())
        self.dream_schedule('--hour', '4', '--minute', '30')
        home = self.base / 'home'
        if sys.platform == 'darwin':
            unit = (home / 'Library/LaunchAgents/com.agent-loop.dream.plist').read_text()
            self.assertIn('<integer>4</integer>', unit)
            self.assertIn('<integer>30</integer>', unit)
        else:
            timer = (home / '.config/systemd/user/agent-loop-dream.timer').read_text()
            self.assertIn('OnCalendar=*-*-* 04:30:00', timer)
            unit = (home / '.config/systemd/user/agent-loop-dream.service').read_text()
            self.assertIn(f'ExecStart="{script}"', unit)  # Quoted: the prefix contains spaces.
        self.assertIn(str(script), unit)
        result = subprocess.run([str(script)], env=dict(self.env, CLAUDE_CONFIG_DIR=str(self.claude)),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        log = next((self.prefix / 'state/agent-loop/dream').glob('*.log')).read_text()
        out = json.loads(log.splitlines()[1])
        self.assertEqual(out['args'], ['-p', '/dream --unattended', '--permission-mode', 'auto', '--add-dir', str(vault.resolve())])
        self.assertIn('rc=0', log)
        self.dream_schedule('--propose-only')
        self.assertIn("'/dream --unattended --dry-run'", script.read_text())

    @unittest.skipIf(WINDOWS, 'Optional launchd/systemd integration')
    def test_dream_schedule_finds_claude_with_a_bare_scheduler_path(self):
        """Given a scheduler that starts with only system directories on PATH, when the nightly script runs, then it still finds claude."""
        vault = self.base / 'vault'
        vault.mkdir()
        (vault / 'INDEX.md').write_text('# Index\n')
        self.install('--vault', str(vault))
        self.dream_schedule()
        script = self.prefix / 'lib/agent-loop/dream-nightly.sh'
        bare = {'HOME': str(self.base / 'home'), 'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'CLAUDE_CONFIG_DIR': str(self.claude)}
        result = subprocess.run([str(script)], env=bare, capture_output=True, text=True)
        log = next((self.prefix / 'state/agent-loop/dream').glob('*.log')).read_text()
        self.assertEqual(result.returncode, 0, log)
        self.assertNotIn('missing from PATH', log)
        self.assertIn('/dream --unattended', log)

    @unittest.skipIf(WINDOWS, 'Optional launchd/systemd integration')
    def test_dream_schedule_requires_vault_launcher_and_valid_time(self):
        """Given missing prerequisites or a bad time, when Dream is scheduled, then refuse without writing; explicit paths work without the harness."""
        import shlex
        self.dream_schedule(ok=False)
        self.install()
        self.dream_schedule(ok=False)
        vault = self.base / 'vault'
        vault.mkdir()
        (vault / 'INDEX.md').write_text('# Index\n')
        self.install('--vault', str(vault))
        self.dream_schedule('--hour', '24', ok=False)
        self.dream_schedule('--claude-launcher', str(self.base / 'missing'), ok=False)
        self.assertFalse((self.base / 'home').exists())
        self.assertFalse((self.prefix / 'lib/agent-loop/dream-nightly.sh').exists())
        bare = self.base / 'bare prefix'
        launcher = self.base / 'existing-claude'
        launcher.write_text('#!/bin/sh\n')
        launcher.chmod(0o700)
        self.dream_schedule('--prefix', str(bare), '--claude-launcher', str(launcher),
                            '--workspace', str(self.base), '--vault', str(vault))
        self.assertIn(shlex.quote(str(launcher)), (bare / 'lib/agent-loop/dream-nightly.sh').read_text())


    def test_dream_follows_up_on_previous_recommendations_and_drafts(self):
        """Given a previous digest and pending drafts, when Dream runs, then it reports follow-up status and confirms, readies, or retires drafts."""
        skill = (ROOT / 'skills/dream/SKILL.md').read_text(encoding='utf-8')
        follow_up = skill.split('## 4. Follow-up')[1].split('## 5. Digest')[0]
        for term in ('`done`', '`open`', '`dropped`', 'First dream: nothing to follow up',
                     '`confirmations >= 2`', '`status: ready`', '14 days', 'drafts/archive/', '--dry-run'):
            self.assertIn(term, follow_up)
        self.assertLess(skill.index('## Follow-up'), skill.index('## Activity summary'))
        self.assertIn('`addresses`', skill)

    def test_dream_review_installs_for_both_clients_with_scoped_targets(self):
        """Given ready drafts, when dream-review is installed and read, then both clients get it and it defines scoped, approved promotion."""
        self.install()
        for home in (self.codex, self.claude):
            self.assertTrue((home / 'skills/dream-review/SKILL.md').is_file())
        skill = (ROOT / 'skills/dream-review/SKILL.md').read_text(encoding='utf-8')
        for term in ('`status: ready`', 'memory root', '`me/`', 'templates/core.md', 'explicit approval',
                     'promoted_from', 'drafts/archive/', 'Defer', 'none'):
            self.assertIn(term, skill)

    def test_dream_reports_whether_promoted_lessons_hold(self):
        """Given promoted lessons, when Dream runs, then it reports each as recurring, holding, or untested without editing it."""
        skill = (ROOT / 'skills/dream/SKILL.md').read_text(encoding='utf-8')
        follow_up = skill.split('## 4. Follow-up')[1].split('## 5. Digest')[0]
        for term in ('promoted_from', '`addresses`', '`recurring`', '`holding`', '`untested`', '30 days',
                     'never edit a promoted lesson'):
            self.assertIn(term, follow_up)
        self.assertIn('No promoted lessons yet', skill)
        self.assertLess(skill.index('## Lesson effectiveness'), skill.index('## Activity summary'))

    def test_vault_profile_files_are_referenced_not_copied(self):
        """Given a vault with some profile files, when installed, then instructions point to the existing ones without copying their content."""
        vault = self.base / 'vault'
        (vault / 'me').mkdir(parents=True)
        (vault / 'INDEX.md').write_text('# Index\n')
        (vault / 'me/voice.md').write_text('PRIVATE VOICE DETAIL\n')
        (vault / 'me/profile.md').write_text('PRIVATE PROFILE DETAIL\n')
        self.install('--vault', str(vault))
        for home, name in ((self.codex, 'AGENTS.md'), (self.claude, 'CLAUDE.md')):
            text = (home / name).read_text()
            self.assertIn('## The user', text)
            self.assertIn(str((vault / 'me/voice.md').resolve()), text)
            self.assertIn(str((vault / 'me/profile.md').resolve()), text)
            self.assertNotIn('audiences.md', text)
            self.assertNotIn('PRIVATE', text)
        self.install()
        self.assertNotIn('## The user', (self.codex / 'AGENTS.md').read_text())

    def test_pre_rename_instructions_are_migrated_not_duplicated(self):
        """Given an instruction block from before the rename, when reinstalled, then it is replaced in place exactly once."""
        self.codex.mkdir()
        (self.codex / 'AGENTS.md').write_text('Keep me\n<!-- sudarshan-agent-loop:start -->\nold\n<!-- sudarshan-agent-loop:end -->\nAfter\n')
        self.install()
        text = (self.codex / 'AGENTS.md').read_text()
        self.assertNotIn('sudarshan', text)
        self.assertEqual(text.count('<!-- agent-loop:start -->'), 1)
        self.assertTrue(text.startswith('Keep me\n') and text.endswith('After\n'))
        self.assertNotIn('\nold\n', text)

    @unittest.skipIf(WINDOWS, 'Optional Bash/Zsh integration')
    def test_pre_rename_shell_block_is_migrated_not_duplicated(self):
        """Given an Orca shell block from before the rename, when routing is reinstalled, then it is replaced in place exactly once."""
        self.install('--optimizers')
        rc = self.base / 'shell rc'
        rc.write_text('# mine\n# >>> sudarshan-agent-loop Orca routing >>>\nold\n# <<< sudarshan-agent-loop Orca routing <<<\n')
        self.orca_shell()
        text = rc.read_text()
        self.assertNotIn('sudarshan', text)
        self.assertEqual(text.count('# >>> agent-loop Orca routing >>>'), 1)
        self.assertTrue(text.startswith('# mine\n'))

    @unittest.skipIf(WINDOWS, 'Optional launchd/systemd integration')
    def test_dream_schedule_retires_pre_rename_job(self):
        """Given a nightly Dream job from before the rename, when Dream is scheduled, then the old job is removed so Dream runs once."""
        vault = self.base / 'vault'
        vault.mkdir()
        (vault / 'INDEX.md').write_text('# Index\n')
        self.install('--vault', str(vault))
        home = self.base / 'home'
        if sys.platform == 'darwin':
            old = [home / 'Library/LaunchAgents/com.sudarshan-agent-loop.dream.plist']
        else:
            old = [home / '.config/systemd/user' / ('sudarshan-agent-loop-dream' + ext) for ext in ('.timer', '.service')]
        for path in old:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('old job')
        self.dream_schedule('--dry-run')
        self.assertTrue(all(path.exists() for path in old))
        self.dream_schedule()
        self.assertFalse(any(path.exists() for path in old))

if __name__ == '__main__':
    unittest.main()
