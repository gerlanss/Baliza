# Baliza Lab · Pawline

This local study compares two implementations of the same veterinary application. Both participants start with the same committed tree in separate Git repositories and work with synthetic data. A works without Baliza. B uses the portable installation of **Baliza 1.0.6**. The operators release the same written tasks in four phases. Each participant invokes the local runner on saves and before submitting. These explicit calls cannot measure the impact of an editor calling hooks on every tool use.

The English broadcast displays the current file tree, saved excerpts, detected imports, file metrics, test checkpoints and the last available browser captures. It samples saved states and excludes keystrokes and conversations. A successful screen capture remains visible until the next successful capture of that page. The recording includes time spent waiting for validation. Short gaps hold the last preceding frame. The interactive replay is rebuilt from timestamped records. The chaptered edit combines real footage, paired screenshots and independently measured results. The English narration sets the pace for all 21 scenes. The Brazilian Portuguese dub uses the same frames. All controls, graphics and chapter titles are in English. Both languages have optional captions.

## Watching the comparison

<a href="https://youtu.be/9paWVFr0zYM"><img src="youtube/Pawline-EN.png" width="520" alt="Watch the Pawline experiment on YouTube. The tests caught 1 of 3 bugs without Baliza and 3 of 3 with Baliza."></a>

[Watch on YouTube · Two AI Agents Built the Same SaaS. Then We Planted 3 Bugs (3:55)](https://youtu.be/9paWVFr0zYM)

The [YouTube materials](youtube/) include the English and Brazilian Portuguese thumbnails, titles, descriptions and captions. The [English script](youtube/Pawline-Script.md) follows the 21 scenes of the edited video. Each language text file starts with the title, followed by the description and chapter markers.

Open **Pawline-Watch.html** alongside the videos. Switching audio preserves the current chapter, timestamp and playback speed. Choose captions independently using the CC menu. **Pawline-Comparison.mp4** plays English by default. **Pawline-English.mp4** and **Pawline-Portuguese.mp4** work in players that cannot select audio tracks. The real-time and 12× recordings preserve the original frame sequence without narration. **Pawline-Report.html** separates fresh installation checks, upgrades and the developer suites.

## Rebuilding the recorded edition

The script and graphics describe this archived trial. Check the numbers against the report before adapting either for another trial. The build uses local speech synthesis with VoxCPM2 2B, HyperFrames, GSAP, FFmpeg and FFprobe.

For a local render, set `PAWLINE_GSAP` to the path of gsap.min.js and `PAWLINE_STUDIO_CLIENT` to the local Studio mcp_client.js path. Set `PAWLINE_VOICE_EN` and `PAWLINE_VOICE_PT` to the approved voice profile IDs on that workstation. You can also supply these four strings in a JSON object in `build/pawline-studio.local.json`. Environment variables take precedence. These settings are only needed for rendering and narration.

1. Review the English script in **pawline_script.py**. Record the English voice with the local Studio. **voice_studio.py** saves each request and its receipt, including any retakes. Keep the approved opening, main narration and retakes together in **edit/studio**.
2. Run **python -B lab/motion.py** with the approved English takes. This verifies key results, measures the voice and assembles the composition. Render **edit/studio/composition** in HyperFrames at 1920 × 1080, 24 fps. Save the resulting video as **edit/studio/video.mp4**.
3. Use **python -B lab/motion_captions.py en** with a locally cached Whisper small model for word timing. The written script supplies all caption text. Run **python -B lab/motion_sound.py en** followed by **python -B lab/motion_sound.py preview**. Review **edit/studio/ready/Pawline-English.mp4**. Once approved, copy **english-timing.json** to **picture-lock.json** inside **edit/studio**.
4. Adapt the Brazilian Portuguese lines to those scene lengths. Record the approved dub, then repeat caption timing and mixing with **pt**. Revise overlong lines and remeasure the affected takes. Keep the English timeline fixed.
5. Run **python -B lab/motion_sound.py package**. Check the three masters in **edit/studio/ready** before promoting them to the recording directory. Keep a backup of any previous edition. Run **python -B lab/deliver.py** to validate the tracks, build the offline player and check the public ZIP. The package includes the script and voice credits.

## Neutral brief

Both arms receive the same product and protocol messages. Neither message asks the agent to organize files, add comments, document decisions, create tests or run a suite. Each participant can submit without a local run. The evaluator separately checks both releases against the same acceptance criteria. The integrated arm alone receives its installed startup context. The model can use the local interface voluntarily. Project file counts and test discovery are measured after each save.

Each paired launch waits until both participants have received their briefs, counted their inputs and opened their HTTPS connections. The controller records the difference between local dispatch times. Remote scheduling and streaming rates can still differ. Neither participant waits for the other between actions. Interrupted pilots are excluded.

Both participants can optionally request original PNG assets via the same controller action during development. The [Images API](https://developers.openai.com/api/reference/resources/images/methods/generate) produces one 1024 × 1024 image at medium quality with GPT Image 2.6 Flare. The ledger includes each image response once in its participant's totals and shows image cost separately. [Standard pricing](https://developers.openai.com/api/docs/pricing) per million tokens is $5 for text input, $8 for image input and $30 for image output. No asset-generation service is required at runtime.

## Metered run

The current pair uses the OpenAI Responses API with **GPT-6.1 Terra** at **xhigh**. Each arm has a distinct key, conversation, local directory and prompt cache key. A fixed action protocol allows relative source edits and approved inspection and test commands. Both apps and their tests run in Docker. The renderer, agent controller and browser run locally. Only the controller receives the two API credentials. Keep the ignored key file outside both arm directories. Never include the key file or raw session logs in an export.

The **API details** button shows per-arm counts and estimated charges in USD. Before each response the API counts the input. During streaming a local o200k_base tokenizer estimates the visible output. The preview applies base rates to these two numbers and excludes hidden reasoning. A completed response replaces this preview with API usage, including cache reads, writes and reasoning. Cache reads and writes belong to input. Reasoning belongs to output. The total adds input and output exactly once.

The [model pricing page](https://developers.openai.com/api/docs/models/gpt-6.1-terra) gives the standard tariff per million tokens. This run applies $1 for ordinary input, $0.05 for cache reads, $1.25 for 30-minute writes, $2.50 for 12-hour writes and $5 for output. Cache writes are reported separately when available. Costs use confirmed counts and public rates. Billing credits, adjustments and taxes may affect the invoice. The Terra run has no dollar ceiling.

Transient network failures get five retries after 5, 10, 15, 20 and 25 seconds. Both agents synchronize before connecting and again before the first generation request. After dispatch, a failed exchange can retry without repeating the other agent's successful response. A disconnected request can still incur charges. The panel and report flag unconfirmed usage separately from confirmed totals. The connection map includes inferred local file references, HTTP calls, package membership and test imports. Only production imports contribute to the cycle count.

## Local reproduction

Use a fresh copy of the matching Baliza project with this directory at its root. The lab uses Python 3.12 on Windows, Git, Edge, Python Playwright, FFmpeg with libx264, and, for the commentary only, pywin32, Microsoft Maria and Microsoft Zira. The two apps require only Python and a browser.

1. Use Docker with a local **pawline-runner:local** image containing Python 3.12 and Git, the **python:3.12-slim** preview image, an internal **pawline-private** network and **PAWLINE_DOCKER=1** for preview and scoring. Install tiktoken locally for the visible-output estimate. From the repository root run **python -B lab/setup_run.py init** and **python -B lab/api_run.py init** once. It refuses to replace a previous run. The output directory is **build/Pawline-Terra-61-API**. Only run trusted code in this environment. Separate working copies and disposable databases isolate application state. Only synthetic code and data belong in this study.
2. Start **python -B lab/show.py** and **python -B lab/preview.py** in separate processes. Once the local panel has a frame, start **python -B lab/film.py record**. The HTTP server binds only to 127.0.0.1 on port 8764. It serves a rendered dashboard image and numeric meter readings over loopback.
3. With separate API keys configured in the ignored local environment file, run **python -B lab/api_run.py start 1**. This launches both participants and waits for their shared start. Keep the controller running during that phase. The controller applies complete blocks only. Streaming drafts may change before a save.
4. When both agents have signaled readiness, run **python -B lab/setup_run.py go 1** and **python -B lab/barrier.py 1**. Confirm the API and browser reports. Return only failed requirements to the affected participant. After a correction, repeat **python -B lab/checkpoint.py 1 --arm A** or B as appropriate and **python -B lab/ui_check.py 1**. The first browser and API results remain separate. After a valid response, the operator can place a concise failing-requirement note in **feedback-A.txt** or **feedback-B.txt** under the run directory, then run **python -B lab/api_run.py resume 1 A** or B. The previous conversation and metered usage remain intact.
5. Run **python -B lab/seal.py 1**. Verify the original unit tests and independent probes. The mutation checks are tailored to matched predicates in this pair. Inspect and adapt them for other implementations. A missing or unverified mutation is inconclusive. Never interpret an absent check as a pass.
6. Run **python -B lab/setup_run.py phase 2**. Repeat the start, go, barrier, evaluation and seal commands with the new phase number. Continue through phase 4. Phase 4 automatically starts two fresh conversations, leaving files and prior releases intact. Verify the database upgrade and refund checks.
7. Once validation is complete, create a file named **STOP** in the output directory. Wait for the encoder to finish. Run **python -B lab/film.py quick**, **python -B lab/replay.py**, and **python -B lab/report.py**. Use the recorded edition workflow above for the narrated cut. Check the sampling record and all media. A **CLOSE** file can end the local panel's post-run hold.

## Comparing folders and responsibilities

After sealing all four phases, run **python -B lab/report.py** from the repository root to rebuild **build/Pawline-Terra-61-API/Pawline-Report.html**. This works independently of the broadcast. The report reads the eight phase ZIPs and the recorded evidence without extracting or executing either application. It shows relative source paths and measurements and omits source text and raw logs.

Select **Folders** to compare the latest release. Expand an earlier phase to see the paths at that checkpoint. The map groups files by their immediate directory, including nested subfolders, and lists production and test files separately. Python labels identify HTTP handlers, SQL calls and potential rule locations for appointments, sales, stock and reorder thresholds. They rely on syntax and naming. A helper can hide an operation, and two labels in one file can belong to different functions.

Check whether a change to a rule touched the expected files. For example, compare phase 3 with phase 4 to locate the new reorder logic, its storage and its interface. The folder comparison separates changes confined to recognized Baliza notes with valid checksums. The work table counts all production edits, including those notes. Both views count a move as one removal and one addition. A missing archive prevents that transition from being compared. Files changing in the same phase may serve unrelated requirements.

## Interpretation

Business checks are cumulative across phases. Browser checks cover demo access, navigation, layout and runtime errors. They do not exercise every interaction. Unit test counts vary with how a developer groups assertions. The boundary probes compare each unmodified suite with copies containing one verified regression. The upgrade check preserves a customer, sale, balance and account through the releases, then refunds the original sale.

The local import graph and Python branch scores are static approximations. File count, lines, bytes and time provide context and do not independently establish maintainability. Each side is a single trajectory. A difference in this run does not establish causality or predict performance on another task.
