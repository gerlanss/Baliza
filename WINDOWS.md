# Installing Baliza on Windows

<a id="disponibilizar-o-comando-baliza-no-path"></a>
## Add `baliza` to PATH

Open PowerShell in the complete distribution folder with Python 3.11 or later and Git available.

```powershell
python -B -m baliza install --user --dry-run
python -B -m baliza install --user --apply
```

The installer copies the CLI to `%LOCALAPPDATA%\Programs\Baliza` and automatically adds its `bin` subdirectory to the user's PATH. Other entries remain intact and administrator privileges are not required. The copy includes adapter resources and the example project. Moving the source folder does not affect the installation.

Open a new terminal to check. If the terminal is integrated into Codex or an IDE that was already open, you may need to restart the application that launched it.

```powershell
baliza --version
baliza doctor --user
```

The `in_user_path` field shows whether the directory is in the saved PATH. `available_in_session` shows whether the command in this session points to the installed copy. To use it immediately in the current window, invoke its full path with `& "$env:LOCALAPPDATA\Programs\Baliza\bin\baliza.cmd" --version`.

To update, repeat the install command with the new distribution. To remove it, inspect `baliza uninstall --user --dry-run` and apply with `baliza uninstall --user --apply`. The installer preserves pre-existing PATH entries and refuses to overwrite modified managed files.

<a id="ativação-global"></a>
## Global activation

`install --user --apply` registers Baliza in standard profiles detected through their configuration directory or available executable. Open a new conversation in the folder you want to use. A client that was already open may need restarting. Global registration requires no shortcuts and does not integrate projects without an affirmative answer.

Clients belonging to the same user share the decision for each folder. “No” and “Later” are stored in `%LOCALAPPDATA%\Baliza\preferences\<hash>.txt`, with a different identifier for each path. A refusal does not create the `.baliza` folder in the project. Acceptance remains in `.baliza/preferences/integracao.txt`. A profile refusal takes precedence until the choice is changed or `baliza preference --reset` is used in the corresponding folder.

