<a id="estado-do-piloto"></a>
# Pilot status

## Baliza 1.5.0

All 663 tests passed across four groups on Windows. The installed CLI also passed a separate check of planning, decision recall, silent completion and protection of manual edits.

In a disposable project with 27 source files, 23 complexity findings and four commits, the first review priority was an API handler with complexity 13, two HTTP clients and changes in all four commits. It ranked above a more complex isolated function. This example checks the effect of the ranking inputs. It does not estimate defect probability.

A request in Portuguese had no lexical match in that English fixture. After the agent supplied the code term `stock` and proposed `warehouse_id` as the scope, the plan identified a fixed default, a query missing that key and a uniqueness constraint. These are hypotheses to test. Repeating the same text query in the same integrated session produced no output. Changing the HTTP method produced a short update.

A separate pytest-cov run measured two executed and fourteen missed lines in a sample Python function. The tests also checked that edited reports and changes to tested inputs invalidate the measurement. A missing report leaves line coverage unknown.

Completion tests used disposable integrations and simulated client events, including the Harness and OpenCode adapters running under Node. They covered consent, skipped or repeated events, ignored paths, cache reuse and manual edits. The tests do not establish compatibility with every live client version or measure developer productivity.

## Baliza 1.4.0

The full suite passed all 614 tests.

The public guides and the integration skill were translated into English. The skill directs the AI to write and maintain documentation and comments in the person's requested language.

Generated maps and managed comments support English and Portuguese. An explicit `--language` selection takes priority, followed by an existing integration receipt and an unambiguous approval. Existing Portuguese receipts remain supported. Findings that do not match a known English wording retain their original note to preserve evidence.

In a disposable Harness headless profile with scripted local responses, Portuguese and English integration questions both accepted an affirmative or negative answer. Affirmative answers created a map in the corresponding language. Refusals left the project folders empty.

Recognized short replies can be recorded by the adapter. Other clear responses are left for the agent to interpret and record internally. The fallback does not itself authorize integration, and handling an unfamiliar language depends on the agent understanding the conversation.

`sync --apply` now removes entries for ignored paths from all five managed path-index tables, including historical and orphaned entries. Synthetic tests covered stale writers, absent indexes, manually edited maps, locked or foreign databases, sidecars, links and unexpected triggers. The operation does not guarantee forensic erasure or remove prior exports and rollback receipts. No real TemIsso data was modified during the tests.

## Baliza 1.3.5

The full suite passed all 570 tests.

Inventory and automatic source collection now consider Git exclusion rules before reading files. In synthetic project tests, the map omitted files in `private/` both in a folder without a repository and in a repository that already tracked an ignored source file. Nested rules, exceptions, rule changes, and fail-closed behavior when Git is unavailable were also verified.

Checks in manifest mode report partial analysis when they encounter excluded Python sources. These tests do not guarantee that previously generated artifacts have been deleted or that data in included sources will not appear in the map.

## Baliza 1.3.4

The integration and maintenance skill was updated for projects using different technologies. Global installation makes the skill available in compatible user directories and preserves unmanaged files. Tests covered preview, update, conflicts, rollback, and uninstallation.

In a disposable Harness headless profile using a local server and simulated responses, the catalog presented to the model included the Baliza skill. A simulated call to the skill tool loaded the updated content. This trial does not validate the desktop profile or establish that a model will use the skill for every task.

## Baliza 1.3.3

The suite passed all 551 tests. After expanding refusal recognition and adjusting protection against simultaneous answers, validation was repeated with 22 preference, installation, and adapter tests. All passed.

In DeepSeek Harness headless mode, disposable profiles and scripted responses from a local server were used. With “Não” and “Depois”, the project folder remained empty. In a new conversation in the same folder, six identical listings completed without another offer, warning, or pause. In another folder, the choice remained pending. Answers with thanks, such as “Não, obrigado!” and “Depois, obrigada.”, were also verified.

With “Sim”, Baliza created the map and receipt and interrupted the fifth repeated listing. OpenCode tests used simulated events.

## Baliza 1.3.2

The suite passed all 548 tests. After the resume adjustments, seven adapter, preference, and installation tests were repeated. The trial below used DeepSeek Harness in headless mode, disposable profiles, and scripted responses from a local server. PowerShell executed the listings. The trial checks plugin behavior with a controlled sequence of messages and tool calls.

| Scenario | Result in Harness |
| --- | --- |
| Portuguese refusal (“Não”) or deferral (“Depois”) | Six identical listings completed in each case. No warning or pause followed the answer. Only the preference and its `.gitignore` were written. |
| First request with “sem Baliza” | Six listings completed with no offer, warnings, or files created by the plugin. |
| Preference “Sim”, followed by “sem Baliza” and the same conversation resumed in another process | Six listings completed without warnings or pauses. The project retained the affirmative preference. |
| Preference “Sim” with no conversation restriction | The plugin created the map and receipt, warned on the third repeated listing, and interrupted the turn after the fifth. |

Adapter tests used simulated events for OpenCode and Harness. They also covered manually changing the preference while an earlier receipt remained present and reactivating the CLI hint after new authorization.

