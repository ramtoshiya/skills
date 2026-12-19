# agy-usage

A [bb](https://getbb.app) plugin that adds your [Antigravity](https://antigravity.google) quota to bb's Provider usage card, next to Claude Code. It shows how much of each Antigravity limit you have used and when it resets.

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

## Limits

- The card labels Antigravity `acp-antigravity` with a generic icon, because bb takes provider names and icons only from providers that report usage themselves.
- The plugin reads `agy` on the Mac that runs the bb server and reports it under bb's primary machine.

## Development

```sh
npm run typecheck
npm test
bb plugin build .
```

Tested with bb 0.50.1, plugin SDK 0.6.132, and agy 1.6.1.
