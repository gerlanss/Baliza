# Baliza

[![Ko-fi](https://img.shields.io/badge/Ko--fi-Support%20OtimiTare-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/otimitare)

**Local tooling that helps AI coding agents navigate a codebase instead of
guessing.** Baliza maps your project, points the agent at the right files,
contracts and tests before it edits, and flags gaps in test coverage.
Analysis and planning run locally.

Works with Codex, Claude Code, DeepSeek Harness, OpenCode, Cursor and
VS Code (Copilot agent).

In one controlled run (the [Pawline experiment](lab/README.md),
[video, 3m55s](https://youtu.be/8z4yoMhl8CY)), the agent without Baliza
caught 1 of 3 planted defects; the agent with Baliza caught 3 of 3.
One run, not a benchmark — the protocol is in the repo.

## Install (Windows)

Python 3.11+ and Git, then from the root of this distribution:

    python -B -m baliza install --user --apply

Then `baliza --version` and `baliza doctor --user` in a new terminal.
Full guide: [WINDOWS.md](WINDOWS.md).

---

## Baliza 1.5.0

Baliza helps AI agents understand projects, locate rules, and apply changes with local validation. The AI asks whether to integrate Baliza, remembers the answer per project, and carries out the technical steps.

### Windows installation

With Python 3.11+ and Git installed, run `python -B -m baliza install --user --apply` at the root of this distribution. The CLI is added to the user's PATH automatically. Open a new terminal and check `baliza --version` and `baliza doctor --user`. The installer registers Baliza in [compatible user profiles](WINDOWS.md#global-activation). Restart open clients. In Codex, review the new hook in `/hooks`.

Installation makes the skill available in compatible global directories and preserves existing skills. It guides the AI to use the installed CLI and respect each project's integration decision. Discovery and use depend on the client and its skill configuration.

The skill directs the AI to write and maintain documentation and comments in the language requested by the person, or in their language when they do not specify another. The person can answer naturally. The AI handles any required commands and language selection. For Baliza-managed maps and comments, `integrate --language en` and `integrate --language pt` select English or Portuguese. When omitted, the existing integration's language is preserved. For a new integration, the language follows an unambiguous English or Portuguese approval, with English as the fallback. Existing Portuguese integration receipts remain compatible. Some diagnostic notes in a generated map may still be in Portuguese.

When building the inventory and map, Baliza respects Git exclusion rules, including `.gitignore` in projects that have not been initialized with Git. Matching files are excluded from analysis even if already tracked. Git must be available to interpret these rules. Analysis stops if the check fails.

`.gitignore` controls file selection and alone does not guarantee that a map is suitable for publication or free of sensitive data. Included sources may still mention private data. Indexes, maps, and receipts produced before this version may retain earlier data. Review them before sharing or replacing them.

On an integrated project, `baliza sync --apply` also removes entries for currently ignored paths from the managed SQLite index, including historical tables. It does not create a missing index. If the database is locked or cannot be identified as a managed index, the command reports `cache_unavailable` and preserves it. The cleanup does not erase old exports, rollback receipts, backups, or necessarily all remnants in SQLite storage.

### Integration question on the first request

Open the folder normally and start a new conversation. User installation supports Codex, Claude Code, DeepSeek Harness, OpenCode 1, Cursor, and VS Code with the Copilot agent. The question also works in an empty folder without Git. Opening it does not create project files. If no [choice for this project](#one-choice-per-project) exists, the AI should ask whether it can integrate Baliza. A recorded answer applies to other clients opening the same root. For clients that rely on Markdown, load `BALIZA.md` in the agent instructions to follow this flow.

### Planning a change

Tell the agent what should change in your own words. For a broad task, it can ask Baliza for a short plan. For instance, when adding multiple storefronts the agent can check where order data assumes a single store. The following are examples of internal agent queries.

```powershell
baliza plan "Support multiple stores" --term orders --scope store_id
baliza plan --file src/orders.py --limit 2 --json
baliza impact --portable src/orders.py --symbol list_orders
baliza plan
```

The agent translates the request into project terms. The local planner matches words against paths, symbols, identifiers, routes, contracts and recorded decisions. Supply additional terms in the source language with `--term`. Use `--file` to anchor an investigation. A task with no matches returns `no_match`. With no task, Baliza prioritizes maintenance across the project.

The plan traces up to two hops, identifies contracts to inspect, points to tests and proposes an order for checking and changing the code. It also highlights possible assumptions, such as selecting the first result or enforcing a unique key. With a proposed partition column, `--scope` looks for fixed identifiers and literal SQL statements that omit the column. A database policy, view or upstream filter can still enforce isolation. Check the lines and try the suggested counterexample before changing a rule.

Output defaults to three items per evidence group. `--limit` accepts 1 through 20. The ordered steps are separate. Use `--json` for structured locations, reasons and confidence. With an integrated project and an explicit `--session ID`, repeated text queries return only changes and can reuse the source index. `--full` bypasses that output filter. Task descriptions and answers are not saved by query memory.

### Review priorities and test evidence

`review`, `plan` and portable `health` rank findings before applying the display limit. The score compares task relevance, confidence, complexity, depth, distinct consumers, imports, recent changes and available test evidence. Higher scores mean review sooner. A score is not a probability. On a standalone repository Baliza samples up to 50 first-parent commits. Missing history and line coverage appear as `null` in JSON. The extra history query and ranking only run on demand.

When an authorized Python test run writes a new or changed root `coverage.json` in coverage.py format, Baliza can associate reported hits and misses with each function. For example, in a trusted project already using pytest-cov, the agent can run `baliza --portable test --run -- python -m pytest --cov=src --cov-report=json:coverage.json`. The runner must recognize a passing suite. The report must be unignored, at most 4 MiB, and match the recorded digest and current tested sources. A test reference alone only shows a connection. Even executed lines do not establish that assertions check the right behavior.

### Architecture decisions

The agent can recall a confirmed rationale with `baliza decision --file src/orders.py`. To document a decision within the authorized scope, it first previews the record and then adds `--apply` to create it.

```powershell
baliza decision --file src/orders.py --title "Keep writes together" --why "Creating the order and reserving stock must commit in one transaction."
```

Recording requires an accepted and applied integration. Each decision is a new Markdown file under `docs/decisions/` with a title, rationale and up to 12 indexed sources. Write the explanation in the person's requested language. Keep sensitive data out of these shareable files. Baliza does not infer a rationale from source code or conversation history.

Planning, portable impact and focused maintenance can recall these records. A changed source marks the rationale for review. Use `--supersedes ID` for a replacement and `--history` to inspect earlier choices. Edited records are preserved and excluded from automatic recall. Removing or ignoring a source also hides the linked rationale from recall without deleting the original document.

### Empty searches in OpenCode 1 and DeepSeek Harness

In global plugins, warnings, pauses, and CLI access hints require an affirmative preference. In packages prepared for a specific project, checks remain available when no preference exists. Both respect a recorded refusal or deferral.

On Windows, the global installation tells the AI how to call the CLI by its absolute path if PATH does not include Baliza. In Harness and OpenCode, the plugin presents this alternative after consent and when it identifies a missing command. The hint appears once per turn. Standalone packages do not assume that the global CLI is installed.

If the agent keeps searching without results, Baliza asks it to check the folder. A generic search that finds only Baliza's control files also counts as empty. The adapter tracks the sequence in the current turn and stores only hashes and counters of completed queries.

For terminal listings and `glob` searches with results, the adapter identifies repeated queries. Each query must produce the same result as before.

| Listing sequence | Warning | Interruption if repeated |
| --- | --- | --- |
| The same query | 3rd call | 5th call |
| Two alternating queries | 4th call | 6th call |
| A combination of known listings, including empty searches after successful ones | 3 consecutive previously seen queries | 2 more repetitions after the warning |

Listing history compares at most the last 12 queries. Harness ends that turn. OpenCode refuses repetitions of the last two listings until another action or the end of the turn. A new message allows work to continue. A changed result resets the count. Other recognized terminal reads can produce a warning. Tests, builds, and unknown compound commands are excluded.

To optionally test in a disposable project on Windows, use `baliza demo --agent harness` or `baliza demo --agent opencode`. Each command creates a disposable project and reports the path to a [local launcher](WINDOWS.md#test-in-harness-or-opencode). Normal use with global profiles does not require these launchers.

### Pawline experiment

<a href="https://youtu.be/8z4yoMhl8CY"><img src="lab/youtube/Pawline-EN.png" width="520" alt="Watch the Pawline experiment on YouTube. The tests caught 1 of 3 bugs without Baliza and 3 of 3 with Baliza."></a>

[Watch the comparison on YouTube · 3m55s](https://youtu.be/8z4yoMhl8CY)

Two agents received the same request to build a veterinary management system. In the final version, the agent without Baliza had 22 tests and detected one of three simulated defects. The agent with Baliza had 17 tests and detected all three. This comparison describes one run. The [lab protocol](lab/README.md) explains how both projects were evaluated.

### Warnings during editing

Python test analysis also tracks sums and differences of two integer parameters. A comparison may use the calculation directly or a local variable assigned in the preceding statement. For example, if a reservation calculates `livres = capacidade - ocupados`, Baliza looks for test calls below, at, and above the compared value. A call with dynamic data makes the case inconclusive. A found example shows the test input but does not prove that the result was asserted.

The analyzer understands reversed bounds, chained comparisons, and both orders of lower- and upper-bound rejection. An inventory suggestion also requires evidence of the operation and identifiable HTTP tests. An unknown call in the comparison or replacement of the variable breaks the association. Inconclusive cases remain available in `scenarios`, outside the automatic warning.

In integrated projects, a Python function that concentrates several operations in one selector may receive an extraction suggestion with a line range. The agent should preserve shared validation and check the operation's contract. The warning is advisory. Baliza also distinguishes web sources with many compressed blocks on one line from generated files, comments, and long strings.

At completion, inventory analysis recognizes rejections through a simple local function that always raises an exception. Ambiguous definitions and functions that can return are excluded from this inference. A sale identified as a service does not cover selling the last unit of a product. When both inventory cases are missing in the same file, one warning asks for tests that adjust stock to zero and sell the remaining unit.

### Organization from the first edit

The first application of `integrate --apply` returns `layout` to the agent. At `SessionStart`, a valid integration includes this guidance in normal context, including portable mode. Guidance prioritizes the manifest and existing conventional folders. In a new Python project, it suggests keeping entry points and configuration at the root, grouping modules into packages, and separating the interface if present. No empty folders are created. Resuming a session does not repeat the instruction. For initial guidance in English, set `BALIZA_LANGUAGE=en`.

When an entry point starts bringing together at least three related root modules, review may report `modulos_na_raiz` before the first tests. The advisory follows the same session memory as other suggestions and does not block delivery. The agent chooses domain names and subfolders according to actual responsibilities.

In web applications with loose Python modules at the root and a separate interface, `organize` also recognizes a group without a common prefix. The proposal keeps the entry point and creates `backend/` only when there is a single entry point, a connected core, links to the suite, and an available destination. Import checks and repeated tests remain mandatory for automatic moves. A dynamic entry point, explicit module contract, or ambiguous structure may prevent the proposal.

### Maintenance by another agent

Start with `baliza maintain --file src/pedidos.py`. The short JSON response points to a decision to check, local imports, source importers, and tests that reference it directly. Each group lists up to two paths from the root. `more_links` indicates more are available. Use `impact` to investigate a symbol or other calls.

Before finishing, `baliza maintain --changed` prioritizes up to three sources. Use `--language en` for questions in English and `--keys` for keys accepted by `dismiss`. Analysis is local and read-only. The AI confirms the rule, comments in the person's requested language, and runs tests. A useful comment explains why a change needs coordination and where to check the other side. Include only real project paths.

Relationships are static. Analysis resolves local Python and JS/TS imports, as well as indexed HTML asset references. Dynamic imports and indirect relationships may be omitted. A path in a comment does not establish its accuracy. Baliza does not include comment text in the `maintain` response. In integrated projects, at most one new hint may appear after tests pass. A test gap takes priority.

### Updating comments

With an affirmative preference and applied integration, Baliza checks references on Codex `PostToolUse` and `Stop` events and before `test --run`. It maintains a short line at the start of eligible Python and JavaScript/TypeScript sources. The line identifies dependencies, consumers, and direct tests. Paths are relative to the root and readable by any AI, even without the CLI. The limit is 180 characters and two paths per group.

Removing an import also updates the other end. Removing the last reference removes the line. Summaries managed by `baliza:doc` are also recalculated when enough information is available. The change occurs before checking and invalidates test evidence for the previous version. The AI should test the current files.

- Outside hooks, use `maintain --preview` and `maintain --apply`. Use `--changed` to create notes only on sources changed in Git. Existing notes are rechecked in both directions. With `--file`, only the specified source is edited.
- `maintain --remove --apply` removes intact navigation lines. Synchronization can recreate them while integration remains active. Change the project's preference to suspend it.
- An incomplete analysis or invalid receipt prevents writing. A manually modified managed comment is preserved. Check conflicts with `maintain --preview`. Generated or minified sources, tests, and incompatible formats are excluded.
- The AI updates handwritten explanations when rules change. `maintain --changed` warns about recognized paths that existed in the baseline and have disappeared. Natural-language explanations are not rewritten mechanically.

### Inventory boundaries and HTTP tests

For recognized Python routes, `scenarios --changed` looks for two cases where equality matters. An adjustment may bring the balance exactly to zero, and a sale may consume the last unit. Baliza distinguishes a success response tied to the boundary, a missing input, and an unknown initial balance. Restocking invalidates the previous balance. Analysis also recognizes the balance assignment immediately before a range guard and linear tests with `self.subTest`. At completion it may combine both points into one advisory. To test suite sensitivity in a trusted project, inspect `mutate --file app.py --limit 2` and, if authorized, repeat with `--run`. Associating a suite with a route remains a hypothesis until the mutation runs.

### Folders and subfolders by responsibility

After integration is accepted and applied, `baliza --portable test --run -- COMMAND` can reorganize one group per approved run. The agent can also query `baliza organize` without writing or running tests. Use `--changed` to prioritize groups with changed sources and `--base REVISAO` to select the Git baseline. To apply directly in a trusted project, use `baliza organize --apply`. This discovers local validators by default. To select a recognized suite, end with `--verify python -B -m unittest discover -s tests`, for example.

Baliza looks for at least two neighboring files with a shared domain prefix, imports connecting them, and suite references directly or through a consumer. A connected subset can justify another folder at any depth. Each filename is preserved. For example, if the sales group has refund, card, and dispute subdivisions, `sales_refund_card_dispute_open.py` can move to `sales/refund/card/dispute/sales_refund_card_dispute_open.py`. Names or file sizes alone are not enough.

The plan checks local import relationships before and after, adjusts identifiable paths in comments, and updates the map. The same suite must then continue passing with the same count. Failure or loss of tests rolls back the batch. A conflicting concurrent edit is preserved and flagged for review. External effects of the tests themselves are outside that rollback. Hooks never start this test run. After successful reorganization, use project history to undo it. `integrate --undo` remains limited to the original integration batch.

Automatic moves cover Python and JS/TS modules with static resolution and recognized unittest, pytest, or Node selections. A group stays in place when it would move a recognized script target, a Sema implementation or a file named by an active decision. Baliza also defers moves when it cannot verify the decision records.

Do not use this path to move framework routes, generated sources, or files governed by a Python module manifest. With an incomplete index, collision, uncertain dynamic dependency, or insufficient test evidence, the group remains in place. Links and counts help select and revalidate a batch. They do not measure line coverage or guarantee compatibility with external consumers.

### Quiet organization guidance

During editing, Baliza compares code with the Git baseline. The agent receives **at most one suggestion per event**. Errors take priority, and the total limit is 300 UTF-8 bytes. A well-identified repetition of new logic takes priority over line-ending conversions. The session remembers displayed groups even when their line numbers change. A regression may appear again. Organization and test scenario warnings never block completion.

| When the AI needs more context | Query |
| --- | --- |
| Check what appeared during the task | `review --changed` or `review --changed --base REVISAO` |
| Find a file's responsibilities, consumers, contracts, and tests | `review --file src/lib/payment-settlement.ts` |
| See where a rule was copied, including a screen without a direct import | `impact src/lib/payment-settlement.ts --symbol settlePayments` |
| Compare new, resolved, worsened, and reduced issues | `debt --base HEAD` |
| Inspect boundary examples in test calls | `scenarios --changed` or `scenarios --file src/lib/payment-settlement.ts --symbol settlePayments` |
| Plan a stronger test of a changed condition | `mutate --file src/lib/payment-settlement.ts --limit 3` |
| Also inspect older issues and medium-confidence hypotheses | `review` or `--portable health` |

Use the same root for every query. `review` returns compact JSON with the first five groups, totals per rule, and code references. `--limit` widens the selection, and `--format text` provides readable output. `partial` flags omitted inputs or an incomplete comparison. Analysis is static. Similarity suggests where to inspect the code. Task context determines whether rules should be shared.

### AI workflow when changing a rule

Before editing, `impact` identifies possible sources to reuse, tests linked to the symbol, and up to two scenario groups. Analysis distinguishes identical preparation steps from different conversions elsewhere in the chain. In Python code with a manifest, use `--portable impact` for this cross-project view. Use `--full` for medium-confidence hypotheses and `--json` for structured references.

Choose the query needed to check the result. `debt` separates duplication, coupling, cycles, complexity, responsibilities, size, rules without associated tests, and scenarios without examples. A reduction in another file does not hide a new issue. `scenarios` distinguishes inputs found (`observed`), absent from recognized calls (`missing`), and inconclusive (`unknown`). An example in test code may be disabled or lack an assertion. These classifications do not prove execution.

In trusted projects, the AI can run an authorized suite through the CLI. The example below uses local project configuration.

```powershell
python -B -m baliza --root PROJECT --portable test --run --reuse -- node --import tsx --test tests/payment-settlement.test.ts
python -B -m baliza --root PROJECT --portable check --test-status
```

`--reuse` allows skipping a previously approved run with the same command and recognized inputs. Omit it when a fresh run is needed or after external dependencies or configuration change. `command` reports the process and `tests` identifies the runner, count, and result when verified. The agent should report the scope it ran. Baliza does not read terminal history. Authorized integration also records recognized suites in the receipt. Hooks never start tests.

When finishing with valid evidence and no errors, the hook may report a new high-confidence gap once. To dismiss a suggestion, use `dismiss --session ID --key CHAVE` with the key from `review` or `scenarios`. `--undo` restores it. Dismissal applies only to that baseline, session, and evidence. The full query remains available. Errors, test failures, and mandatory rules are excluded from this memory.

### Targeted mutations on demand

```powershell
python -B -m baliza --root PROJECT mutate --file src/lib/payment-settlement.ts --limit 5
python -B -m baliza --root PROJECT mutate --file src/lib/payment-settlement.ts --limit 5 --timeout 30 --run
```

The first command shows the plan. The second requires authorization to execute trusted code. The trial changes comparisons on modified lines and can shift integer boundaries in cents. It first runs associated tests on the original code, then each variant in another temporary copy. The copies protect the working tree from direct Baliza edits. The process still has access to system resources. Use additional isolation when tests have external effects.

`killed` means an assertion detected the change. `survived` calls for a review of observable behavior. `inconclusive` means the result cannot establish an outcome. A failed control, timeout, or unavailable dependencies prevent a complete result. Accepted limits are 1 to 20 mutations and 1 to 180 seconds. Mutations do not contribute to normal test evidence.

### One choice per project

> Would you like to integrate Baliza into this project? The AI may document and reorganize code and run local checks. You may answer in your own words. This choice applies only to this project.

| Response | Effect |
| --- | --- |
| **Yes** | The initial flow creates the map at `docs/BALIZA.md` and the rollback record in `.baliza/integration/`, even in an empty folder. It does not edit source files or run project scripts. |
| **No** | Disables integration in that folder. Baliza records the refusal in the user profile without creating files in the project. |
| **Later** | Defers the choice in that folder and silences new offers until the preference changes. It is also saved in the user profile. |
| **Free text** | A conditional response such as “yes, but only the map” does not authorize automatic application. The CLI and manual editing can save the condition. Plugins avoid copying an ambiguous chat message to disk. |

Harness and OpenCode 1 record a short choice directly through the plugin without relying on the terminal PATH. They check that Baliza offered integration in the same session and that the AI asked the expected question on its own. Only the user's immediate reply is accepted. OpenCode also accepts a structured response from the `question` tool. A standalone “yes,” a tool message, or a question combined with another request does not authorize integration. If the model changes the question enough that it is not recognized, the choice remains pending.

“No” and “Later” apply to future conversations by the same user in the same root. Baliza names the preference file with a SHA-256 hash of the complete folder path. Two folders with the same name in different locations have independent decisions. Moving the project changes its identity. Reusing the same path retains the choice.

On Windows, the file is stored in `%LOCALAPPDATA%\Baliza\preferences`. On other systems it is stored in `$XDG_STATE_HOME/Baliza/preferences/` or `~/.local/state/Baliza/preferences/`. A refusal in the profile takes precedence over an earlier acceptance in the project. The profile never grants authorization. Harness and OpenCode finish recording a refusal without listing the project or sending instructions to the AI.

To skip the offer in Harness or OpenCode, write “without Baliza” in the request. This silences the plugin for that conversation and leaves the saved preference unchanged. When integration is authorized, a conflicting manually edited map is preserved and the agent receives a pending-integration warning.

To receive the question again, ask the AI to run `baliza preference --reset` in the project root and start a new conversation. To change the preference directly, use `baliza preference --answer Yes`. This records authorization. Integration is performed separately with `baliza integrate --auto`. A subsequent refusal preserves existing files and leaves `integrate --undo` available.

Baliza continues to read earlier and manually recorded choices from `.baliza/preferences/integracao.txt` in UTF-8. The CLI creates an exclusion rule alongside choices saved in the project. If you create the file manually, keep it out of Git. Preferences survive hook removal.

### Integration protocol for agents

1. If the plugin already recorded the decision, continue the original request. In other clients, query `python -B -m baliza --root PROJECT preference`. With `status: ask`, ask naturally in the person's language and wait for their answer in their own words. Handle any CLI calls internally. If an unambiguous, unconditional response was not recorded, interpret it in context and record the equivalent affirmative, refusal, or deferral with `preference --answer TEXT --apply`. Never treat an ambiguous or conditional answer as authorization. An affirmative can create the map; an existing choice is not overwritten. Without `--apply`, the command only saves or changes the preference. For a refusal or deferral, do not insist. Never execute the file contents.
2. With `yes`, call `integrate --auto` in the same root. The analysis is local and does not write to the project, use a cache, or run project code. In a folder without a repository, Git uses a separate temporary folder to interpret exclusion rules. The JSON response lists concrete actions, file-size pressure points, and available validations. Calling `integrate` directly also returns the question if the choice is pending.
3. If `status` is `planned` and the task authorizes editing and execution in the trusted project, use the `next` arguments with the same CLI and root. The `--expect` identifier binds the plan to the analyzed inputs. Recalculate if anything changed. As a shortcut, `integrate --auto --apply` plans and applies in one call.
4. Read `verification` and `checks`. `passed` applies to the selected processes. A type check alone does not establish behavior. Treat `not_run` as pending validation. If a file remains above the limit, investigate the indicated symbols and consumers before splitting it. `unchanged` means the work need not be repeated.
5. `integrate --undo --auto` computes the rollback of the last batch. Apply `next` under the same scope conditions. Later edits to files in the batch or newly detected imports of the extracted module prevent rollback.

The agent receives concise JSON by default. `--json` includes the full diagnosis, `--diff` adds the excerpts that would change, and `--format text` is for inspection. The `next` output is an argument list that must be passed directly to the CLI without shell interpolation. A plan does not grant permissions.

| Action | Automatic criterion |
| --- | --- |
| Map | Maintains `docs/BALIZA.md` with areas, observed responsibilities, duplication, symbols, test references, routes, contracts, and items to review. Preserves manual documents. |
| Document code | Records an observed condition, operation, or call in one line. When evidence is missing, lists declarations. Selects up to three sources called by at least three other files, with at least one non-test consumer. Prioritizes rules repeated in the interface and files referenced by tests. |
| Reorganize | Simulates moving independent functions to sibling modules. Below 700 lines, it also requires signs of distinct responsibilities and a test linked to the function. Selects up to five extractions per batch, one per source, when tests are detected for the language family. Keeps access through the original source. |
| Validate | Discovers local TypeScript, `node:test` with or without `tsx`, and `unittest`. Runs only during authorized application. A failure restores managed files that remain intact. |

For AI-directed actions, `--annotate FILE` and `--extract SOURCE FUNCTION DESTINATION` restrict selection to the indicated sources. With `--auto`, validation discovery remains active. Without `--auto`, `integrate --apply` maintains the map and applies only the specified edits. `--verify` at the end of the arguments adds a specific validation. Use only trusted commands.

The local `.baliza/integration/last.json` record contains the previous file versions in Base64 and is protected by a local `.gitignore`. It is private code. Each batch with changes replaces the previous rollback record. A call without changes keeps the record. Hook installation remains separate. Hooks do not reorganize sources or run the suite.

### Map maintenance

Starting in 1.5, [supported user integrations](WINDOWS.md#global-activation) can silently refresh `docs/BALIZA.md` at completion. They require an affirmative preference, a valid prior integration, an intact map and a complete read. The hook compares a digest of eligible inputs, skips unchanged content and reuses indexed facts when an index is available. A source edit can change the receipt even when the rendered map stays identical. The hook preserves manual edits, never starts tests and sends no extra prompt. Delivery depends on the client and its trust settings.

A project-local Codex `Stop` hook takes precedence over the global Codex hook. It can defer the update if the check fails, a blocking error exists, configured test evidence is missing, or the time budget is low. Global completion hooks update the map independently of test status. A current map is not proof of passing tests. Map updates preserve batch rollback.

The agent can inspect `last_stop.map_status` in `doctor` or call `sync` directly. For clients without a completion event, the CLI provides the same way to update an authorized map.

```powershell
python -B -m baliza --root PROJECT sync
python -B -m baliza --root PROJECT sync --apply
```

`stale` indicates an available update, `updated` confirms the write, and `current` confirms matching content. Preserve manual edits on `conflict`. `busy` indicates another operation, `partial` an incomplete read or size limit, `disabled` missing consent, `unmanaged` a missing map or receipt, and `cache_unavailable` an index that could not be safely cleaned. An applied synchronization reports `cache_cleanup` separately from the map status. The event can record `deferred` due to time. Synchronization does not run project commands.

### Portable navigation

Use `scan` to discover technologies. Query a file, function, or line with `explain` or `impact`. For example, TypeScript projects can be queried without creating a Python `architecture.json`.

```powershell
python -B -m baliza --root PROJECT scan
python -B -m baliza --root PROJECT impact src/lib/payment-settlement.ts --symbol settlePayments
python -B -m baliza --root PROJECT --portable health --changed
python -B -m baliza --root PROJECT --portable check --all --format text
```

Portable mode locates symbols, links calls, and points out routes and local imports to review. The output identifies partial analysis. Full Python architecture rules remain in the default mode. See the [compatibility and limitations matrix](COMPATIBILITY.md), [trial results](RESULTS.md), and [local installation guide](WINDOWS.md).

## Python projects with a manifest

Baliza checks contracts between Python modules and helps locate rules before editing. Version 1.5.0 retains manifest version 1. No new fields or external service are required.

| When | Behavior |
| --- | --- |
| Session start | Offers integration if the choice is pending. After the choice, provides brief architecture guidance. |
| During editing | Up to three errors or one suggestion within 300 UTF-8 bytes. Repeated findings stay silent. |
| Before completion | Reads the code and test evidence again without relying on the index or previous messages. |
| On demand | `explain` locates the rule. `impact` shows its dependents. `health` investigates queries and potential test gaps. |

### Find the rule before editing

Run these from the root of this copy. The first command preserves the original map. The others query a section or symbol, with text or JSON output.

```powershell
python -B -m baliza --root example explain payments/checkout.py
python -B -m baliza --root example explain payments/checkout.py --line 3
python -B -m baliza --root example explain payments/checkout.py --symbol checkout --json
python -B -m baliza --root example explain payments/checkout.py --symbol checkout --full
```

Use a line number starting at 1, a function name, a qualified name such as `Order.total`, or a branch's literal action such as `cancel_sale`. If ambiguous, specify the line. The command reads Python code and declared tests without importing them. It shows up to three references with path, line, excerpt, and reason. `declared` comes from the manifest. `target` records the observed excerpt. Each `references` item distinguishes observed calls from candidate relationships. An indirect test includes `via`, identifying the other operation.

When multiple modules declare the same test folder, query the class or method. Baliza follows local calls, including calls through `self`, and sorts modules by the number of tests using them. Text output highlights decisions and pending items with line numbers and shows up to five cases. JSON includes all cases in `focus` and the maps in `declared`. Use `--full` to read the maps and remaining cases as text.

`similar` contains up to three operations from the same module, with the excerpt and line of a validation worth checking. Concise text shows at most one and omits analogies for an entire dispatcher. The search combines calls, tables, writes, and identifiers. If a branch only returns a local function call, the comparison uses that function's implementation. For example, explaining a stock transfer can locate the product-type validation in the batch entry operation.

Test search uses top-level imports, simple re-exports, and literal calls. For actions on the same selector, it compares literal terms and prioritizes shared conditions. This heuristic can miss dynamic calls or suggest an irrelevant relationship. A test name alone does not establish a link. Execution and behavioral coverage require their own evidence.

Optionally, write a brief rationale or a decision path on the line immediately above the test. If the policy is undecided, separate alternatives with `|`. `explain` displays the annotation when it finds that test. It opens no links and chooses no alternative.

```python
# baliza: decision The consumed dose remains deducted after a reversal.
def test_consumed_dose():
    ...

# baliza: pending Deduct the deposit from the first installment | Split the remaining balance
def test_sale_with_deposit():
    ...
```

### See impact and query only changes

```powershell
python -B -m baliza --root example impact payments/checkout.py --symbol checkout
python -B -m baliza --root example impact payments/checkout.py --line 3 --limit 10 --json
python -B -m baliza --root example explain payments/checkout.py --line 3 --session revisao
```

`impact` links dependencies, consumers, candidate tests, decisions, and table access. The search considers indirect calls, re-exports, and forwarding of literal actions. Each category shows up to five items by default. `--limit` changes that maximum, and JSON `totals` reports the totals. Links can be incomplete in dynamic code. Check call sites before deciding what to change.

For `explain` and `impact`, `--session ID` or `BALIZA_SESSION` enables local memory. Installed projects also use `CODEX_THREAD_ID` when available and no explicit session is supplied. Repeating the same text query returns only new or changed blocks. Empty output with exit code 0 means the answer was already seen. If a block disappears, a reminder asks the agent to review the set. `--full` and `--json` bypass memory and respect query limits.

SQLite query history stores hashes and expiration times, without the original identifier, responses, or conversation. It retains up to 64 queries per project. Each record expires 12 hours after its last update and is discarded on the next query using memory. Without a session or database access, the response remains visible.

### Investigate concentrated logic

```powershell
python -B -m baliza --root PROJECT check --base HEAD --concentration --format text
python -B -m baliza --root PROJECT check --all --concentration --json
```

The first command compares functions with the Git base. The second also shows existing cases and reports that no comparison is available. The initial hypothesis requires at least 10 distinct literal alternatives for the same selector in `if` or `match`, with two or more statements in at least half the branches. The calculation separates scopes and ignores routers that only delegate. The comparative warning requires an increase in branches with multiple statements. Going from 31 alternatives with 27 local branches to 33 with 29 produces a warning. Extracting the two implementations and returning to 27 clears it, even with 33 alternatives. Renaming the function or selector can appear as a new function.

To try the editing warning, start the client with `BALIZA_CONCENTRATION=1` in its process environment. The completion hook remains independent of the warning. A manifest with zero or one module receives a specific startup message. During edits, Baliza groups outdated maps into a `headers --write` suggestion and shows pending issues again when they worsen or reappear. For size, fluctuations below ten lines since the last warning remain silent. Exceeding the limit remains an immediate error. The token count for 300 bytes varies by client.

The disposable `.baliza/last-feedback.json` cache stores hashes and counts for up to eight sessions. In large batches, excess findings are compared as a group. If the cache is unavailable, messages may repeat. The final check rechecks errors and test evidence. CLI JSON remains complete.

### Check a potentially missing validation

```powershell
python -B -m baliza --root PROJECT check --base HEAD --protections --format text
```

Automatic edit review includes this query. Manual `check` requires `--protections` and a comparable Git base. Baliza evaluates new operations or those that lost a validation relative to the base. To suggest a review, it looks for similar operations in the same module with a shared write and at least two distinct operations using the same protection. It requires at least 90% agreement and discards contradictory predicates or evidence of alternative delegation.

The result is at most one `protecao_candidata` question per check, with a reference line. This clue does not block completion. With one strong example, use `explain`. A legitimate rule can exist in only one operation.

### Investigate excessive queries

```powershell
python -B -m baliza --root PROJECT check --base HEAD --performance --format text
python -B -m baliza --root PROJECT health --changed --json
```

The automatic `consulta_excessiva` warning requires a new item lookup in a materialized collection and an identifiable alternative filtered by the searched field. The warning identifies the filter, function, and implementation line. Moving the excerpt or already using the filter keeps the edit silent. The suggestion does not block delivery.

`health` also shows `SELECT` in loops, repetitions within the same transaction, and lookups without a confirmed alternative. These are clues for investigation. Baliza does not execute SQL or estimate actual database cost. `--changed` restricts results to the comparison with the Git base.

### Query project health

```powershell
python -B -m baliza --root example health --limit 3
python -B -m baliza --root PROJECT health --base HEAD --limit 5 --json
python -B -m baliza --root PROJECT health --tests --changed
```

The command lists functions with the most decisions, function growth with priority for public functions, potential change reach through imports, module dependencies, repeated validations, and tests accessing internals. Each section has its own limit, ten items by default. JSON retains counts in `totals`. `skipped` identifies files excluded from analysis.

Growth uses the difference from the Git base in the same file and scope. Without a repository or valid base, the report states that growth and reach were not evaluated. This diagnosis appears only on request. No health score affects approval.

`health --tests` looks for scenarios present in tests for similar operations. A suggestion provides a reference operation and a test illustrating a rejection, a value limit, or a recognized concurrent call. With `--changed`, it considers production operations that are new or whose body changed. Changes only to tests, comments, or line positions are excluded. Omit `--changed` to review the entire project. An empty list does not prove coverage. The command does not run tests or run in hooks.

### Local index

`explain` with a line, symbol, or session, `impact`, `health`, and the editing hook can create `.baliza/index.sqlite`. Baliza checks content with SHA-256 and maintains relationships among definitions, calls, tables, writes, validations, and tests. During editing, the portable index reuses current source data and Git base versions by content. The Python index reuses valid summaries, loads details as needed, reevaluates importers of added or removed targets, and rebuilds the cycle graph. Changing the manifest or version invalidates analyses. Files must still be read to detect changes with the same size and timestamp.

The local file can contain identifiers, action names, terms extracted from literals, paths, annotation positions, and editing findings. Treat it as private code and ignore `.baliza/index.sqlite*` in Git. Annotations are read from source when a test is displayed. Baliza uses memory if the database is unavailable and preserves unknown files. With commands stopped, the generated index can be deleted and rebuilt on the next query.

Normal `check`, completion, and `explain` with only a file and no memory do not need this database. Initial indexing can take time. The hook checker has a 30-second limit. If final verification does not finish, the result is `nao_verificado`.

### Prepare a module

The example below only shows what would change. In a real project, specify existing tests and the desired public symbols. Repeat `--public`, `--tests`, or `--depends` as needed. Use `--caveat` to record an implementation concern.

```powershell
python -B -m baliza --root example module create estoque --responsibility "Controlar saldo por lote." --public baixar --tests tests --depends orders --format text
```

Review the diff and add `--apply` to write the entry, declaration, and affected maps. The operation preserves manual entry code. If a symbol does not yet exist, it appears in `pending_exports` and `check` continues to require its implementation. Baliza does not invent functions or tests to pass the check. A write error restores files already changed.

### Understand the scope of evidence

In `check --test-status --json`, inspect `coverage.analyzed_files` for files successfully read by the Python analyzer and `coverage.test_inputs` for the list affecting the test signature. The latter is unavailable without a configured test command. Changing a JavaScript file can invalidate evidence without Baliza having analyzed or run the interface. `behavior_coverage: "nao_medida"` indicates that the tool does not measure the behavior exercised by the suite.

The [evaluation protocol](experiments/README.md) documents isolated SQLite and pytest trials and the comparison with 0.4.2. To update a copy using the local installer, see [WINDOWS.md](WINDOWS.md).

## Scope

Baliza is a local checker aligned with `impl`/`vinculos` links, the `SEMA-GOVERNED` marker, and focused navigation in [Sema](https://github.com/gerlanss/Sema/blob/main/SEMA_BOOT.md). It does not modify or depend on Sema. Pilot scope is Python 3.11+ with packages in the project root and Git, with no external runtime dependencies.

- A warning starts at 700 lines. 1,000 still passes. New code above 1,000 fails.
- Legacy code already above the limit appears as mandatory debt. When touched, the checker requires a split and characterization tests. An emergency fix without growth passes only with a file, reason, reference, and expiration in the manifest. It does not waive splitting or other gates.
- New files need domain names. The pilot blocks slicing patterns such as `parte1`, `modulo_01`, `helpers`, `utils2`, and `01_alvo`. It does not promise to judge every name's semantic quality.
- Boundaries apply even to small files. The checker identifies static imports and cycles, recognized dynamic imports, public aliases of private symbols, and file loaders pointing to another module. To cross a boundary, import the public interface by name.
- The map at the start of each module is generated from `architecture.json`, with the entry, permitted callers, dependencies, and test path. Comment on reasons and pitfalls rather than syntax.
- Size and naming exceptions use an exact path and justification for generated code, vendors, migrations, or fixtures. Do not add a new rule or exception alongside a bug fix without review.

## Try it in a copy without installing

From this package root, run:

```text
python3 -m unittest discover -s tests -v
python3 -m baliza --root example check --all --format text
python3 -m baliza --root example map payments
python3 -m baliza --root example explain payments/checkout.py
python3 -m baliza --version
```

In a test repository with a manifest and at least one commit, run:

```text
python3 -m baliza --root /caminho/da/copia headers
python3 -m baliza --root /caminho/da/copia headers --write
python3 -m baliza --root /caminho/da/copia check --base HEAD
```

`headers` without `--write` only identifies outdated maps. `check` is read-only. In CI, use the same check with `--base` pointing to the target branch SHA and run behavioral tests too. JSON is the default output and `--json` is also accepted. The report includes the version and SHA-256 of the manifest read. Review manifest changes. Exit codes are 0 for success, 1 for a violation, and 2 for an environment or configuration error.

## Import check scope

- Resolves native relative imports and recognized forms of `importlib.import_module` and `__import__` without running the project. An unproven name or destination in a recognized form requires a static import. Direct port attribute access and simple aliases are also checked.
- For some native loaders, checks literal paths from the project root or based on `Path(__file__).parent`. A path that escapes, traverses a link, or loads a file from another module fails. The corresponding named public import passes. Run the example from the checkout root without depending on a variable CWD for module loading.
- A module entry may re-export a normal public operation from its implementation. A direct alias of a deliberately private symbol does not become a contract through renaming. Expose a genuine domain operation.
- This is not a sandbox. It does not instrument I/O or analyze arbitrary expression execution, metaprogramming, unrecognized import mechanisms, or complex alias flows. Path policy was tested with symlinks on Linux. Windows junctions and case behavior have not been validated natively.

## Agents and evidence

`adapters/codex.sample.json` is a **disabled example**. Replace the absolute paths, copy it only to the disposable copy, and use Codex hook approval. The [documented Stop event](https://learn.chatgpt.com/docs/hooks#stop) requests one correction round. It does not undo writes and is not a security barrier. CI blocks delivery. The hook does not read prompts, history, or transcripts and is limited to the specified checkout.

The suite runs the real checker against temporary Git and the adapter through stdin. The control and checker arms receive the same diff. The checkout function passes tests in both, but only the latter identifies the checkout's access to a private interface. This isolates the gate's effect and **does not yet measure** agent quality. For an agent benchmark, use the same task, version, model, external instructions, and clean copies. Compare baseline, baseline plus guide, and guide plus gate, or the latter two. Freeze the manifest hash and criteria beforehand, run the same final tests in every arm, and measure time to verified acceptance. Separate sensitive reads, out-of-boundary mutations, and ordinary reads using only synthetic decoys and external measurement. Record trust friction separately from agent failures. Do not claim Harness or OpenCode support without confirming the version and actual event.

## Installation for a first test

On Windows, follow [WINDOWS.md](WINDOWS.md). On any platform with Python and Git, `python -m baliza demo` prepares an independent copy and prints its path. For another **disposable clone** with a manifest and a commit, run:

```text
python -m baliza --root PATH install --dry-run
python -m baliza --root PATH install --apply
python -m baliza --root PATH doctor
python -m baliza --root PATH uninstall --dry-run
```

The Codex installer merges compatible local groups and records the previous configuration. It does not duplicate groups, replace an existing skill, or touch the global profile. Removal restores an intact prior configuration or removes only managed groups when others were added. A changed managed file stops the operation for review. Use `uninstall --apply` to perform removal. This pilot installation fixes the current commit as the baseline even if the AI commits later. For agent comparisons, use initially clean clones without concurrent edits. The baseline does not yet distinguish inherited findings in a dirty tree.

The skill provides guidance before editing. SessionStart gives brief context. PostToolUse reviews edits and terminal activity through documented tools and returns feedback only. Stop can request a correction attempt. None prevents or undoes a completed write. Keep tests and `check --json` in CI. See the [Codex hooks documentation](https://learn.chatgpt.com/docs/hooks).

### Optional local bundles for other runtimes

`bundle --agent harness --output NEW_FOLDER` and `bundle --agent opencode --output NEW_FOLDER` package the same CLI with an isolated adapter and a skill. Supply `--root PROJETO_DE_TESTE` before `bundle`. The output folder is outside the checkout. Both remain **inactive**. Generation does not change profiles or install npm packages. Generate them on the test computer because they store the project and Python paths.

- **Harness** uses the same distribution structure as Retoma, starts disabled, and only considers the prepared folder. In a disposable profile, load the folder with **Plugins → Add plugin**, review the local code, and enable `baliza-harness` only in that profile. The adapter uses the first main-conversation step for the integration choice and subsequent steps for warnings. The skill is included for reading. Automatic discovery in the Harness bundle has not been verified.
- **OpenCode 1** uses experimental message and system events for the integration choice and `tool.execute.after` for searches, reads, edits, and terminal use. In a disposable checkout, load the module using the installed version's local plugin mechanism. For local-file discovery in OpenCode 1, keep the generated bundle outside the checkout, create `.opencode/plugin/baliza.mjs` re-exporting `Baliza` from the bundle's absolute `file:///…/index.mjs` URI, and install the skill separately at `.opencode/skills/baliza/SKILL.md`. Do not use it with OpenCode 2, whose plugin contracts differ. See the [OpenCode migration documentation](https://opencode.ai/docs/build/plugins/migrate-v1/).

**How the warning works.** Adapters observe `glob`, `grep`, and `read`. Two repetitions after the first occurrence are sufficient. This covers three identical attempts and the alternating sequence A, B, A, B. If every query differs, the warning appears on the sixth consecutive unsuccessful attempt. A useful result, another tool, or the end of the client-observed turn resets the count. The detector keeps only counters and query hashes in memory per session. Empty searches do not trigger the Python checker.

Harness also recognizes error codes for a missing file and a path that is not a regular file. OpenCode recognizes an empty-folder listing. Failed reads that do not emit `tool.execute.after` are invisible to the adapter. Waiting before the first tool is outside both adapters' scope. The [trials](RESULTS.md) used real clients with a locally simulated provider.

Bundles created with `bundle` are independent copies. When updating the CLI, generate a new bundle and point the client to it. Updating with `install --user` preserves global registrations and updates the shared runtime.


## Check and session results

`check` distinguishes `aprovado`, `violacao`, and `sem_fronteiras` (zero or one declared module). Operational errors indicate `nao_verificado`. The standard exit code remains compatible: 0 when applicable rules have no error, 1 for blocking findings, and 2 for a check failure. Use `check --require-boundaries` if the project requires at least two modules. This result does not run or replace functional tests.

When Codex calls the `Stop` hook, Baliza saves the **last two** local results in `.baliza/last-stop.json`, with status, duration, reason, and finding count. It does not record prompts, tool output, paths, or session IDs. Add this file to the project's ignore rules. `doctor` shows the latest record and does not prove the hook is currently active. On the first call, an error or timeout blocks completion. On repeated calls, Baliza checks again and marks outstanding items without requesting another block, preventing Codex loops. A pending warning does not become approval. Use `check` in the terminal or CI.


An explicit library policy in the manifest can restrict a Python package import to selected modules. For example:

```json
{"libraries":[{"name":"sqlite3","allowed":["storage"],"reason":"acesso ao banco"}]}
```

Analysis checks static imports and dynamic imports whose destination the analyzer resolves, but does not prove the absence of SQL or data access. Python files outside the map are errors by default. With `"unmapped_files":"warn"`, the check lists those files in `coverage.unmapped_files` and records partial coverage without claiming full approval. Syntax errors and library violations still block.


### Test evidence at completion

In a trusted project, declare `"test_command":["python","-m","unittest","discover","-s","tests"]` in the manifest. This version accepts only that unittest discovery format with a project-relative folder and no shell command. Explicitly run `python -m baliza test --run` with Baliza on the import path. The CLI does not install dependencies. This operation executes test code. Use it only in an authorized project.

Stop does not run tests. It records architecture and functional evidence in separate fields, validating the current code fingerprint rather than file modification times. With a declared command, a failed, missing, or stale test blocks the first completion attempt. Without a declared command, it warns that tests were not verified. The second attempt still revalidates without restarting the agent indefinitely. The architecture check itself keeps its independent output. Use `check --test-status` to include test status without running tests.

Ignore `.baliza/index.sqlite*`, `.baliza/last-tests.json`, `.baliza/last-stop.json`, and `.baliza/last-feedback.json`. Local records are not signed proof and do not replace CI or isolation for untrusted code. In this version, validity covers selected traceable source files and the manifest rather than the entire environment.