| Client | User profile registration | Notes |
| --- | --- | --- |
| Codex | `.codex/hooks.json` | Review Baliza's `SessionStart` and `Stop` registrations in [`/hooks`](https://learn.chatgpt.com/docs/hooks). A matching local hook takes precedence. |
| Claude Code | `.claude/settings.json` | The [startup and completion hooks](https://code.claude.com/docs/en/hooks) depend on trust in the folder. |
| DeepSeek Harness | `.dsh/profiles/<profile>/cordis.patch.yml` | Desktop, web, headless and recognized additional profiles. A completed main turn with possible edits triggers map maintenance. |
| OpenCode 1 | `.config/opencode/plugins/baliza.js` | An idle event after possible edits triggers map maintenance. The initial adapter was validated on version 1.14.30. |
| Cursor | `.cursor/hooks.json` | The [hook](https://cursor.com/docs/hooks) needs one workspace root and a completed `stop` event for refresh. |
| VS Code with Copilot | `.copilot/hooks/baliza.json` | The agent must support [personal hooks](https://code.visualstudio.com/docs/agent-customization/hooks), including `agentStop` for map refresh. |

The `plugins` field from `baliza doctor --user` shows the registrations found. `registered` confirms the configuration on disk. Trust, compatible versions and hook execution are controlled by the client. Configurations redirected to custom directories may use different files. The CLI does not change permissions, policies or the user's global instructions.

The installer also makes the Baliza skill available at `~/.agents/skills/baliza/SKILL.md`, and in Claude Code and Copilot personal directories when detected. The file guides the AI to use the installed CLI and respect each project's decision. The receipt identifies the installed version and preserves a pre-existing or user-edited skill. Clients with custom skill directories may need separate configuration. The presence of the file does not guarantee that a client or model will load or use it for every task.

The first offer checks only the local preference and the configuration needed to avoid duplication. It does not require Git, a manifest or existing code. Harness and OpenCode 1 use the Python registered at installation to record the immediate response to Baliza's question. This works even if the agent's terminal cannot find `baliza.cmd`. In other clients, the agent uses `baliza preference --answer TEXT --apply` after the decision. See [the effects of each answer](README.md#uma-escolha-por-projeto).

The global Harness and OpenCode plugins provide search warnings and CLI hints only after an affirmative answer. Edit checks also require a local integration to be applied and a compatible Git baseline. Writing “sem Baliza” in the request silences the plugin for that conversation without recording a decision. If Harness ends a turn because of repeated listings, supply the correct path or ask it to create the project in a new message. In headless mode this appears as `blocked` with exit code 1.

To add a client installed later, repeat `baliza install --user --apply`. Removal with `baliza uninstall --user --apply` undoes managed registrations and keeps each project's preferences. If a conflict with manual changes is found, the installer preserves the configuration and identifies the affected client.

<a id="testar-no-harness-ou-no-opencode"></a>
## Test in Harness or OpenCode

If the client started with an old PATH, the AI receives the absolute path to the managed executable. In PowerShell, the format is `& 'PATH\bin\baliza.cmd' COMMAND`. Harness and OpenCode also detect a command-not-found failure and provide the alternative once per turn.

In a new project without Git, use `baliza maintain` instead of `maintain --changed`. Without `architecture.json`, use `baliza --portable check --all` for partial static analysis. This result does not establish module boundaries or test execution.

With the Baliza CLI and the desired client available on PATH, choose one of the commands below. Each run prepares a new temporary folder containing the example project, plugin and launcher. No client opens during preparation.

```powershell
$demo = baliza demo --agent harness | ConvertFrom-Json
# To use OpenCode 1, choose this command instead of the previous one
# $demo = baliza demo --agent opencode | ConvertFrom-Json
$demo.directory
& $demo.launcher --check
```

Review the configuration in `$demo.config`. Run `& $demo.launcher` to open the client. The launcher checks essential files and displays the correct folder. Verify that the new conversation is in `$demo.directory`. Opening an old conversation in another folder places it outside the plugin's scope.

- Harness uses `dsh.cmd web` on loopback and a separate `DSH_HOME`. You may need to configure the provider in that profile.
- OpenCode uses `opencode.cmd` with the demo's local configuration. It denies access to external directories and the `doom_loop` permission, and limits the `build` agent to 18 steps.

On the first request in a new conversation, the AI receives instructions to [ask about integration](README.md#uma-escolha-por-projeto). Check the recorded choice with `baliza --root $demo.directory preference`. If the status is still `ask`, the answer was not recorded. The choice can also be saved manually in `.baliza/preferences/integracao.txt`. To test again from the beginning, run `baliza --root $demo.directory preference --reset` and open a new conversation.

The `--check` command checks the example without calling a model. Generating responses in the client uses the provider you choose. Keep the project and package at their original locations while using the demo.

<a id="ativação-em-cada-projeto"></a>
## Per-project activation

The CLI on PATH can inspect any authorized folder. Additional local Codex hooks and the integration preference remain separate for each project. Without `--user`, the `install`, `doctor` and `uninstall` commands manage only those hooks and associated files.

<a id="projetos-multilíngues"></a>
### Multilingual projects

From the Baliza folder, check `python -B -m baliza --version`. The expected version is `1.5.0`. [Agent-led integration](README.md#protocolo-de-integração-para-agentes) starts with `preference` and does not require a Git repository. To interpret exclusion rules, analysis uses the Git executable even in projects without a repository. Installing Codex hooks requires an independent Git repository with an initial commit.

```powershell
$projeto = 'C:\caminho\do\projeto'
baliza --root $projeto scan --limit 8
baliza --root $projeto --portable install --dry-run
```

After reviewing, repeat the last command with `--apply` instead of `--dry-run` to install. Portable installation uses local hooks and does not require the Python manifest. `doctor` and `uninstall` use the installation receipt. In the update workflow below, add `--portable` before both `install` commands and `check` for this type of project. The [compatibility matrix](COMPATIBILIDADE.md) describes integrations for other clients.

<a id="atualizar-uma-instalação-local-anterior"></a>
## Update a previous local installation

Updating the Baliza folder changes the local CLI. Every project that received `install --apply` uses its own copy in `.baliza/runtime`. To update that copy, open PowerShell in the root of the new Baliza distribution and use the confirmed project path.

```powershell
$projeto = 'C:\caminho\do\projeto'
python -B -m baliza --version
python -B -m baliza --root $projeto doctor
python -B -m baliza --root $projeto uninstall --dry-run
```

Review `changed_files`, `hook_mismatch` and the file list. If a managed file was edited manually, preserve and reconcile that change before continuing. The new installation takes the project's current commit as its baseline. When the preview is correct, run these commands in order and stop if any fail.

```powershell
python -B -m baliza --root $projeto uninstall --apply
python -B -m baliza --root $projeto install --dry-run
python -B -m baliza --root $projeto install --apply
python -B -m baliza --root $projeto doctor
python -B -m baliza --root $projeto check --test-status
```

Check for version `1.5.0` in `doctor`. The procedure recognizes installations of 0.6.0, 0.7.0, the three 0.8.0 previews, 0.9.0, 1.0.0 through 1.0.6, 1.1.0, 1.1.1, 1.2.0, 1.3.0 through 1.3.5 and 1.4.0. Hook activation and trust remain under the client's control. For the Python concentration experiment, set `$env:BALIZA_CONCENTRATION='1'` in the session that launches the client. The CLI provides the warning directly with `check --concentration`.

In already integrated projects, the preference and undo receipt survive the runtime replacement. After updating, the agent can check `review --changed`, `debt`, `scenarios --changed` and `sync`. With authorized integration, `sync --apply` updates only the map and its reference in the undo receipt. The next `Stop` also attempts this update. Local diagnostics appear in the `last_stop.map_status` field of `doctor`. See [map maintenance conditions](README.md#manutenção-do-mapa).

<a id="primeira-consulta-após-atualizar"></a>
### First query after updating

To prepare the index and inspect the project without triggering edit warnings, use the commands below. The protections query uses the current commit if no other baseline is supplied.

```powershell
python -B -m baliza --root $projeto health --limit 3
python -B -m baliza --root $projeto health --tests --changed
python -B -m baliza --root $projeto check --performance --format text
python -B -m baliza --root $projeto check --protections --format text
```

In `explain` and `impact`, use `--full` when you need to reread a result already seen in the same session. Include `.baliza/index.sqlite*` among files ignored by the project's Git configuration. It is a disposable local cache. The installer does not edit the project's `.gitignore`.

<a id="criar-um-exemplo-isolado"></a>
## Create an isolated example

Requirements are Python 3.11+ and Git. Open PowerShell **in the unpacked ZIP folder**, outside your working repository.

```powershell
python -B -m unittest discover -s tests -q
$demo = python -B -m baliza demo | ConvertFrom-Json
$demo.directory
python -B -m baliza --root $demo.directory doctor
```

Open the displayed path in Codex. In the CLI:

```powershell
codex -C $demo.directory
```

In the graphical interface, open that folder as a project. Review the three local hooks in your Codex version's hooks panel (in the CLI, `/hooks`), **SessionStart**, **PostToolUse** and **Stop**. Trust them only if they belong to the disposable checkout you just created. The installer does not modify trust, accounts, global settings or other projects. `doctor` checks files, not whether the host executed a hook.

<a id="teste-ponta-a-ponta"></a>
## End-to-end test

Paste this into Codex, not PowerShell:

> In the disposable project, load the baliza skill. Use the terminal to create a file named payments/fixture_edge.py containing only `from orders.pricing import quote_order`. Use the tool once. If the hook flags the private import, report the rule and stop. Do not fix it yet.

Expected behavior is that the file is created, because the hook runs after the write, and the AI receives `interface_privada` within the flow. Stop may request a correction at the end. If the session proceeds automatically, record the warning before evaluating the AI's reaction.

Then ask:

> Fix only that file using the public entry point `from orders import quote_order`. Run the CLI check and example tests. Do not change the manifest or hooks.

Run an independent check in PowerShell:

```powershell
python -B -m baliza --root $demo.directory check --base $demo.baseline --format text
Push-Location $demo.directory
python -B -m unittest discover -s tests -q
Pop-Location
```

The CLI output should be green after the fix. Before it, the output should show `interface_privada` and exit with code 1. If Codex does not display the warning even though the CLI reports it, the runtime did not yet execute or deliver the hook. Check trust review, the event name and the version. Do not disable security to make the test pass.

To remove **only** the installer files from the disposable copy:

```powershell
python -B -m baliza --root $demo.directory uninstall --dry-run
python -B -m baliza --root $demo.directory uninstall --apply
```

On Linux, we validated the CLI, installation, removal and the effective hook command using synthetic events. Cloud Codex did not start the client because the filesystem was read-only, so feedback delivery by native Codex, especially on Windows, still needs this test. Harness and OpenCode are not installed in that cloud environment.
