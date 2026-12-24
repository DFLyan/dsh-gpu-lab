# GPU Lab for DeepSeek Harness

[中文说明](README.zh.md) · MIT · DSH Web · Linux / NVIDIA

See which GPUs have compute processes, inspect training progress and coordinate the next experiment across DSH sessions. GPU Lab never launches, kills or schedules a process. Its queue is a shared plan, not a cluster scheduler.

| GPU workspace · 16 GPUs across two hosts | Experiment queue · shared across sessions |
|:---:|:---:|
| [![GPU utilization, memory and temperature by device](docs/images/workspace.png)](docs/images/workspace.png) | [![Queued and completed experiments with GPU assignments](docs/images/queue.png)](docs/images/queue.png) |

Select either screenshot to enlarge it. These Chinese sidebar views show a customized deployment with sample host names and experiment records.

## GPU Lab 1.1.0

In **Overview → GPU exclusions**, select physical devices by node and save. Excluded cards remain visible, but `check` and `reserve` reject a plan that needs any of them. Clear the selection and save to restore access. This setting persists in the shared plan database. It does not stop jobs, revoke existing leases or block commands launched outside GPU Lab. Update all cooperating instances before relying on it.

Only processes verified as belonging to the local or SSH probe account can be linked to your experiments. Other and unverified processes still count toward device occupancy. Users sharing one OS account cannot be distinguished by UID. This release also improves classification feedback and re-registers the authenticated Web channel when the Web service starts late or restarts.

Install with `dsh plugin --profile web add dsh-gpu-lab@1.1.0`. Earlier GitHub development builds such as 1.4.2 have higher numbers than the stable line, which started at 1.0.0. If no upgrade is offered, back up your configuration and records, note the configuration path and disable the old plugin before switching sources. Do not enable two copies of `gpu_lab`. If registry policy delays installation, use the source instructions below.

## Install from a source checkout

Use DSH Web 0.3.0-rc.2, Python 3.9+ on the host and monitored machines, Linux `/proc`, `nvidia-smi` and `lslocks` (util-linux). Remote nodes require OpenSSH with a trusted host key and non-interactive access. No pip or npm dependencies, build steps or install hooks are required.

```sh
# From the unpacked repository root
dsh plugin --profile web add "link:$PWD"
```

Follow DSH's reload instructions, then open **GPU Lab** in the left sidebar. Do not enable another plugin registering `gpu_lab` in the same profile. Use **Try demo** for simulated data and **Back to live** to leave it. Live sampling runs while the panel is mounted, with a 15-second delay after each request. Pause refresh when not needed.

## Display settings

Automatic refresh waits 15 seconds after each collection by default. Enter a whole number of seconds from 5 to 3600 and press Enter or leave the field to save. Changing the interval while paused does not resume polling.

Choose the main page or the right sidebar in **Display settings**. The sidebar needs an open conversation; GPU Lab also appears in its new-tab guide. Select one or more sections, or choose **Only** next to a section. **Experiment submissions** lists current plans newest registration first, not job launch events or an edit log. Position, visible sections, active tab and automatic refresh are stored in this browser, not the shared queue. Reset restores all sections on the main page with automatic refresh enabled.

## Configuration

Open **Server nodes** in the live view. The default is one host named `local` with **no log access**. Choose **Add SSH node**, enter a stable ID, display name, trusted SSH alias and optional log directories (one per line). Choose **Save and refresh** and check the next sample. Saving does not guarantee connectivity. Demo mode never edits real nodes.

The DSH owner manages 1–32 nodes shared by all sessions, with at most one local node. Rename nodes using the display name, not the ID. Pending or queued plans and active reservations block removal or redirection of their node. If another window saved changes first, reload the node list before editing again.

### Import from SSH config

1. Expand **Server nodes → Import from SSH config**. This lists explicit `Host` aliases in the DSH user's `~/.ssh/config` on the server, not on the browser machine. It makes no connections. Regular `Include` files inside `.ssh` are supported; wildcard patterns, negated entries and IP addresses are skipped.
2. Select up to eight trusted aliases and click **Test selected connections** to query hostnames and GPU model counts via `nvidia-smi`. Tests require non-interactive SSH and verified host keys. Only use trusted OpenSSH configurations, including any proxy or jump settings.
3. Add selected successful nodes to the draft. Check that different aliases do not point to the same machine, edit names and IDs, then **Save and refresh**. Log access starts disabled. Tests do not modify the node configuration or experiment queue.

