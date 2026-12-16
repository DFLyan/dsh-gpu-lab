# GPU Lab for DeepSeek Harness

[中文说明](README.zh.md) · MIT · DSH Web · Linux / NVIDIA

See which GPUs have compute processes, inspect training progress and coordinate the next experiment across DSH sessions. GPU Lab never launches, kills or schedules a process. Its queue is a shared plan, not a cluster scheduler.

| GPU workspace · 16 GPUs across two hosts | Experiment queue · shared across sessions |
|:---:|:---:|
| [![GPU utilization, memory and temperature by device](docs/images/workspace.png)](docs/images/workspace.png) | [![Queued and completed experiments with GPU assignments](docs/images/queue.png)](docs/images/queue.png) |

Select either screenshot to enlarge it. These Chinese sidebar views show a customized deployment with sample host names and experiment records.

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
- **Progress:** redirect stdout/stderr to a `.log`, `.out` or `.txt` below a configured root. For Hugging Face Trainer, pass `--output_dir` pointing to a subdirectory with `trainer_state.json` or numbered checkpoints. Saved steps can lag. ETA uses remaining steps × observed tqdm seconds/iteration, not GPU utilization. Missing, stale or incompatible rates leave ETA unknown; evaluation and checkpoint overhead may change completion time.
- **Queue / Timeline:** plans registered by cooperating agents; no inference from chat history, arbitrary scripts or scheduler queues. The timeline uses Unix seconds for planned start, minutes for planned duration and the viewer's local time. Incomplete times have no bar.
- **Alerts:** telemetry warnings, high temperature (85°C), high VRAM (98%) and compute activity on a reserved card. Warnings are not proof of failure.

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