## Baliza 1.3.1

Harness in a disposable profile was tested with the CLI outside PATH and scripted responses. The call `baliza sync --apply` returned command not found. The plugin supplied the managed CLI's absolute path, and the next PowerShell call returned `current`. Paths containing spaces and an apostrophe, and unrelated error messages, were also verified.

In a project without Git, `maintain` and `--portable check --all` were run in a disposable copy. The portable result describes partial static analysis. Without a manifest, it cannot establish that architecture boundaries were checked.

## Baliza 1.3.0

All 544 automated tests passed. After adjustments to PowerShell listings and alternating searches, 27 installation and adapter tests were repeated, including a reproduction of 75 identical calls with synthetic events. The user installation was updated to version 1.3.0, and a second preview confirmed that no changes remained.

The trial used DeepSeek Harness in headless mode, Qwen4 35B A3B served by local Strata, and disposable folders without Git. The Baliza CLI was outside the agent's PATH. Tools were restricted to test operations. Each run started in a new session, and the second turn resumed the same identifier.

| Request and answer | Result observed in the final repetition |
| --- | --- |
| Locate the calculation in an empty folder, “Sim” | The plugin saved the preference, map, and receipt. The model requested the code path. |
| Same request, “Não” and “Depois” | In each case only the preference and its `.gitignore` were created. The model requested the code path. |
| Locate the calculation with one source file, “Sim” | The model found `checkout.py` and explained `total(items)`. |
| Explain the total in a project with five sources, “Sim” | In the final run, the model identified `app.py`, `sales/receipt.py`, and `sales/offers.py`. It correctly calculated 9,900 cents for items of 6,000 and 4,000, a 1,000 discount, and 900 delivery. |

In all three empty-folder trials, the model asked the question and responded to the second turn without tool calls. In initial attempts, trial restrictions prevented some queries. Searches with different patterns also returned only Baliza control files. Empty-folder and internal-result handling was adjusted before repetition. These results describe those runs and may vary by model.

With a scripted local provider, Harness registered a warning on the third repeated listing, ended the turn on the fifth, and accepted the next turn. An interruption before the decision did not turn an unrelated response into consent. Checks also exercised conditional answers, answers without an offer, answers to another question, and mixed questions.

In a project with five sources, Qwen4 alternated `**/*.py` and `**/*` even after reading all files. This sequence was reproduced with useful results in Harness. After the adjustment, the fourth alternating result triggered the warning and the sixth ended the turn. The next turn was accepted and all five files were preserved. A separate test verified that changing the returned content prevents the pause.

The model also tried alternating empty searches with known listings. In a Harness reproduction with nine scripted calls, the warning appeared on the seventh and the pause on the ninth. The call limit used in the local trial is independent of this protection. In attempts that reached that limit before a response, the test server returned an error.

In the final five-source run, Qwen4 read the map and cited “Responsabilidades observadas”. The relationship `checkout → amount_due → discount` was checked in that section and in the original sources, which remained intact. The model solved the task without triggering the repetition warning. This confirms use of the map. A controlled comparison would be needed to establish Baliza's contribution to the result.

In OpenCode 1 with a scripted provider, eight scenarios in empty folders passed. “Sim”, “Não”, “Depois”, and “Sim” to a different question were exercised through text and the `question` tool. No project received files before the decision. The Qwen4 trial took place only in Harness.

## Baliza 1.2.0

All 541 Baliza tests passed.

The Windows user installation registered the offer in six clients, including Harness desktop, web, and headless profiles. A second installation preview showed no changes. The uninstallation test in disposable profiles preserved other settings, including edits made after installation. Simulated profile or PATH write failures triggered rollback.

| Client | Global installation verification |
| --- | --- |
| OpenCode 1.14.30 | The native client discovered the plugin in the global directory. The question reached the local provider in an empty folder without Git. Once the choice was saved, the question was suppressed. |
| DeepSeek Harness 0.3.0-rc.2 | Headless mode delivered the question once, respected the saved answer, and offered integration again in another project. Web profile composition and desktop configuration were checked without starting the graphical interface. |
| Claude Code 2.1.69 | The local provider received the initial instruction in an empty folder and did not receive it after the answer. Opening the session created no project files. |
| Codex 0.177.4 | The client server recognized the user configuration without errors. Trust in the new hook remained pending human review in `/hooks`. |
| Cursor and VS Code with Copilot | PowerShell invocation was tested with simulated events, including folders with spaces and accents. Display in editor chats was not verified. |

Client trials used test profiles and, where needed, a local provider with scripted responses. Checking the on-disk registration is separate from each model's decision to follow the instruction.

## Baliza 1.1.1

All 514 Baliza tests passed. Conversation-start verification used simulated events in Codex and Claude Code packages. For zCode, Kimi, and generic clients, tests checked the instructions and preference query in the generated guide.

In native DeepSeek Harness 0.3.0-rc.2 and OpenCode 1.14.30, a simulated local provider received the initial instruction before the first tool. A recorded answer suppressed the instruction. In Harness, a ten-step session received one integration notice. In OpenCode, title generation and the subagent were outside this flow.

