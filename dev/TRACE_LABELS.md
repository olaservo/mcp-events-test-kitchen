# Trace labels

The traces kept from a run say which agent and model produced them. They do not say which build of the agent that was, which version of the server it talked to, or where in the run it happened. `dev/label.py` adds that. These are the labels it writes, version 1.

The names are not specific to this project, so the same labels can go on traces from other demos.

## Where the labels go

- **ATIF traces** (`trace-atif.json`). The [ATIF format](https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md) leaves two objects for custom fields. Labels about the agent's build go in `agent.extra`. Labels about the run go in the root `extra`.
- **`manifest.json`**, one per run. It lists every trace of the run in every format, with all the labels on each entry. Codex-style traces and opencode sessions have no place for custom fields, so the manifest is where their labels are.

The key names are this project's convention. ATIF defines the two `extra` objects and not what goes in them.

## Labels about the agent's build

In `agent.extra`, beside what the agent wrote there itself. `agent.version` is left as the agent reported it.

| Label | Meaning | Example |
| --- | --- | --- |
| `source` | How the agent was installed: `git` for a checkout, `pypi` or `npm` for a release. | `git` |
| `source_repo` | The repository the checkout came from. Only with `git`. | `olaservo/fast-agent` |
| `source_commit` | The commit of that checkout. Only with `git`. A build from a branch can report the version of the last release, so this is what tells two builds apart. | `8a5d8f0d7` |

## Labels about the run

In the root `extra`, and on each entry of the manifest.

| Label | Meaning | Example |
| --- | --- | --- |
| `labels` | The version of these labels. | `1` |
| `server_repo` | The repository of the server the agent talked to. | `olaservo/mcp-events-test-kitchen` |
| `server_commit` | The commit of that server that was running. | `b7ea26a` |
| `run` | The name of the run. One run is one sitting: a recording, or a batch of comparisons. | `recording-1` |
| `scenario` | The kind of setup, which can repeat across takes and runs. Here it is a scene from `dev/scene.sh`. | `crowd` |
| `take` | The order of the take within the run, from 1. Agents in the same take ran at the same time. | `4` |
| `instance` | The shared place the agents were in. Agents with the same instance could affect each other. Here it is a room. | `crowd-glm-5-3-flash-04` |
| `role` | Which of the agents in the instance this one was. Here it is the cook's letter, or `released` for the cook on the PyPI release. | `A` |

## Only in the manifest

| Label | Meaning |
| --- | --- |
| `path` | The trace file, relative to the run folder. |
| `format` | `atif`, `codex` or `opencode`. |
| `agent`, `agent_version`, `model` | Copied from the trace, so the manifest can be filtered without opening each file. |
| `recorded` | When the run's first take began, in UTC. On the manifest itself. |
| `video` | A recording of the run, if one was published. On the manifest itself. |

## Changing the labels

Add a label by adding a row here and a line in `dev/label.py`. Renaming or removing one changes what older traces mean, so raise `labels` to 2 when that happens and say here what changed.
