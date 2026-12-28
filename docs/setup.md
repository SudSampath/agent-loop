# Machine setup

## 1. Install prerequisites

On macOS with Homebrew already installed:

```sh
brew install git gh python node
npm install -g @openai/codex
brew install --cask claude-code
```

On Linux or WSL2, install Git, GitHub CLI, Python 3.10+, and a supported Node LTS using your distribution/organization's package management. Install Codex using `npm install -g @openai/codex`. Use the native Linux installer from the official Claude setup page. Native Windows users can instead follow [the PowerShell setup](windows.md), with no WSL requirement.

Check `python3 --version`, `git --version`, `gh --version`, `codex --version`, and `claude --version`. Open `codex` and `claude` directly and complete their login flows with the intended account. On a managed work machine, use the organization's approved provider and installation method.

Installation references: [Codex CLI](https://learn.chatgpt.com/docs/codex/cli), [Claude Code setup](https://code.claude.com/docs/en/setup), [GitHub CLI](https://cli.github.com/). Agent startup instructions: [Codex AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md), [Claude memory](https://code.claude.com/docs/en/memory). Check these when versions change.

## 2. Clone and install

Follow the README quickstart. Add the printed launcher directory to your shell's PATH persistently, e.g. `export PATH="$HOME/.local/bin:$PATH"` in your shell startup file. Do not replace existing startup content. Run from a normal terminal so an existing Orca session's CODEX_HOME does not accidentally select its managed home; alternatively pass explicit `--codex-home` and `--claude-home` values.

The installer prints every destination, appends a managed instruction block, and backs up changed existing files as `*.agent-loop-backup-TIMESTAMP`. It never replaces existing authentication/configuration files. Differing skill files stop installation before writes; merge the intended version manually and retry. Do not run concurrent installers against the same homes. Close agents while changing their configuration.

For a vault: install Obsidian, connect your chosen Sync vault, wait for Fully Synced, and confirm INDEX.md exists. Then:

```sh
python3 bootstrap.py install --workspace "$HOME/Projects" --vault "$HOME/Documents/My Knowledge"
```

To keep the current employer's notes in their own vault folder, create it, then add `--work-folder "Employer Name"` (relative to the vault). Both agents are told to write that employer's notes there, and `doctor` checks the folder exists.

The repository's reviewed skills remain its portable snapshot. Changes to vault skill definitions are not automatically imported. Review and synchronize intentional updates into this repository, then reinstall. Context such as profile and voice remains in the selected vault.

## 3. Optional optimizers (macOS/Linux/WSL2)

The reference Mac used Headroom 0.37.0 and RTK 0.49.0; RTK 1.3.0 was re-verified on 2026-12-16 (see validation.md). To reproduce that Headroom baseline:

```sh
brew install uv rtk
uv tool install --python 3.12 'headroom-ai[proxy]==0.37.0'
```

On Linux/WSL2 install uv and RTK from their upstream instructions, then use the same uv command. Homebrew installs the available RTK version; confirm its `rewrite` and `hook claude` commands remain compatible before enabling. Upstream: [Headroom](https://github.com/headroomlabs-ai/headroom), [RTK](https://github.com/rtk-ai/rtk).

Rerun installation with `--optimizers` (and your vault/path options). The launchers use `headroom wrap` on demand; no separate service is required for this mode. They add RTK hooks alongside existing hooks, or retain an existing RTK integration. Codex may ask to trust the new hook; review it interactively. The installer never adds permission-bypass flags or hook-trust hashes; only the opt-in `orca-shell --skip-permissions` below adds bypass flags. The Codex adapter's `allow` response is required by the locally tested rewrite contract; native approval and sandbox checks still apply to the rewritten command. Rewriting can affect command classification, so inspect approval prompts normally.

For an optional persistent macOS proxy, explicitly run:

```sh
headroom install apply --preset persistent-service --profile agent-loop --scope provider --providers manual --port 8787 --mode cache --no-telemetry
```

This is a separate operator step that creates a login service. Do not run it if a working proxy already owns that port. Use the same `--port` in bootstrap if choosing a different port. Linux/WSL2 users can keep on-demand wrapping; this repo does not install systemd services.

## 4. Orca

Install Orca separately. In Settings → Agents → Command overrides, select the full printed paths to `agent-loop-codex` and `agent-loop-claude`. Make sure the Orca process PATH includes the real agent binaries plus Headroom/RTK if enabled; restart the app after changing PATH. Do not edit Orca's live state JSON. Keep its existing managed environment and hooks. Review Default args separately; Command overrides launched by Orca itself never receive bypass flags from this harness.

Orca may supply a separate CODEX_HOME. The launcher adds its managed instructions and reviewed skills there at launch. Authentication and other Orca-managed configuration remain Orca's responsibility. Different jobs should use different Orca profiles or OS accounts; do not route a personal-vault launcher into a work profile.

### Cover plain terminals in new worktrees

Command overrides cover Orca's agent launch actions. An ordinary terminal can still start bare `codex` or `claude`, including in a newly created worktree or a restored shell. Worktree creation alone does not activate Headroom.

After installing with `--optimizers`, add the opt-in Bash/Zsh safeguard:

```sh
python3 bootstrap.py orca-shell --rc "$HOME/.zshrc" --dry-run
python3 bootstrap.py orca-shell --rc "$HOME/.zshrc"
```

For Bash, choose the startup file your Orca shells actually read (`~/.bashrc`, and `~/.bash_profile` for login shells if it does not source `.bashrc`). Repeat `--rc` for multiple files. The command previews or backs up and appends a managed block, preserves existing content, and refuses symlinks. It does not edit Orca's live settings or replace CLI binaries. Keep the Command overrides above as well.

The block defines `codex` and `claude` functions only in shells carrying Orca's workspace/worktree/tab environment. They forward literal arguments to the named wrappers, preserving active agent homes and Orca hooks. External shells keep their original commands. Headroom invokes external binaries through PATH, avoiding function recursion. Missing wrappers fail visibly. Aliases, `command codex`, absolute binary paths, and noninteractive commands that do not read the startup files can bypass this safeguard.

Add `--skip-permissions` to start routed agents without approval prompts: Codex receives `--dangerously-bypass-approvals-and-sandbox` (which also disables its sandbox) and Claude receives `--dangerously-skip-permissions`. Version/help requests and shells outside Orca stay unchanged. Use it only in worktrees you are prepared to let agents modify freely. Rerunning `orca-shell` without the flag removes it.

An existing optimizer setup can use its own wrappers without reinstalling the full harness:

```sh
python3 bootstrap.py orca-shell --rc "$HOME/.zshrc" \
  --codex-launcher "$HOME/.local/bin/orca-codex" \
  --claude-launcher "$HOME/.local/bin/orca-claude" --dry-run
# Inspect the preview, then repeat without --dry-run.
```

Explicit wrappers must already configure Headroom and RTK; executable presence alone cannot prove that. Default harness wrappers require optimizers enabled. Open a new terminal after installing: existing shells and running agents do not acquire routing automatically. To roll back, remove only the `agent-loop Orca routing` block and open another terminal.

Verify in a fresh disposable worktree: `type codex` and `type claude` should report functions; `codex --version` should return directly without starting optimizers. On the next normal agent launch, verify its Headroom parent/routing arguments, RTK configuration in the active home, and a rewritten tool call. Proxy health and model-list requests alone do not prove inference routing. See [the investigation](orca-routing.md).

## 5. Verify in a real session

```sh
python3 bootstrap.py doctor
agent-loop-codex --version
agent-loop-claude --version
```

The default `doctor` runs offline. It lists missing and modified reviewed skills by agent and relative path. Review local edits before reinstalling.

From the terminal you want to diagnose, run the checkout's `bootstrap.py` with either or both routing checks:

```sh
python3 /path/to/agent-loop/bootstrap.py doctor --codex-routing --claude-routing
```

Doctor checks the base URL from the current environment or the active agent home's user settings. Reading Codex `config.toml` requires Python 3.11 or later. If a launcher, profile, or worktree supplies a different URL, pass `--codex-base-url URL` or `--claude-base-url URL` using the value shown by the launcher or Codex's `/model` warning. Either URL option enables its corresponding check.

For local Headroom, doctor checks `/health` and reads the model catalog with credentials available in the environment or the agent's local credential file. It uses the cached Codex client version when available. If Claude Code stores its login in the OS keychain, doctor may report a ready proxy and an unverified catalog. A failed or unverified requested check returns exit status 1. The check sends no inference requests and prints only the route source, proxy status, and catalog count.

Then open each agent in a disposable repository and ask: “List the instruction sources you loaded, the selected knowledge location, and the available skills. Read git status, make no changes, and report the result.” Verify both report the right paths and account context. Try a synthetic PRD outline to verify skill references. These live calls consume your normal agent usage.

If optimizers are enabled, check the proxy health at `http://127.0.0.1:8787/health` after a wrapped session starts. Check Headroom's logs/status and an actual tool invocation, not just binary presence. Bare CLI launches bypass Headroom. The original Mac runbook observed wrapped Claude Remote Control limitations and other custom-endpoint feature differences; use the bare CLI for features that require the normal endpoint.

Connect MCP/plugins afresh using the correct account. Run a harmless read in each service and confirm the organization before marking it ready. Do not copy cookies, token files, auth databases, or an old employer's MCP configuration.

## Nightly Dream (optional, macOS/Linux/WSL2)

Dream reviews the vault, Claude memory, Claude and Codex transcripts, and git history across every repository and worktree under the project root. One Claude run covers both clients, so there is no separate Codex job. To run it unattended every night at 03:00 local time:

```sh
python3 bootstrap.py dream-schedule --dry-run
python3 bootstrap.py dream-schedule
```

It reads the project root and vault from the installed harness and runs through `agent-loop-claude`, so Headroom and RTK apply when optimizers are enabled. An existing launcher setup can pass `--claude-launcher`, `--workspace`, and `--vault` instead. Change the time with `--hour`/`--minute`. macOS uses a launchd LaunchAgent (a missed run starts at next wake); Linux/WSL2 uses a systemd user timer with `Persistent=true` (WSL2 needs systemd enabled). Schedulers don't read your shell profile, so the script records where `claude`, `headroom` and `rtk` were found at install time; rerun `dream-schedule` if you move them. Use `--no-load` to write files without activating them.

The run passes `--permission-mode auto` so `/dream --unattended` can archive stale memories, write draft memories, and compress old session notes without prompts, while a [classifier reviews its actions](https://code.claude.com/docs/en/permission-modes). Blocked actions are denied, not prompted, so check the log if a step was skipped. Auto mode must be available to your account; an administrator can disable it. Rerun `dream-schedule` to update a job installed with the older bypass flag. Those moves are reversible and the skill never commits, pushes, or sends anything. Add `--propose-only` to run Dream with `--dry-run` instead: a digest only, no file moves. Logs go to `PREFIX/state/agent-loop/dream/`. To remove it: `launchctl bootout gui/$(id -u)/com.agent-loop.dream` and delete `~/Library/LaunchAgents/com.agent-loop.dream.plist`, or `systemctl --user disable --now agent-loop-dream.timer` and delete both units in `~/.config/systemd/user/`.

## Another job

Create a separate OS account when work policy requires isolation. For convenience separation in one account, use separate homes and install prefix:

```sh
mkdir -p "$HOME/Work/Projects"
python3 bootstrap.py install --workspace "$HOME/Work/Projects" --prefix "$HOME/.local/agent-loop-work" --codex-home "$HOME/.codex-work" --claude-home "$HOME/.claude-work"
CODEX_HOME="$HOME/.codex-work" CLAUDE_CONFIG_DIR="$HOME/.claude-work" "$HOME/.local/agent-loop-work/bin/agent-loop-codex"
CODEX_HOME="$HOME/.codex-work" CLAUDE_CONFIG_DIR="$HOME/.claude-work" "$HOME/.local/agent-loop-work/bin/agent-loop-claude"
```

Authenticate those homes afresh. Add only an approved work vault using `--vault`; omit it to start from repository context. Separate homes are not a security sandbox: both processes still have your OS account's file access, and provider credentials may use OS-level stores. Never move employer data between jobs. Reuse generic methods and templates only.

### Employer-managed machine, one set of homes

On a laptop issued by an employer, you can keep the existing homes and sign each client into the organization:

1. Sign Claude Code in through the organization's identity provider with `claude auth login --sso`. Confirm the organization and plan with `claude auth status`. Connectors tied to a personal claude.ai account do not carry over; reconnect only the ones the organization approves.
2. Keep a client on its existing account until the organization provides one. Record that choice in a local note.
3. Create a folder for that employer inside the vault and reinstall with `--work-folder "<folder>"`, so new work notes land there.
4. Add the employer's GitHub account next to any existing one with `gh auth login --web`, then run `gh auth setup-git`. Git uses whichever account `gh auth switch` made active. Give the employer's clones their own commit identity with a conditional include, for example `git config --global includeIf."gitdir:~/Projects/<employer>/".path ~/.gitconfig-<employer>`.
5. Clone the employer's repositories under that folder. Add the folder to Orca with `orca repo add --path <folder> --kind folder` for questions that span repositories. Add an individual repository as a Git project when you need worktrees for it. A local `AGENTS.md` and a `CLAUDE.md` containing `@AGENTS.md` at the folder root can record which account, cloud profile and work folder apply. Keep that file local; it does not belong in this repository.

## Updates and rollback

**Upgrading from the pre-rename `sudarshans-agent-loop`:** rerun `install` (and `orca-shell` / `dream-schedule` if you used them) with the same options. Managed blocks in AGENTS.md, CLAUDE.md, and shell startup files are migrated to the new markers in place; the old nightly Dream job is retired. Old `sudarshan-codex`/`sudarshan-claude` launchers and `lib/sudarshan-agent-loop` are left so existing Orca overrides keep working: repoint Orca to `agent-loop-codex`/`agent-loop-claude`, then delete them. Update your clone's remote with `git remote set-url origin https://github.com/SudSampath/agent-loop.git` (GitHub also redirects the old URL).

Pull intentional repository updates, rerun tests, preview installation with the same options, then install. Launchers run installed copies, so pulling alone does not update them. Keep your install command in a local machine note outside Git. Reinstall after moving/removing the Python interpreter used at install time.

To stop using the harness, point Orca back to the original binaries and use bare `codex`/`claude`. Remove only the delimited agent-loop blocks from AGENTS.md/CLAUDE.md. Remove only hook entries pointing to this installation's `rtk_hook.py`; a pre-existing RTK hook should remain. The Claude hook is shared by name (`rtk hook claude`); compare the preinstall backup to establish whether this install added it. Remove only unchanged harness skill copies. Finally remove the two launcher files and the `lib/agent-loop` directory under the selected prefix. Backups can restore exact earlier files, but merge instead if newer edits exist. If you explicitly installed the service, `headroom install remove --profile agent-loop` removes it. Reinstalling without `--optimizers` stops proxy wrapping but does not remove RTK hooks; use this rollback procedure to remove them.