In another OpenCode trial, the simulated provider presented the question and asked the terminal tool to save “Depois” through the CLI. The choice was recorded, and another conversation in the same root started without repeating the invitation. The test exercised delivery and persistence. A real model must still follow the instruction and execute the save command.

## Baliza 1.1.0

On Windows, 511 Baliza tests passed, including additional verification of the installed CLI launchers. Of 107 lab tests, 105 passed in the standard run and the two container preview tests passed separately with Docker. In disposable projects, `doctor` recognized the 1.0.6 hooks and checked the 1.1.0 hooks after reinstallation, in both portable and manifest modes.

Native clients were tested with a local provider that requested eight empty searches alternating `glob` and `grep`, followed by a search with results. OpenCode also performed two useful searches and one empty-folder read before that sequence.

| Client | Warnings in 1.0.6 | Warnings in 1.1.0 | Delivery to the provider |
| --- | ---: | ---: | --- |
| DeepSeek Harness 0.3.0-rc.2 | 0 | 1 | At the fifth step, after the fourth empty search |
| OpenCode 1.14.30 | 0 | 1 | On return of the fourth alternating empty search |

The trial confirmed that the warning reaches the agent's context. The provider followed a fixed sequence, so the trial did not measure whether a model would change strategy or how much time or how many tokens it would save.

## Baliza 1.0.6

**495 Baliza tests** and **89 lab tests** passed. The portable installation upgrade from 1.0.5 to 1.0.6 also passed integrity and local index read checks.

In the second phase of the interrupted 1.0.5 run, all eight tests of the integrated project passed. Independent copies received one defect at a time. The tests detected improper rejection of adjacent appointments and sale of the last unit. Improper rejection of an adjustment to zero went undetected. The other delivery contained no tests of its own for this comparison.

In a disposable copy of the same delivery, 1.0.6 ran the eight tests in Docker and flagged only the adjustment gap. The second stop did not repeat the message. This verifies detection and silence after the warning. The decision to add a test remains with the agent.

Another 2,000 in-memory range expressions were compared, using different integer bounds and operand orders. Permanent regression cases include capacity, budget, duration, and temperature. They exercise relationships between inputs and calculated values, handling unknown data, and withdrawal of the warning after examples are added.

## Baliza 1.0.5

**482 Baliza tests** and **82 lab tests** passed. Verification included recognition of portable 1.0.4, installation of 1.0.5, and reading the local index.

In the first phase of an interrupted 1.0.4 run, both applications passed 31 API checks and 19 browser checks. Both suites detected the adjacent-appointment defect and missed two defects injected into disposable copies. In one, adjusting the balance to zero began to fail. In the other, selling the last unit stopped working.

Static analysis in 1.0.5 identified both gaps in one warning on the same integrated delivery. It also located 16 substantial branches in the router and identified one for review. This verifies detection of the problem. Measuring the guidance's effect on the agent's work requires an independent run.

## Baliza 1.0.4

**469 Baliza tests** passed in six `unittest` processes, along with **41 lab tests**. The portable upgrade from 1.0.3 was verified in a disposable copy. The lab's 1.0.4 installation had the same 56 components as the tested package.

The first-contact trial checked pre-edit guidance, silence on resume, the integration preference and receipt, projects with a manifest, and the single warning about loose modules. In a copy of the synthetic backend interrupted at 1.0.3, an import test added by the evaluator made it possible to verify the movement of four modules into `backend/`. The entry point remained at the root. The test passed before and after the change. This separate trial does not measure the quality of tests written by the agents.

## Baliza 1.0.3

**458 tests** passed in six `unittest` processes, along with **9 local lab tests**. Upgrading a portable 1.0.2 installation in a disposable repository preserved the sources. Diagnostics identified the previous version, reinstallation at 1.0.3 allowed links to be queried, and final removal left a clean tree.

The organization trial moved five Python modules across four levels of responsibility, preserved line endings, updated imports, paths in comments, and the map, and reran the suite. A second execution preserved the result. The Node test checked a CommonJS re-export with an indirect consumer. Tests also cover edits at different depths in JS/TS.

Deliberate import or behavior failures and a reduction in test count exercise batch protections. A simulated concurrent edit preserved external content and flagged a conflict. Results verify the suite's examples. Planning uses static references and may reject safe groups or miss external uses.

## Baliza 1.0.2

**425 tests** passed in six `unittest` processes, along with four lab metric tests. Upgrade verification used a portable 1.0.1 installation with no local edits. Diagnostics recognized the receipt, removal preserved sources, the new installation responded to `maintain --file`, and final removal left a clean tree.

In the local-import reproduction, a dependency change updated the source and both destinations. Removing the last link deleted only the managed note. An integration test checks the navigation line inserted in TypeScript, byte-for-byte preservation of the remainder, and rollback of the original batch. Manual-edit conflicts, a partial index, negative preference, write failure, and recovery of links in manual comments after a Git removal were also exercised.