### Configuration file

The UI and manual edits use the same file on the DSH host: `~/.config/dsh-gpu-lab/config.json` or the path in `DSH_GPU_LAB_CONFIG`. Example:

```json
{"hosts":[{"id":"local","name":"Workstation","roots":[]},{"id":"node2","name":"Training","ssh":"gpu-box","roots":["/data/runs"]}]}
```

Use a unique, stable ID per physical machine. IDs and SSH aliases use letters, digits, dots, underscores and hyphens, start with a letter or digit and are at most 64 characters. Omit `ssh` for the local host. Configure user, port and keys outside the plugin in OpenSSH; never paste credentials into this file. Only use trusted machines. The probe runs Python over SSH stdin. It reads compute process metadata, checks locks and optionally parses logs **on that node**. Configure `roots` as narrow, absolute, non-root directories. Never point two IDs at one host; reservations are keyed by ID and GPU index.

## What the dashboard knows

- **Overview / Running:** NVIDIA physical device indices, utilization, memory, temperature and compute PIDs. Grouping distributed workers by recognized parent launcher and program label is best effort. Limited PID visibility, containers or MIG may hide or distort data.
- **Progress:** redirect stdout/stderr to a `.log`, `.out` or `.txt` below a configured root. For Hugging Face Trainer, pass `--output_dir` pointing to a subdirectory with `trainer_state.json` or numbered checkpoints. The current step may be ahead of the saved step. ETA uses observed tqdm rates or timing between consecutive optimizer reports in supported grouped runs, never GPU utilization. Stale or incompatible rates leave ETA unknown.
- **Linked views:** Overview groups related workers by verified plan. Open Running for per-worker details, or follow a link to a plan, original instruction or research line. Queue and Submissions can be searched by title, ID, node or line. Offline or out-of-date telemetry is not proof that a queued plan is still waiting. Pausing keeps the last sample visible; manual refresh still works.
- **Queue / Timeline:** plans registered by cooperating agents; no inference from chat history, arbitrary scripts or scheduler queues. The timeline uses Unix seconds for planned start, minutes for planned duration and the viewer's local time. Incomplete times have no bar.
- **Alerts:** telemetry warnings, high temperature (85°C), high VRAM (98%), unresolved dependencies and activity not attributed to a reservation's plan. Warnings are not proof of failure.
- **Subagents:** select a loaded DSH root session to see its delegation tree, task descriptions and activity. Inactive means no turn is running, not that the task succeeded or failed. Registration and later scheduling or reservation actions use exact session IDs. A parent's plans are not attributed to children just because they belong to its tree.

The read-only tree uses DSH's subagent catalog, not training logs. It never starts or wakes agents. It displays conversation titles, task descriptions and models. Missing titles appear as “Untitled conversation”; session IDs are used internally. If you have customized visible views, enable **Subagents** in display settings.

## Research across conversations

Smart sync also classifies plans. Use **Auto-classify** to reconsider synced entries after edits. **Manage assignments** shows the matched label, title, distinctive terms from curated or manually assigned runs, or historical topic. Reassign a plan or a history group there. Manual choices survive subsequent scans; handwritten journal assignments remain authoritative. Ambiguous matches stay in review. Inferred titles do not become training examples for later guesses.

Run **Smart sync** once when prompted after an upgrade. Ordinary refresh never rescans your journal. New registrations and active plans awaiting classification are listed separately. History reflects the configured, readable sources; the sync reports entries no longer found after a journal rotation. Empty manual projects and lines remain selectable.

**Historical evidence** is tracked independently of GPU plans. Dated Markdown headings, explicit research topics and recognized terms such as RL/GRPO, BEV and Jev can surface research that predates installation. Expand the historical section to inspect sources and corrections. Uncertain assignments require review. History does not create plan IDs or imply that a job is running. This is a bounded, rule-based scan, not a complete reconstruction of past conversations.

Click the current conversation title beside a running or scheduled plan to open Chat and highlight the user instruction for the recorded registration, scheduling change or successful reservation. These actions are not proof of execution. Legacy plans use verified registration results; no fuzzy matching. The host resolves events on click and returns identifiers only, not message content.

**Installing mid-project?** Click **Research → Smart sync**. No initial journal is required. Set `DSH_GPU_LAB_RECORDS` on the DSH host before startup to point to the project's records directory, or use `records/` beside the node configuration. Without reports, you can still start from registered plans. Sync runs only on demand, without a model call, conversation scraping, or queue changes.

