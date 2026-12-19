# agy-usage

A [bb](https://getbb.app) plugin that adds your [Antigravity](https://antigravity.google) quota to bb's Provider usage card, next to Claude Code, and schedules automatic resume retries when an `acp-antigravity` thread hits a quota limit.

## Requirements

- The Antigravity CLI, `agy`, signed in on the Mac that runs bb. The plugin looks for `agy` on bb's `PATH` and then at `~/.local/bin/agy`.
- bb's built-in Provider usage plugin, which is on by default.

## Install

From this repository:

```sh
cd bb-plugins/agy-usage
npm install
bb plugin install . --yes
```

Open the Provider usage card at the bottom of bb's sidebar, or the plugin's Usage limits settings page. Antigravity appears under your Mac as `acp-antigravity`.

## What it shows

The plugin runs `agy usage --json`, which does not use any quota, and turns each limit into one row:

| Row | Limit |
| --- | --- |
| `5h Gemini` | Gemini models, 5-hour limit |
| `7d Gemini` | Gemini models, weekly limit |
| `5h 3P Claude and GPT` | Third-party Claude and GPT models in Antigravity, 5-hour limit |
| `7d 3P Claude and GPT` | Third-party Claude and GPT models in Antigravity, weekly limit |

Like every bb usage row, each row shows the percentage used, so 2% means 98% remains, and the time until the limit resets. A third-party row appears only when `agy` reports a reset time for it. Rows for any other group that `agy` reports appear the same way.

The card shows a status line instead of rows when `agy` is signed out or fails. It hides Antigravity when `agy` is not installed. The plugin never passes on the account's email address. It reuses a reading for 60 seconds, and the card's reload button fetches a fresh one.

## Automatic quota-limit retry

bb's built-in `provider-retry` plugin handles failed Claude Code and Codex turns. Antigravity reports a quota stop as a completed assistant message instead of a failed turn, such as:

```text
⚠ Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 2h24m2s.
```

When an `acp-antigravity` thread transitions to `idle` with a single-line quota-limit message containing a `Resets in <duration>` value, this plugin queues a `Continue.` message in bb's durable thread queue scheduled for the reset time plus random jitter between 5 and 30 seconds.

- Queued retries appear on the thread's queue card and survive bb restarts.
- Tracking state is stored in plugin KV storage and reconciled on startup.
- A pending retry is replaced if another quota-limit message arrives on the same thread before dispatch.
- A pending retry is cancelled if another turn starts on the thread, a non-quota turn completes, or the thread is archived, deleted, or fails.
- Quoted multi-line replies that mention the quota string do not trigger a retry.

### Settings

Configure these in Settings under Installed plugins, or with `bb plugin config agy-usage set <key> <value>`:

| Key | Default | Values | Description |
| --- | --- | --- | --- |
| `quotaRetryEnabled` | `true` | `true`, `false` | Enable automatic retries for `acp-antigravity` quota stops. |
| `maximumWait` | `"6 hours"` | `"6 hours"`, `"24 hours"`, `"No limit"` | Skip scheduling when the reported reset duration exceeds this limit. |
| `maxRetries` | `4` | Integer `1` to `20` | Stop retrying after this many consecutive quota stops on one stalled thread. |

### Commands and RPC

```sh
bb agy-usage status [thread-id] [--json]
bb agy-usage cancel <thread-id> [--json]
```

The plugin also exposes two discoverable RPC methods: `quota-retry.v1.status` (input `{ threadId? }`) and `quota-retry.v1.cancel` (input `{ threadId }`).

## Limits

- The card labels Antigravity `acp-antigravity` with a generic icon, because bb takes provider names and icons only from providers that report usage themselves.
- The plugin reads `agy` on the Mac that runs the bb server and reports it under bb's primary machine.
- Automatic retry matches Antigravity's single-line `Individual quota reached. ... Resets in <duration>.` assistant message format. Messages with a different phrasing or without a parseable duration are skipped.

## Development

```sh
npm run typecheck
npm test
bb plugin build .
```

Tested with bb 0.50.1, plugin SDK 0.6.132, and agy 1.6.1.