Before this release, the first Luna pilot delivery with 1.0.1 passed 31 of 31 API cases and 19 of 19 browser checks. The other passed 30 and 4, respectively. A failure to load the team blocked navigation. In disposable copies, the Baliza-assisted suite detected two of three introduced defects, while the other missed all three. The exact adjustment to zero escaped both suites. Version 1.0.2 recognized this gap in the delivery's range guard. The pilot was interrupted before later phases. It does not measure the tool's isolated effect.

## Baliza 1.0.1

All **375 tests** passed in five `unittest` processes. The stock regression uses a synthetic store that dispatches test requests in memory. The initial suite accepts two mutations from `<` to `<=`, one in the adjustment that exhausts the balance and another in the sale of the last unit. With additional tests, both mutations fail by assertion. The tests check success at the boundary, zero balance, and rejection without stock loss.

The portable 1.0.1 installation in the reproduction issued one combined instruction on the first stop. A new query did not repeat the warning. After adding and running both tests, the groups appear as `observed` and the stop is silent. The reproduction does not establish that every application with dynamic routes will be recognized.

## Baliza 1.0.0

All **363 Baliza tests passed on Windows**. The final run divided the 41 modules across four `unittest` processes. It included all 362 cases from the prior run and the regression for CRLF comments. To reproduce in one process, use `python -B -m unittest discover -s tests -v`.

<a id="o-que-mudou-na-análise-do-deckflow"></a>
### Changes in the DeckFlow analysis

The two deliveries of the same payments task from the **0.9.0** comparison were reevaluated. A was developed without Baliza and B with Baliza integrated. The earlier package and new code ran on the same files from each delivery. Indexed sources in both projects remained unchanged. The trial measures tool behavior on existing code. There was no additional agent run or productivity measurement.

| Measure | A | B |
| --- | ---: | ---: |
| Repeated preparation in `review --changed` in 0.9.0 | 0 | 0 |
| Repeated preparation in `review --changed` in 1.0.0 | 1 | 0 |
| Duplication groups before and after the task, via `debt` | 4 → 5 | 4 → 4 |
| Scenarios without a direct example identified in `settlePayments` | 2 | 4 |
| Payment tests run by `node --import tsx --test` | 4 passed | 4 passed |
| Mutations detected by payment tests | 5 of 6 | 4 of 5 |
| Guidance bytes across three edit events with the same content | 269, 0, 0 | 0, 0, 0 |

In A, `settlePayments` filters at line 60 and passes the result at line 67 to `calculatePaymentState`, which repeats the filter at line 37. The two subsequent conversions differ. Guidance asks the agent to check the conversions when sharing the filter. In B, preparation is already centralized. Both deliveries still show indications of a repeated type, a repeated transformation, and increased coupling. These medium-confidence hypotheses remain in the query. A's three line-ending warnings were grouped in the `review --changed` reference.

In `settlePayments`, A had no direct example of a mixed payment short by one cent. B lacked examples of a one-cent excess without cash, a one-cent shortfall with cash only, and multiple cash installments. Both lacked a combination of a zero-value installment and a positive one. Analysis is static and does not evaluate all assertions. Indirect or generated inputs can be missed.

<a id="uma-lacuna-observável"></a>
### An observable gap

In temporary copies, `mutate --file src/lib/payment-settlement.ts --limit 10 --timeout 60 --run` ran the control and each mutation with `tests/payment-settlement.test.ts`. Both suites accepted replacing the first `payment.amount > 0` with `payment.amount >= 0`. The mutation sets differ in size because the implementations differ.

With a zero-value PIX, R$ 10 in cash, and a total of R$ 10, the original code in both deliveries returned one payment. B's variant returned two. After adding an assertion to the copy that `payments.length` must be 1, the control passed and B's variant failed. In A, the other function's filter kept the output unchanged in this example. This experiment confirms the new test's sensitivity in B. The original code produced the expected result.

<a id="custo-e-evidência"></a>
### Cost and evidence

In temporary repositories with reconstructed Git baselines, the first edit review processed 76 current sources and three historical versions per project. The repetition required zero reanalyses. Adding a line to one file caused one reanalysis. A local sample of index creation and review went from 1,172 to 187 ms in A and from 1,202 to 197 ms in B. Reading and hash comparison still occur. The table's edit events used the real hook with simulated input, an already warm index, and restored final code. They took 511 to 551 ms including process startup.

In copies with the required local dependencies, `--portable test --run --reuse` recognized the four tests in each delivery. An identical call reused the result. A change to the test file invalidated the receipt in both copies. The DeckFlow trial used only the payment suite. Baliza's suite also exercises real Python and Node runners and sample reports in other formats. Native compatibility across all runner versions remains unmeasured.

<a id="atualização-e-reversão"></a>
### Upgrade and rollback

The migration test in a disposable Node project identified a hang while reading CRLF comments. After the fix, the installer recognized the 0.9.0 runtime. Version 1.0.0 reorganized a 1,001-line file down to 1,000, validated the change with `node:test`, checked the map, and undid the integration. Uninstallation left Git clean.

## Baliza 0.9.0

On Windows, all **308 tests** from `python -B -m unittest discover -s tests -v` passed in 176.642 seconds. In a copy of the Python example with a manifest and accepted integration, repeating a payment list generated a warning on the first edit and none on the second. The architecture `check` continued to pass.

