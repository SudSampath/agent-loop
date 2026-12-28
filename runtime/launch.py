import json
import os
from pathlib import Path
import shutil
import sys

from common import instructions, write
from platform_support import WINDOWS, find_agent, run_agent


def main():
    cfg = json.loads((Path(__file__).parent / 'machine.json').read_text(encoding='utf-8'))
    agent, *args = sys.argv[1:]
    binary = find_agent(agent)
    if not binary:
        raise SystemExit(f'{agent} is missing from PATH; see the setup guide')
    if args and args[0] in ('--version', '-V', '--help', '-h'):
        run_agent(binary, args)
    env_key, filename = ('CODEX_HOME', 'AGENTS.md') if agent == 'codex' else ('CLAUDE_CONFIG_DIR', 'CLAUDE.md')
    home = os.environ.get(env_key, cfg[agent + '_home'])
    # Claude ties its login and settings file to an explicit CLAUDE_CONFIG_DIR, even the default
    # path, so leave it unset there to share them with bare `claude`.
    if agent != 'claude' or Path(home) != (Path.home() / '.claude').resolve():
        os.environ.setdefault(env_key, home)
    for source in (Path(__file__).parent / 'skills').rglob('*.md'):
        target = Path(home) / 'skills' / source.relative_to(Path(__file__).parent / 'skills')
        if target.exists() and target.read_bytes() != source.read_bytes():
            raise SystemExit(f'Conflicting skill in active runtime home: {target}')
        write(target, source.read_text(encoding='utf-8'))
    instructions(home, filename, cfg['instructions'])
    if cfg['optimizers']:
        if WINDOWS:
            raise SystemExit('Optimizer hooks are not supported on native Windows; reinstall without --optimizers.')
        from optimizers import configure
        configure(Path(home), agent)
        headroom = shutil.which('headroom')
        if not headroom:
            raise SystemExit('headroom missing; install dependencies or reinstall without --optimizers')
        os.execv(headroom, [headroom, 'wrap', agent, '--port', str(cfg['port']), '--code-memory', 'none', '--', *args])
    run_agent(binary, args)


if __name__ == '__main__':
    main()
