<a id="compatibilidade-da-baliza-133"></a>
# Baliza compatibility

<a id="integração-conduzida-pela-ia"></a>
## AI-led integration

On Windows, the [user installation](WINDOWS.md#ativação-global) registers the integration offer with detected clients, including Cursor and VS Code with Copilot. Registration requires neither a manifest nor an initial commit.

The [integration protocol](README.md#protocolo-de-integração-para-agentes) uses the same CLI in clients with terminal access. When the client integration is loaded, Codex and Claude Code use `SessionStart`, Harness uses `agent/pre-step`, and OpenCode 1 uses its experimental message and system events. The guidance asks the AI to offer integration on the first request when a choice is still pending. Clients opening the same root read the same local preference. In zCode, Kimi, and generic clients, the agent must load `BALIZA.md` to receive the initial instruction. The `consult.py` guide can query the preference and plan. The source CLI records the response and applies authorized changes.

| Operation | Scope |
| --- | --- |
| Map and size | All sources in the portable index. A warning starts at 700 lines and the limit is exceeded above 1,000. `--portable check --all` checks the set. During editing, existing debt remains silent if it does not grow. |
| In-file comments | Python, TypeScript, JavaScript, Go, and Rust in supported files. Automatic mode prioritizes module extensions, while explicit selection accepts other recognized formats such as TSX. The summary records an observed operation when available, falling back to definitions or exports. |
| Extraction | `.py`, `.ts`, `.js`, and `.mjs` files with a simple, independent function. Python subfolders must be packages. The `__module__` attribute changes. JS and TS require an `export function` with a simple arithmetic return. Generated direct re-exports preserve query links. |
| Automatic validation | `unittest` declared or detected in `tests` or `test`, `node:test` in JS and TS with a local loader when required, and the local TypeScript compiler for simple configurations. Node batches exceeding 128 tests or 8 KiB of arguments are excluded from selection. |

Size-based selection has a search budget and can leave cases for the agent to investigate with `impact`. A partial index prevents automatic extractions. Portable mode uses static references and does not prove function coverage, dynamic import resolution, or behavioral equivalence.

Automatic application can execute project code, including tests, with a 120-second limit per command. Discovery does not execute arbitrary `package.json` scripts. Write or validation failures trigger recovery of files managed by Baliza. External effects of a command, such as database changes, are outside that rollback. In case of a write conflict, preserve the record and inspect the files named in the error.

<a id="limites-de-estoque-em-python"></a>
## Python stock limits

Version 1.0.1 recognizes strict balance, quantity, and adjustment comparisons in conditions with exceptions, including some predicates with `or`. It looks for requests with literal data or simple bindings in the same test method. Dynamic data can be inconclusive. `mutate` also associates comparisons in Python `route` or `handle_api` dispatchers with literal `unittest` requests. `http_route` identifies the route and `http_suite` indicates a candidate suite when there is only one dispatcher, one suite, and two common routes. The link does not prove route coverage.

<a id="revisão-estrutural"></a>
## Structural review

| Evidence | Scope and limitations |
| --- | --- |
| Responsibilities by file | All indexed languages, based on observable declarations and calls. Includes evidence from consumers, tests, routes, contracts, and declared Python modules when available. |
| Duplicate lists and types | JS and TS with ordered literal lists, unions, and simple structures. Python with simple module-level lists, tuples, and `TypedDict`. |
| Derived types and repeated conversions | TS and JS return fields associated with a resolved call or equivalent transformations in `.map`. Two conversions remain available in the query. At three or more, a suggestion may appear during editing. |
| Duplicate preparation | Resolved calls in JS, TS, and Python, including across files. Compares the argument and recognized preparation steps. Distinguishes different conversions. Indirect hypotheses remain in the query. |
| Source for reuse | In `impact` and `review --file`, weighs exports, consumers, tests, and contracts. Discards ambiguous sources and those with detectable cycles or client/server dependency conflicts. |
| Complexity and cohesion | Estimates per function using the Python AST or compatible lexical analysis. Flags complexity from 12, depth from four, 12 local dependencies, or three independent groups. Detects cycles in the resolved graph. Files with compressed lines of code appear in the query. A Python function with estimated complexity of at least 35 and at least 61 lines can receive editing guidance when the problem is new or has worsened. |
| Small extractions | Below 700 lines, requires a concentration signal and a test reference to the candidate function, alongside language and independence restrictions. Application requires the authorized integration flow. |
| Separation of responsibilities | In JS and TS, an arithmetic comparison with a repeated literal limit between a screen and a shared function, or direct Prisma writes in a client. For Sema contracts, concentration of three or more task groups with distinct symbols. |
| LF and CRLF changes | Requires Git to record a rewrite of at least 90% of both versions, with at least 24 line breaks per version, 12 distinct content lines in common, and 70% similarity across meaningful lines. |

`review` queries the current tree. `review --changed` compares groups with the selected Git revision and also checks line endings. The comparison uses up to 256 paths in the diff of relevant sources and configuration, 2 MiB per historical file, and 32 MiB per batch. An incomplete comparison returns `partial`. Portable mode offers the review in `health` and includes strong warnings in the editing `check`. In Python contract mode, extra editing warnings require accepted integration and no other findings. The completion check retains the architecture and test-evidence rules.

Local duplication and comparison detectors in JS and TS use files of up to 262,144 characters. Duplication analysis considers up to 40,000 tokens per script file, 96 records per category, and eight related references per group. These heuristics miss cases even with `partial: false`. Matching names or expressions do not prove functional equivalence.

The [user integrations](WINDOWS.md#global-activation) can refresh an authorized map on completion. The `sync` CLI provides the same inspection for other clients. Rollback recognizes comments from preview 3. Older installations retain their own runtime until [updated locally](WINDOWS.md#atualizar-uma-instalação-local-anterior).

## Evidence for planning changes

| Signal | Supported evidence and limits |
| --- | --- |
| HTTP | Literal local paths from supported JS/TS `fetch` and Axios calls can resolve to a unique indexed route by method and path. Simple template parameters are candidates. Dynamic hosts, proxies, rewrites, ambiguous routes and mounting across files can prevent or invalidate a match. |
| Database | Literal SQL calls in Python and JS/TS and SQL sources can refer to a unique table or view declaration. Matching names do not establish a shared database connection. |
| Processes | Literal, root-relative Python or Node script arguments in supported child process calls are candidates. No program is started to resolve a link. |
| Contracts | Sema implementation references can use the declared language to distinguish same-named symbols. A reference requires a unique matching definition. |
| Task scope | `plan` matches project vocabulary and follows up to two hops through confident links and local imports and calls. The neighborhood is limited to 24 sources. Include source terms for requests written in another language. |
| Implicit rules | Fixed identifiers, first-item selection, one-row queries, uniqueness, partition checks and selected conditions are investigation prompts. A match does not establish a defect. Inspect the counterexample and verify behavior with tests. |
| Decision memory | Recognized Markdown records are read from `docs/decisions/` in the current project. Up to 256 records are examined. The agent supplies confirmed rationale. Missing, edited or ignored sources can leave earlier records unavailable or in need of review. |

Use `plan` or portable `impact` for file and line references on both sides of a connection. The generated map includes a sample of up to 12 component connections and a separate contract section. These links do not authorize automated moves or certify runtime behavior.

<a id="comparação-com-os-projetos-de-referência"></a>
## Comparison with reference projects

The language and client selection uses [Sema 5.0.2](https://github.com/gerlanss/Sema/tree/b7b98063416ff9967df55b0cb63143fe77f29193) and [Retoma](https://github.com/gerlanss/Retoma/tree/2232e403f79abf9a91a46902fb729b056e5b2061), consulted on GitHub. Baliza supports the same project families. Depth varies by language.

Sema distinguishes [generation and import](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/pacotes/cli/src/geracaoCore.ts#L83-L180), [analysis of existing code](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/pacotes/cli/src/drift.part13.ts#L133-L166), and [verification of generated tests](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/pacotes/cli/src/geracaoCore.ts#L736-L759). Java and Go illustrate the difference between the analyzed set and the eleven generation targets. Baliza does not generate applications or certify compliance with Sema's DSL.

Retoma tracks [Git state and commands supplied by the operator](https://github.com/gerlanss/Retoma/blob/2232e403f79abf9a91a46902fb729b056e5b2061/retoma.py#L95-L124) independently of language. Baliza's portable mode accepts an explicit command in projects with recognized inputs and keeps its own record. Snapshot inspection, task resumption, and Retoma's repetition detectors are outside this version.

<a id="linguagens-formatos-e-tecnologias"></a>
## Languages, formats, and technologies

| Family | Inputs | Scope in this version |
| --- | --- | --- |
| Python | `.py`, FastAPI, and Flask | Syntax trees, symbols, and route patterns in portable mode. Contracts, cycles, protections, queries, and test gaps in Python manifest mode. |
| TypeScript and JavaScript | TS, TSX, MTS, CTS, JS, JSX, MJS, and CJS | Declarations, functions, methods, components, calls, and simple local imports. Prefix aliases in `paths` from a standard root `tsconfig.json` or `jsconfig.json`. |
| Web applications | Next.js App and Pages Router, React, Vite, Angular, Vue, Nuxt, Svelte, and SvelteKit | Detection from configuration or source and recognizable routes. Parameters such as `[id]` appear as `{id}`. Server Actions appear as functions. |
| JS servers | Express, Fastify, Koa, NestJS, and Firebase | Package or import evidence and local route patterns when available. |
| Dart and Flutter | `.dart` and `pubspec.yaml` | Symbols and references, SDK, and route patterns. |
| C# and Java | `.cs`, `.csproj`, `.java`, Maven, and Gradle | Symbols and ASP.NET Core, Spring Boot, and Spring Web patterns. |
| Go, Rust, and PHP | `.go`, `.rs`, `.php` | Symbols, library signals, and local routes including net/http, Gin, Axum, and Laravel. |
| C++ and Lua | `.cpp`, `.cc`, `.cxx`, `.hpp`, `.h`, and `.lua` | Declarations and references. Analysis does not expand macros or execute scripts. |
| HTML and CSS | `.html`, `.css`, Vue and Svelte markup | IDs, selectors, components, and recognizable script blocks. |
| Data | `.prisma`, `.sql`, `.psql`, and `.ddl` | Models, tables, and provider when declared. No database connection. |

Detection is local. `scan --json` shows the file, line, and reason for each technology. The [language test matrix](tests/test_languages.py) and [framework and route tests](tests/test_frameworks.py) use small, isolated sources. Next.js, React, TypeScript, Prisma, SQLite, and Tailwind were exercised on DeckFlow. Complete projects were not compiled for every other technology.

Outside Python, analysis is lexical. Call resolution uses scope and simple imports in the JS family. In other languages, a reference to another file of the same language can be inferred from a unique name. Overloading, dependency injection, complex re-exports, routes mounted in another file, dynamic code, and projects with multiple configuration files can cause omissions or coincidental matches. In `.sema` files, Baliza can point to a task associated with a unique implementation symbol. Sema remains responsible for validating the contract.

<a id="clientes-de-ia"></a>
## AI clients

Sema offers [four execution integrations](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/pacotes/cli/src/agentGuard/install.ts#L50-L53) and documents [clients that read Markdown instructions](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/README.md#L240-L251). Retoma also includes a [Harness adapter](https://github.com/gerlanss/Retoma/tree/2232e403f79abf9a91a46902fb729b056e5b2061/integrations/harness).

| Client | Baliza local entry point | Validation performed |
| --- | --- | --- |
| Codex | `--portable install --dry-run`, followed by `--portable install --apply` after review | Reversible local installation, with simulated session, edit, and completion events. |
| Claude Code | `--portable bundle --agent claude --output NEW_FOLDER` | Example configuration with `SessionStart` and `PostToolUse` for `Edit` and `Write`. [Test events](tests/test_claude.py) follow the [documented format](https://code.claude.com/docs/en/hooks#posttooluse-decision-control). |
| OpenCode 1 | `--portable bundle --agent opencode --output NEW_FOLDER` | Offer and answer through text or `question`, repeated-search warning, rejection of repeated listings, and review after editing or terminal use. The OpenCode 2 API requires another integration. |
| DeepSeek Harness | `--portable bundle --agent harness --output NEW_FOLDER` | Offer, direct answer even after resuming a session, repeated-search warning, turn pause for repeated listings, and review on the next step. |
| zCode, Kimi, and other terminal clients | `--portable bundle --agent zcode`, `kimi`, or `generic` with `--output NEW_FOLDER` | `BALIZA.md` guide and `consult.py` launcher for manual queries. No automatic activation. |

Optional local bundles are generated in a new folder outside the evaluated project and reference its original root. In Claude Code, review the bundle's `settings.local.json` group before merging it into the client's local settings. Preserve the bundle path. None of these commands grants trust or changes global profiles. Delivery of the initial guidance and repeated-search warning was verified in native OpenCode 1 and DeepSeek Harness with a simulated local provider. The warning depends on tool results and does not detect waiting for the model before the first call.

<a id="consultas-e-evidência"></a>
## Queries and evidence

```powershell
python -B -m baliza --root PROJECT scan --json
python -B -m baliza --root PROJECT explain src/lib/payment-settlement.ts --symbol settlePayments
python -B -m baliza --root PROJECT impact src/lib/payment-settlement.ts --symbol settlePayments --full
python -B -m baliza --root PROJECT --portable check --all --format text
python -B -m baliza --root PROJECT --portable health --changed
```

Default mode still requires the manifest for Python checks. `--portable` enables cross-language reading and also supports mixed projects. `check` compares against the Git base and can flag an unresolved local import. The `sem_fronteiras` result indicates the limits of analysis. `--require-boundaries` fails in this mode. `--portable health --tests` shows static scenarios. Comparison with similar operations in `health --tests` remains in contract mode. A folder without Git supports `scan`, `scenarios`, code queries, and `check --all`.

`scenarios` looks for function calls with recognizable conditions in Python and JS/TS. It supports simple parameter, alias, and table-driven cases. In JS/TS it also looks for sums of complementary groups rounded to cents. Dynamic or ambiguous examples can be inconclusive. One hypothesis in two functions counts twice. At completion, only new high-confidence cases with passing tests can produce a suggestion.

`mutate` uses a Git base. It plans changes to comparisons in modified Python, JS, or TS functions. With `--run`, it uses tests associated through a direct call or a caller, using `unittest`, `pytest`, or `node:test` and local `tsx` when necessary. The trial installs no packages and limits the copy to 30,000 files and 128 MiB. Links, nested dependencies, dynamic imports, plugins, configuration, and external data can prevent execution. Use it only with trusted code.

For a trusted project, the operator can run an explicit argument list. The hook never runs this command on its own.

```powershell
python -B -m baliza --root PROJECT --portable test --run -- node --import tsx --test tests/payment-settlement.test.ts
python -B -m baliza --root PROJECT --portable check --all --test-status
```

`command` records the process, including a type check. `tests` records only execution established from the command and a recognized summary with compatible counts and outcome. Baliza distinguishes `unittest`, pytest, `node:test`, tsx, Jest, Vitest, PHPUnit, Go, Cargo, .NET, Maven, and Gradle. Versions, locations, custom formats, indirect launchers, or truncated summaries can leave execution unverified. Automatic discovery in `integrate` has the narrower scope described in the first table.

`--reuse` requires current approval and the same command. Evidence is bound to the root, platform, Python and Baliza versions, inventoried inputs, and selected execution environment variables. The record retains hashes, time, duration, counts, and outcome. Installed dependencies, other environment variables, database contents, and ignored files may change without invalidating the evidence. The receipt is local and does not authenticate the process or prove complete coverage.

The index is disposable. Ignore `.baliza/index.sqlite*`, `.baliza/portable-command.json`, `.baliza/portable-command.lock`, and `.baliza/dismissed.json` in the project's Git configuration. The scanner excludes links, environment files, and known tool, dependency, and generated-output directories. It accepts up to 30,000 entries, 2 MiB per file, and 128 MiB total. The `skipped` field indicates sources that exceed limits, are unreadable, or are incompatible with UTF-8. Treat the index as private code.