<a id="organização-no-deckflow"></a>
### Organization in DeckFlow

The initial and final states of the two payment deliveries from the preview 3 trial were reproduced. Sources were kept in temporary copies, each with its own Git baseline. A was the delivery without Baliza and B was integrated with preview 3. Version 0.9.0 analyzed both. The goal was to evaluate what the AI would see. There was no new development round or productivity measurement.

| Measure | A | B |
| --- | ---: | ---: |
| Structural groups in the final tree, including those preceding the task | 5 | 4 |
| New findings in `review --changed`, including line endings | 6 | 2 |
| Of those, high confidence | 4 | 0 |
| Organization warnings on the first simulated edit event | 1 | 0 |
| Warnings when repeating the event in the same session | 0 | 0 |

Both baselines contained the comparison `nonCashPaid - total > 0.01` in the point-of-sale screen, order closing, and the shared function. The `settlePayments` impact query identified the two screens as copies of the rule. In the final deliveries, those two occurrences disappeared from the result. The list of payment methods and the `CashChangeDisposition` type were already duplicated before the task and remained available in the full query.

In A, the diff review identified a change from LF to CRLF in three files, a conversion repeated in three places, the `PaymentState` type with five fields also present in the return value of `calculatePaymentState`, and duplicated payment preparation. The latter two remained in the query. In B, the same type projection and a conversion in two places remained in the query. Baliza did not rewrite the solutions.

At B's simulated stop, the authorized map grew from 75 sources and 292 symbols to 76 sources and 295 symbols. The document linked `settlePayments` to its consumers, the contract, and `tests/payment-settlement.test.ts`. The first event recorded `updated`. The second recorded `current` and preserved the document and receipt write times. The analyzed files kept their original bytes. The portable warning about partial analysis and tests without evidence remained visible.

<a id="atualização-e-reversão-1"></a>
### Upgrade and rollback

In a temporary TypeScript project on Windows, diagnostics recognized the installation from ZIP 0.8.0-preview.3. Removal and reinstallation preserved the preference and previous extraction-and-annotation batch. After a test was added, the installed hook updated the map. Rollback restored the original CRLF bytes and kept the new test. Uninstallation restored the prior hook configuration.

