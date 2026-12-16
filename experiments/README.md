<a id="avaliação-da-baliza"></a>
# Baliza evaluation

The experiments use synthetic data and are not part of the runtime installed in projects. Run them from the Baliza source root.

<a id="medir-o-índice-local"></a>
## Measure the local index

```powershell
python -B -m experiments.scale
python -B -m experiments.scale --hooks
python -B -m experiments.scale --repeat 3
```

The trial creates disposable projects in `build` with 1,000, 10,000, 50,000 and 150,000 lines of Python. For each size, it measures a first edit without a database, a subsequent edit to the same file and an independent check. It verifies how many files were reused and fails on unexpected findings. Each phase includes a new Python process, Git and analysis. Source generation is excluded from the timing.

In version 0.7.0, all three phases use `-I -B -S`, like the hook checker. The two indexed phases load details on demand. The timings include the startup benefit of skipping environment packages. Account for this difference when comparing versions.

With `--hooks`, each project receives four consecutive edits through the standard `PostToolUse` entry point. Output separates the first edit, the next three and their median. Timing includes both Python processes. After each event, outside the timed section, the trial requires empty guidance output and checks the edited file's hash in the index.

The JSON reports timings in milliseconds and compares each phase with the previous eight-second limit. The current limit is `hook_timeout_ms`. The measurements exclude complete client integration, functional tests and an AI agent.

<a id="comparar-as-duas-versões"></a>
## Compare two versions

```powershell
python -B -m experiments.pilot --baseline PATH_TO_0.4.2_ZIP --feature explain
python -B -m experiments.pilot --baseline PATH_TO_0.4.2_ZIP --feature concentration
```

Each command produces a JSON report for 12 attempts. The pilot requires the original ZIP with SHA-256 `591eb96c376d044b4299a6780a1cb5bce0ea4b921b51d71f43b8860ce652da7c` for the control version. The version under evaluation comes from this tree. The pilot creates a disposable repository, starts each attempt from the same copy and alternates version order on the second repetition. Each analysis command runs in a new process.

| Task | What is verified independently of the solution |
| --- | --- |
| Cancel hospitalization | Preserve the consumed dose and charge, correct the improper entry once, and check balance and history. |
| Add a sale | Check permission, branch, stock deduction, balance, audit and full rollback on failure. |
| Change text | Change only the message, preserving rules, tests and the manifest. |

For `explain`, the pilot compares the 0.4.2 map with the line-specific query before editing. For `concentration`, it compares `check` after editing, with the warning enabled only for the new version. Output includes acceptance checks, control behavior failures, command and patch duration, commands outside the script, duplicate findings and files changed outside scope. The five-edit repetition test is in `tests/test_hook_feedback.py`.

The edits are fixed. The pilot measures what both CLIs return for the same code. It does not measure agent productivity, reasoning cost or decisions made after a warning. The validator in `cases.py` only accepts known variants. Use the external tests as a specification in an isolated environment to evaluate arbitrary solutions.

<a id="ensaio-com-agentes"></a>
### Agent trial

To measure the effect on development, use the tasks in `cases.TASKS` and the order in `pilot.schedule()`. Separate the control, targeted query and warning conditions. Keep the same model, tools, instructions, time limit and number of rounds. Start an empty session for each attempt and do not give the agent the solutions or external tests.

Give the evaluator randomized identifiers without the version or condition. Record time to acceptance, extra commands and repeated messages outside the session. Review which warnings led to useful decisions and count cosmetic changes separately. Repeat the trial in a second project before promoting a warning. One case does not establish a universal threshold.

<a id="relações-sqlite"></a>
## SQLite relations

```powershell
python -B -m experiments.sqlite_relations experiments/clinic.sql
```

The sample demonstrates a reference without a foreign key and another that can associate different companies. The trial accepts only an SQL file relative to the current directory, with simple `CREATE TABLE` statements. It creates the tables in memory. Do not open a production database or supply a complete migration. Limits are 512 KiB and 2,048 separators.

The report identifies candidates by name, column affinity and unique destination, as well as keys that fail to relate both `company_id` values. It does not evaluate every plural form, trigger or application validation. Confirm with disposable data using a nonexistent reference and one from a different company. `tests/test_sqlite_relations.py` demonstrates both rejections with a composite key.

<a id="descoberta-de-testes"></a>
## Test discovery

```powershell
python -B -m experiments.pytest_trial
```

The optional trial compares `unittest` with `pytest` available in the isolated interpreter, with external plugins disabled. It exercises a passing suite, an isolation regression and an empty suite. If pytest is unavailable, it reports `indisponivel`. It does not install packages or record evidence in projects. The `test_command` format remains the same as in 0.4.2.