The scanner reads the project's `WORKLOG.md`, `RUNNING_JOBS.md`, `benchmark_results_log.md`, `experiment_registry.md`, `experiment_backlog.md` and bounded Markdown/JSON reports in `reports/` and `plans/`. Only include material suitable for display in GPU Lab. Explicit links such as `plan 0123456789ab; topic: Vision; result: accuracy 89%` or a plan title prefixed with `[topic: Vision]` allow automatic grouping. Ambiguous plans go to **Review** for assignment to an existing or new line. Logs without plan IDs do not create tasks. Check quoted evidence against the original before drawing conclusions.

On repeat sync, unchanged files are reused unless the set of known IDs changes. Confirmations and evidence are stored separately under `~/.local/share/dsh-gpu-lab/research-*.json`, keyed by configuration and source directory. The optional curated journal takes precedence; if absent, the host checks `reports/gpu_lab_research.json` under the records directory.

The Research view groups experiments by project and research question. Expand a line to see its stage, findings, planned work and matching GPU runs. Copy [the fictional example](research.example.json) to `research.json` next to the node configuration (default `~/.config/dsh-gpu-lab/research.json`). The host owner or an authorized research assistant maintains the journal. It is read on refresh, without scraping conversations or inferring project membership from names.

Set `projects[].name`, `updated` and `lines`. Each line records `name`, `question`, `stage`, `status` (`active`, `paused`, `planned`, `done`), `summary`, `next`, `source` and `runs`. Add the exact 12-character plan ID returned on registration to `runs[].id`, once across the entire catalog. Include the run name, date, result and evidence location. `source` is plain text, never opened. Update findings and timestamps as evidence arrives; replace the journal atomically. GPU observations and plan states refresh independently of the written findings. Next steps are not scheduled automatically.

Limits: 1 MiB, 32 projects, 256 lines, 2048 plans. Missing or malformed journals do not block GPU monitoring.

## Running job titles

To link a job, add `"plan_id":"123456789abc"` to the `gpu-lab.json` described below, using the actual plan ID. A match requires the same ID, node and GPU set. Linked runs appear in Running and Submissions, not in waiting counts or duplicate timeline entries. Follow-up plans on those GPUs stay queued. This is a snapshot overlay: `query` retains registered states. Complete or cancel plans explicitly; a disappearing process does not imply success.

The progress view shows the start time, elapsed time, remaining time, estimated finish and estimated total duration. Start means the earliest readable GPU worker in the current run, not queue submission. Estimated total is the finish estimate minus that start, excluding previous attempts. Missing estimates are shown as unknown.

Inside an allowed root, put `gpu-lab.json` containing `{"summary":"Image classifier · frozen backbone"}` in the output or log directory (single-line label, 120 characters, file ≤2 KiB). Alternatively include a directory named `gpu-lab-<plan ID>` in the output or log directory path. A queued plan's title is reused only when the ID, host and GPU set match. Explicit summaries win. Otherwise the UI infers a task type from the program name and shows GPU count, known step budget and PID. Labels are shared; keep secrets out.

## Agent coordination

Ask an agent to query `gpu_lab` before creating a plan. Example tool input (does not start a job):

```json
{"action":"register","name":"Validation","vm":"local","gpus":[0],"status":"pending"}
```

Use `query` for plans, `snapshot` for live devices, `update` with the returned `id` to confirm `queued`, `depends` for prerequisite IDs, then `check` and `reserve` with the same ID before a separately authorized launch. A successful reservation returns a future `until`; conflicts or unknown telemetry mean wait. The advisory lease lasts 10 minutes by default (`ttl`: 1–60). Editing clears it. Use `complete` or `cancel` only for real outcomes. Use a real scheduler or device lock as well. Detection of visible `gpuN.lock` / `gpu-N.lock` locks is best effort. This cannot prevent external launches or guarantee that a sampled device remains free.

Plans live in `~/.local/share/dsh-gpu-lab/plans.sqlite3` on the DSH host. Sessions using the same OS home and host IDs share this local database. This is **not** a multi-tenant access boundary. Trusted sessions can see plan names, session IDs, host IDs, device/process statistics and short program names. Keep secrets out of plan names. Raw command lines and log text are not intended for display. Uninstalling does not delete your configuration or plans.

## Development

Run `npm test` from source for offline checks with simulated hosts and isolated storage. `npm pack --ignore-scripts` builds a local archive. The DSH sidebar and SSH access should be verified in your own environment before relying on the view.