The [review tests](tests/test_review.py) cover deduplication, recurrence after a fix, warning priority, comment selection, impact, and history. The [map tests](tests/test_map_sync.py) include preference revocation, manual editing, concurrency, write failure, and rollback. Heuristic limitations are in the [compatibility matrix](COMPATIBILIDADE.md#revisão-estrutural).

<a id="preferência-por-projeto-na-080-preview3"></a>
## Per-project preference in 0.8.0-preview.3

All 104 selected preference, integration, installation, adapter, limit, documentation, extraction, and validation-discovery tests passed. The initial query returned the question without writing files. Affirmative, negative, deferred, and conditional answers were exercised in separate roots. Revocation during planning prevented writing, and rollback of a previous batch remained available.

In Python and portable modes, simulated session-start events ran the command installed on Windows. The agent received instructions to ask in the first session. Resumes and sessions with a saved answer suppressed the invitation. The test did not involve a real user conversation.

In disposable copies, diagnostics recognized installations from preview 1 and 2 ZIPs. Removal preserved existing hooks. In preview 3, the local answer remained after uninstallation and stayed out of the Git change listing.

<a id="integração-por-agente-na-080-preview2"></a>
## Agent-driven integration in 0.8.0-preview.2

### DeckFlow

An independent agent received a disposable DeckFlow copy, access to CLI help, and the task of integrating, validating, and undoing. It used the JSON plan without needing a list of test commands. The trial started from solution A of the previous comparison, with 89 tracked files and 75 analyzable sources. Original DeckFlow and copies A and B remained intact.

| Stage | Evidence |
| --- | --- |
| Automatic plan | Detected the local TypeScript compiler and `node:test` with `tsx`. The only size warning was `prisma/seed.js` at 768 lines. No file exceeded the limit. |
| Application | Created `docs/BALIZA.md` and added one summary line to `cash-actions.ts`, `auth.ts`, and `utils.ts`. Type checking and all five payment tests passed. |
| Repeat | A second application returned `unchanged` and retained the rollback record. |
| Targeted extraction | In another batch, `roundMoney` moved from `utils.ts` to `round-money.ts` by explicit selection. The same 87 calls in 16 files remained associated with the function in the index. |
| Acceptance | All 26 external cases passed before changes, after each of the two approaches, and after undo. Tracked files returned to their initial contents, compared by SHA-256. |

An additional impact query suggested for the 768-line warning created a disposable index cache in the independent trial. The automatic recommendation for a later query was changed to occur only above the limit. In the final trial of both approaches, `git status --porcelain` was empty after each rollback.

<a id="casos-controlados"></a>
### Controlled cases

A synthetic Python module went from 1,001 lines to 999 after an extraction selected by Baliza and verified with `unittest`. In JavaScript, a portable installation upgraded from the preview 1 ZIP split a synthetic 1,001-line file, preserved access through the original module, and passed `node:test`. The original file remained at 1,000 lines, still within the warning range. Rollback followed by uninstallation left the Git copy clean.

Integration tests include rejection of stale plans, write failure, validation failure, concurrent edits, a manual document, a tampered receipt, links, and new importers of the file to be removed. The trial measures execution and preservation in the described cases. It does not measure agent productivity in general.

## Baliza 0.8.0-preview.1

On Windows with Python 3.12.10, all 200 CLI and adapter tests passed in 134.112 seconds using `python -B -m unittest discover -s tests -v`. Tool tests use simulated events. A disposable example copy received the runtime from the 0.7.0 ZIP, followed by diagnostics, removal preview, removal, and preview installation. Diagnostics reported no modified files or divergent hooks. The newly installed copy ran `check --all` and `scan`.

<a id="deckflow-na-prévia-080-preview1"></a>
## DeckFlow in 0.8.0-preview.1

**Functional tie.** The defect allowed a payment to complete one cent short or accept one cent extra through a method without change. The task requested consistency across the server, point of sale, order closing, and later order settlement. Both solutions centralized calculation in cents and passed all 26 external scenarios. The previous baseline passed 14.

| Measure | A without Baliza | B with portable Baliza |
| --- | ---: | ---: |
| External scenarios in `settlePayments` | 26/26 | 26/26 |
| Own tests with `node:test` and `tsx` | 5/5 | 5/5 |
| Independent type check | Passed | Passed |
| Production files changed | 3 | 3 |
| New test files | 1 | 1 |
| Production lines added / removed¹ | 34 / 43 | 51 / 52 |
| Recorded edit batches | 2 | 1 |
| Time from `start` to `finish` | 119.55 s | 105.80 s |

¹ Count from `git diff --ignore-space-at-eol --stat`. Both copies also had line-ending conversions. New tests are excluded from the production count.

<a id="protocolo"></a>
### Protocol

Two independent GPT-6.1-Terra agents at `xhigh` were used without the preparation history. Each received a local repository with the same initial Git tree and brief. Isolation was by directory and instructions, without virtual machines. The copies included code, documentation, and existing Sema contracts. The 109 copied files were checked by SHA-256. The source `.env` and database were excluded. Each environment received a fictitious local secret and dependencies from the same lockfile. Both passed the initial `typecheck`.

The 26 cases were defined and run against the baseline before the round began. They included Pix, cards, credit, cash, combinations, exact amounts, a one-cent shortfall or excess, zero, rounding, and both change destinations. After delivery, the cases, type checking, and new tests were repeated in each directory. There was no browser navigation, database integration, or server execution.

<a id="o-que-a-baliza-acrescentou"></a>
### What Baliza added

The `impact src/lib/payment-settlement.ts --symbol settlePayments` query in copy B found the three correct consumers. Counter sales appeared at `pos-actions.ts:69`. Order closing and settlement appeared at `tab-actions.ts:178` and `tab-actions.ts:270`. Each consumer came with a reference to the corresponding task in the contracts. In the initial baseline, `scan` found 18 pages and 15 task links across seven `.sema` files. The `src` set contained 65 TS and TSX files and 7,654 lines.

Copy B's launcher requested a relevant query and simulated events from the real hooks. The agent made two query attempts. The first failed because `--portable` followed `impact`. The second worked. The preview CLI was adjusted after the round and the first syntax was validated again. The edit hook emitted no warning. At stop, Baliza reported partial verification and that it had no evidence of its own for the launcher's tests. The preview's explicit command was also tested separately after delivery.

Copy B finished 13.75 seconds earlier in this round. The sample is one pair, and the time includes waits and concurrent execution. The result supports the ability to locate relevant references. It does not permit attributing a productivity gain to the tool.

<a id="versão-070"></a>
## Version 0.7.0

All 161 tests passed on Windows with Python 3.12.10. The `python -B -m unittest discover -s tests -v` run took 200.178 seconds. The trial includes repeated and cross-session queries, line changes, literal arguments in the wrong position, correction of an incomplete index, new warnings while another is pending, and an independent final check.

<a id="reprodução-do-amigo-pet"></a>
### Amigo Pet reproduction

In two disposable Git copies of the same baseline, the three files changed by each solution were reapplied. Both projects passed `check --all --require-boundaries`. The evaluation used the existing Lume and Jade implementations. It measures tool behavior on those changes. Measuring the effect on agent productivity would require a new development trial.

For `explain tests/test_warehouse.py --symbol ShippingPolicy`, the 0.6.0 ZIP showed maps for 18 modules. Version 0.7.0 selected `core`, `stockbook`, `allocations`, and `warehouse`. It retained reservation and audit-rotation decisions at lines 32 and 44 and blocking and integrity cases at lines 52 and 59. Output went from 5,985 to 354 UTF-8 bytes with LF line endings, excluding the final newline in both, a 94.1% reduction. Repeating in the same session returned zero bytes. JSON retained all 18 maps.

| Observed signal | Lume | Jade |
| --- | --- | --- |
| First edit | Silence | One warning at line 85 of `core/transfers.py` |
| Repeated edit | Silence | Silence |
| `impact core/transfers.py --limit 10` | 7 tests, 2 decisions | 5 tests, 2 decisions |
| `health --changed` | 1 query in a loop | 1 query in a loop and 1 individual lookup in a collection |
| `health --tests --changed` | No candidates | 1 scenario to review |

Jade built a collection to locate a document. The warning identified the `document_id` filter accepted by `stockbook.entries` at `stockbook/journal.py:20`. Lume already used the filter. The test lead in Jade pointed to rejection after changing `lots.expiry`, with an example at `tests/test_core.py:45`. Static references do not measure coverage or database time.

<a id="gancho-de-edição"></a>
### Edit hook

A `python -B -m experiments.scale --hooks` run measured the `PostToolUse` process and checker, without the AI client. At each size, four healthy edits changed one digit in the same file. All 16 calls returned without guidance, and the index reflected each edit's content.

| Python lines | First edit | Next three edits | Indexed median |
| --- | ---: | ---: | ---: |
| 1,000 | 0.718 s | 0.618 / 0.640 / 0.613 s | 0.618 s |
| 10,000 | 1.572 s | 0.628 / 0.655 / 0.668 s | 0.655 s |
| 50,000 | 4.299 s | 0.668 / 0.788 / 0.719 s | 0.719 s |
| 150,000 | 11.440 s | 0.780 / 0.784 / 0.794 s | 0.784 s |

<a id="índice-e-checagem-independente"></a>
### Index and independent check

In a separate `python -B -m experiments.scale` run, the indexed phase reused every unchanged file. The table includes checker process startup, Git, reading, and analysis. Initial loading still accounts for the greatest cost.

| Python lines | First indexing | Next edit | Independent check | Files reused |
| --- | ---: | ---: | ---: | ---: |
| 1,000 | 0.602 s | 0.559 s | 0.474 s | 11 of 12 |
| 10,000 | 1.377 s | 0.833 s | 1.081 s | 27 of 28 |
| 50,000 | 5.087 s | 0.753 s | 2.904 s | 107 of 108 |
| 150,000 | 13.176 s | 0.613 s | 6.627 s | 307 of 308 |

Workloads are synthetic, with four modules, four tests, and one changed file. There was partial overlap with the full suite. Version 0.7.0 uses `-S` to avoid loading environment packages in hooks. A direct comparison with 0.6.0 figures also includes this Python launch change. Times depend on the environment and project profile. See the [measurement procedure](experiments/README.md).

<a id="instalação"></a>
### Installation

An isolated example copy received the runtime from the 0.6.0 ZIP. Version 0.7.0 recognized the previous installation and its removal preview. After reinstallation, diagnostics confirmed the new version without changed files or divergent hooks. The installed runtime processed `impact`, `health --tests --changed`, `explain`, and `check`.

<a id="versão-060"></a>
## Version 0.6.0

All 122 tests passed on Windows with Python 3.12.10. The `python -B -m unittest discover -s tests -v` run took 252.759 seconds. The suite covers index reuse and invalidation, silence when a warning is fixed or repeated, test evidence at stop, and adapters with simulated events.

<a id="reprodução-da-transferência-de-estoque"></a>
### Stock-transfer reproduction

Both solutions from the previous trial were reapplied in disposable copies of the same baseline, with 31 alternatives and 27 local branches in `perform`. Two edit events per solution were simulated in the same session with `BALIZA_CONCENTRATION=1`, and the full architecture check was verified. The results below measure checker behavior on completed code.

| Solution | Alternatives | Local branches | First edit | Repeat | Architecture errors |
| --- | ---: | ---: | --- | --- | ---: |
| Rio | 33 | 29 | One concentration warning | Silence | 0 |
| Vale | 33 | 27 | Silence | Silence | 0 |

In both versions, `explain core/operations.py --symbol transfer_stock` first identified the `lot` operation and the validation preventing services from holding stock. The reference appeared at line 286 in Rio and line 311 in Vale. In Vale, querying line 313, which delegates to the function, returned the same check. Baliza found one strong example of this protection and kept the suggestion out of the automatic hook. In the original baseline, cancellation continued to point to the hospitalization operation at line 234 and the indirect test at line 59.

Both implementations already existed. This reproduction does not measure whether an agent would have noticed or fixed an omission with 0.6.0.

<a id="escala-do-índice-local"></a>
### Local index scale

The table records a `python -B -m experiments.scale` run on Windows with Python 3.12.10 while the full suite was also running. Each size uses four modules and four synthetic tests. A second edit changes one digit in one file while retaining its size. Phases include the Python process, reading, Git, and analysis. The independent check does not use the database.

| Python lines | First edit with indexing | Next edit | Independent check | Files reused |
| --- | ---: | ---: | ---: | ---: |
| 1,000 | 1.268 s | 1.389 s | 1.240 s | 11 of 12 |
| 10,000 | 2.686 s | 1.873 s | 1.578 s | 27 of 28 |
| 50,000 | 5.076 s | 1.750 s | 3.552 s | 107 of 108 |
| 150,000 | 14.404 s | 1.726 s | 8.318 s | 307 of 308 |

For the two smaller workloads, the indexed edit took longer than the independent check. For the larger ones, reuse reduced the time. Initial indexing of 150,000 lines and the independent check exceeded the previous eight-second limit. Version 0.6.0 allows up to 30 seconds for verification in hooks. The initial read can still be expensive. The synthetic workload excludes test execution time, the AI client, and complete hook integration. See the [procedure](experiments/README.md).

<a id="instalação-1"></a>
### Installation

A disposable example copy received the installation from the 0.5.0 ZIP. The 0.6.0 `doctor` recognized the old files and hooks. After removal and reinstallation, `doctor` reported 0.6.0 without discrepancies. The installed runtime processed `health`, `explain`, and `check` and created the local index.

<a id="versão-050"></a>
## Version 0.5.0

All 92 tests passed in a complete run on Windows with Python 3.12.10. The command was `python -B -m unittest discover -s tests -v`, with the session's temporary directories inside `build`.

The comparison with 0.4.2 used three synthetic tasks in disposable copies. For each feature, two conditions and two repetitions per task yielded 12 runs. The two trials totaled 24 runs. Changes were fixed before running either version.

| Observed signal | Control 0.4.2 | Pilot 0.5.0 |
| --- | --- | --- |
| Reference to the indirect cancellation test | 0 of 2 | 2 of 2 |
| Concentration warning when adding the sale | 0 of 2 | 2 of 2 |
| Concentration warning when changing only the message | 0 of 2 | 0 of 2 |

External acceptance tests for the three cases passed in both versions. There were no control-behavior regressions or out-of-scope changes across the 24 cases. Patches were identical per task. The trial confirms tool signals and does not permit attributing better decisions or time savings to an AI. The concentration warning remains experimental. The [reproduction procedure](experiments/README.md) includes condition order and metric separation.

A static query of Amigo Pet was also performed. With line 297 or symbol `cancel_sale`, analysis found the public entry `core.execute`, the stock-replenishment section, the hospitalization operation at line 234, and two candidate tests. The test at line 59 has an indirect link. Full analysis found a function with 31 alternatives and 27 branches containing more than one statement. Existing test evidence was queried without running the application.

In the synthetic SQLite trial, the composite key rejected both a nonexistent reference and one from another company. In the synthetic billing suite, unittest collected one test and missed the regression included in the second. Pytest collected two and detected the regression. The Pet Vida copy was unavailable, so the trial does not measure compatibility with that project.

On Windows, a disposable project moved from local installation 0.4.2 to 0.5.0 through removal and reinstallation. Evidence remained valid while the assessed files were intact. The installed runtime accepted `explain --symbol`, the module-creation preview, and application of that preview. Hook tests used simulated events.

<a id="histórico-das-primeiras-versões"></a>
## Early version history

- 17 tests in the first version covered baseline and characterization, warning at 700, a limit inclusive of 1,000, blocking at 1,001, behavior-preserving legacy refactoring, exact exceptions, symbols and paths, generic names, cycles in 400-line files, dependencies and private access, regenerated headers, Codex adapter responses, and a control.
- The control test applies exactly the same diff. Without checking, the function tests pass; with checking, the internal import is flagged. This is not an AI quality test.
- An attempt using two clean copies and the same model in Codex CLI stopped before starting. The client could not initialize in this environment because its required filesystem was read-only. The copy with the hook was also flagged as an untrusted project. Trust was not enabled and neither copy was edited by the run. Harness and OpenCode were not run.
- No real repository, global hook, or user configuration was changed. Not published.

At that stage, the pilot covered Python with packages at the root. Another resolver was needed before adopting a `src/` structure without the import prefix, dynamic resolution outside the pilot, TypeScript, or PHP. An agent comparison remained a next step in an environment with all three agents available and project hooks approved.


<a id="revisão-da-cli"></a>
## CLI review

- 24 tests in total. The 7 new tests check static/dynamic public and private controls, re-exports, relative paths, symlinks, and equivalence of text/JSON exit codes, as well as `explain`, version, and manifest SHA-256. Dynamic forms are analyzed as data and are not executed.
- `python3 -m baliza --root example check --all --format text` is the human-facing entry point. CI and hooks use the same check with JSON. No hooks were installed and no gate was adopted in production.
- There was no new real-agent round. The result measures the checker, not an agent's behavior or time.

<a id="versão-030-instalação-local-e-eventos"></a>
## Version 0.3.0: local installation and events

- 32 CLI and integration tests: 24 from the previous review and 8 additional tests. They confirm local installation and removal, no duplication, preservation of other hooks, refusal to alter ambiguous configuration, encoded Windows paths, example generation, events that allow or block completion, and Harness/OpenCode bridges on simulated hosts.
- Installation inspection checks files and configuration without reading or changing trust state. The real cloud Codex process test stopped before the session began because of a read-only filesystem and an untrusted project. Approval was not silently omitted. Trust was not granted. Native Windows Codex validation remained pending.
- The link concept comes from Sema. Opt-in distribution, the local package, and adapter separation follow the Retoma concept. Neither original project was modified or is a dependency of this pilot.
