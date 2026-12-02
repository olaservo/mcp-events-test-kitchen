# Clients tested in the kitchen

MCP clients that have connected to the kitchen and received events, as of 2026-12-01. The kitchen offers push and poll delivery, not webhook. For which clients support Events in general, see the official [extension support matrix](https://modelcontextprotocol.io/extensions/client-matrix).

"n/a" means that build does not support the mode. "Model" means a model played the cook. "Scripted" means the turn logic from `cook.py` played it, with no model. Traces are in the [traces dataset](https://huggingface.co/datasets/olaservo/mcp-events-test-kitchen-traces), with the server's wire log for each room.

| Client | Build | Push | Poll | Cook | Result | Traces |
| --- | --- | :-: | :-: | --- | --- | --- |
| Stand-in cook (`cook.py`) | this repo | yes | yes | Scripted | Full shifts by both modes, including closing time |  |
| [fast-agent](https://fast-agent.ai/) | 0.10.72, and its push branch before release ([#1124](https://github.com/evalstate/fast-agent/pull/1124)) | yes | probe | Model (Claude Haiku 5.5 on 0.10.72, GLM-5.3-Flash, DeepSeek-V4-Flash and others on the branch) | Full shifts by push. Haiku stopped on its own at closing time | [recording-1](https://huggingface.co/datasets/olaservo/mcp-events-test-kitchen-traces/tree/main/recording-1) |
| fast-agent | 0.10.69 ([#1076](https://github.com/evalstate/fast-agent/pull/1076)) | n/a | yes | Model (DeepSeek-V4-Flash, GLM-5.3-Flash) | Full shift by polling | [recording-1](https://huggingface.co/datasets/olaservo/mcp-events-test-kitchen-traces/tree/main/recording-1) |
| [opencode](https://opencode.ai/) | 2.4.2, event automations ([#65271](https://github.com/anomalyco/opencode/pull/65271)) | yes | n/a | Model (Claude Haiku 5.5, DeepSeek-V4-Flash, GLM-5.3-Flash) | Full shifts. Haiku stopped at closing time, but the automations kept their streams open until they expired | [recording-1](https://huggingface.co/datasets/olaservo/mcp-events-test-kitchen-traces/tree/main/recording-1) |
| [Postman CLI](https://learning.postman.com/docs/postman-cli/postman-cli-overview/) | 1.96.0, `postman mcp events subscribe` | yes | yes | Scripted, moves made with `postman mcp tools call` | Full shifts by both modes to closing time. A poll subscription resumed with no gap from the cursor a push subscription ended on |  |
| [Hermes Agent](https://github.com/olaservo/hermes-agent/tree/feat/mcp-events-push-poll) | fork branch `feat/mcp-events-push-poll` ([olaservo/hermes-agent#1](https://github.com/olaservo/hermes-agent/pull/1)) | yes | yes | Model (GPT-6.2 Sol) | Woken by single events in both modes and acted on them. No full shift yet |  |
| [OpenClaw](https://github.com/openclaw/openclaw) | polling PR [#198365](https://github.com/openclaw/openclaw/pull/198365) | n/a | yes | Model (Claude Haiku 5.5) | One event received and reported back. No cooking tools were given |  |
| OpenClaw | push branch on a fork, built on #198365 ([olaservo/openclaw#1](https://github.com/olaservo/openclaw/pull/1)) | yes | not tested | Model (Claude Haiku 5.5) | One event received and reported back. It reconnected from its saved cursor |  |
| [Mastra](https://mastra.ai/) | `@mastra/mcp` 2.12.0-alpha.2 ([#27326](https://github.com/mastra-ai/mastra/pull/27326)) | yes | yes | Scripted client | Received events only after the `Mcp-Name` header was added. Without it the kitchen answers HTTP 400 |  |

## Not tried here

- ChatGPT supports webhook delivery only.
- OpenClaw's released Events plugin is webhook only.
- Postman's Agent Mode supports Events but has not cooked here yet.
