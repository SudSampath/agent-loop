# Validation record — 2026-09-22

## Free skill packaging — 2026-10-15

All eight skill folders pass the skill-creator format validator. The root suite ran 38 tests successfully with one platform-specific skip. New package tests verify the real eight-skill archive, resource/license preservation, checksums, reproducibility, unchanged sources, protected output/source directories, missing references, code-example links, symlink rejection, catalog completeness, and unexpected file exclusion. These checks validate packaging and source invariants, not live behavior in every agent.

Four general workflows now use supplied project context without requiring a personal vault. Mail and knowledge-system prerequisites are explicit in the catalog. The generated distribution contains eight individual ZIPs and one combined free MIT bundle; no skill installation, marketplace submission, account connection, or live client configuration change occurs during packaging.

Validated on macOS with Python standard-library unittest, using temporary homes and stub agent/optimizer executables. Ten Given/When/Then checks cover repeated installation, preservation/backups, dry-run behavior, conflicting skills, paths containing spaces, argument and Orca environment forwarding, runtime-home instructions/skills, help without mutations, additive hooks, wrapping arguments, malformed configuration, doctor output, and hook rewrite/pass-through behavior.

These tests do not authenticate providers, spend tokens, start Headroom, install a login service, or edit the active Mac's harness. The source Mac runbook records successful live Claude/Codex proxy sessions on 2026-09-21; that is evidence for the original integration, not an end-to-end test of this new installer.

Before calling another computer ready, complete the live smoke checks in setup.md: correct account, loaded instructions and skills, intended vault, actual tool call, proxy routing if enabled, and a read check for each connected service.

## Native Windows implementation

Added a PowerShell installer and launchers, Windows file locking, UTF-8 files, native executable and PowerShell shim dispatch, and a Windows setup guide. The expanded 16-test suite includes real PowerShell execution on the development Mac for argument/exit-code forwarding, shim dispatch, and installer previews, plus a two-process lock test. The Windows-only optimizer rejection test is skipped on macOS; three POSIX optimizer tests are skipped on Windows. GitHub Actions runs the suite on windows-latest, macos-latest, and ubuntu-latest. Check the [latest CI run](https://github.com/SudSampath/agent-loop/actions/workflows/test.yml) for the tested commit and result.

Native Windows model authentication, interactive TUI behavior, and Orca desktop integration still require a real user smoke check. CI uses synthetic executable/script fixtures and no provider credentials. WSL2 is not a separate CI target. Native Windows optimizer hooks are deliberately rejected until that integration is validated.

## Orca shell routing — 2026-09-24

The 19-test suite passed locally on macOS (18 passed, one native-Windows-only check skipped). New Given/When/Then tests exercised Bash and Zsh from a real temporary Git worktree using synthetic agent/Headroom executables. They verified wrapper dispatch, literal arguments, active runtime homes, additive RTK hooks, external-shell behavior, mutation-free help, failure on missing wrappers, preview, backups, repeated installation, malformed blocks, and symlink refusal. `git diff --check` passed. This does not establish live inference routing, hook trust, token savings, or a full Orca desktop worktree-creation smoke test. See [routing investigation](orca-routing.md).

After applying the previewed shell block to the source Mac with its existing optimizer wrappers, a fresh Orca-environment Zsh login shell resolved both commands to the installed functions. Version probes returned Codex 0.156.1 and Claude Code 2.1.281 without launching a model session. The Codex probe reported a sandbox PATH-alias creation warning but exited successfully. Existing shell configuration was backed up before modification.

## Native desktop optimizer experiment — 2026-10-15

The standalone macOS integration in `integrations/desktop-agent-optimization` passed 49 Given/When/Then tests using synthetic data and temporary config/state directories. The core suite ran 29 tests successfully with one platform-specific skip. The component requires Python 3.11+ and remains separate from bootstrap installation and the portable core.

Separate manual probes established bundled-backend configuration acceptance, a guarded loopback Headroom round trip preserving synthetic auth/account headers, an unprefixed native RTK command, and a native Responses WebSocket connection through Headroom with ChatGPT sign-in retained for a synthetic tool workflow. These are version-specific observations; private machine evidence and live configuration are excluded from the repository. Headroom PERF log lines were joined to that native WebSocket connection to attribute its optimization; the joined total matched Headroom's session-end total. Claude desktop showed RTK in a local Code session's Git command; its Code sessions ignored a user-set `ANTHROPIC_BASE_URL`, so Claude desktop coverage is RTK-only. After a ChatGPT desktop update, an unattended probe confirmed that bundled Codex 0.162.0-alpha.17.2 still applied the RTK hook with its saved trust; negative runs without the hook and with stale trust failed. Boot, authentication renewal, broader UI/failure behavior, and fixture-only savings remain unverified. Automatic outage fallback is unimplemented.

## RTK 1.3.0 re-verification — 2026-12-16

Rechecked on macOS with RTK 1.3.0, Headroom 0.37.0, Codex CLI 0.175.0 and Claude Code 2.1.350, replacing the RTK 0.49.0 baseline.

- `rtk rewrite` returns exit code 3 with a rewrite for Git, `ls` and `grep` commands, including compound commands and quoted arguments. It returns exit code 1 with no output for commands it does not handle. The Codex adapter accepts 0 and 3, so the contract still holds.
- `rtk hook claude` returns `updatedInput` with the rewritten command and passes unhandled commands through. Both client configurations scope the RTK hook to the `Bash` matcher.
- The installed Codex adapter returns `allow` with the rewritten command, passes unhandled commands through, and exits silently on malformed input.
- In a live check, one non-interactive `codex exec` run in a disposable repository executed `rtk git status` when asked for `git status`, so the trusted hook was applied. Live Claude Code sessions recorded rewritten commands in `rtk gain`.
- `verification.codex_desktop status` previously missed the harness adapter, because it only matched a command starting with `rtk` or `rtk-codex-hook.py`. It now recognises `rtk_hook.py` run through an interpreter, with two new Given/When/Then tests. The integration suite passes 51 tests, and the core suite passes with 4 platform skips.

Not rechecked: Headroom routing under the new RTK version, ChatGPT and Claude desktop app sessions, and token-savings accuracy.
