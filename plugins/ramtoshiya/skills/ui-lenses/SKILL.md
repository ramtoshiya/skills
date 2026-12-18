---
name: ui-lenses
description: Apply the Modern Web Guidance and Emil Kowalski lenses, plus any lens a repository adds, to every web UI change, and have fresh reviewers check the result before the work ends or lands. Use when you build or change markup, CSS, or client UI code, when a "UI lenses" hook note or Stop block appears, or when a repository refuses to land a UI change for missing lens reviews.
---

# UI lenses

A lens is a body of UI guidance applied at two moments. Before you build, you consult it yourself. After you build, a fresh reviewer checks the diff against it, and you resolve each finding. The script `scripts/ui-lenses` next to this file decides from the diff which lenses apply, so nobody judges whether a change is big enough. Run it by its absolute path. The hook notes print that path.

| Lens | Before you build | After you build |
| --- | --- | --- |
| `mwg`: Modern Web Guidance | Retrieve the guides for each pattern you build | A reviewer compares the diff with those guides |
| `emil`: Emil Kowalski | Load `emil:animate` before you write motion | A reviewer applies `review-animations` and `interrupt-ui` |
| Repository lenses | What the repository's `.ui-lenses/config.json` says | The reviewer prompt the config names |

## Hooks {:#hooks}

In Claude Code the plugin runs the script as three hooks:

- After an edit that adds a line a lens triggers on, such as `title=`, `role="dialog"`, or a `transition`, a note names the before-step, such as the guide ids to retrieve. Do that step before you build further.
- The Stop hook keeps the session open while the UI files it changed need a lens whose record is missing or unresolved.
- Before a shell command that a repository's config names as its landing gate, such as `./land`, the hook refuses it until the branch's records are committed and resolved.

## Before you build {:#before}

For each UI pattern you are about to build, run `ui-lenses mwg search "<2 to 5 words>"` and `ui-lenses mwg retrieve <ids>`, and follow the guides. The wrapper pins the package version, retrieves each guide on its own so an opt-in gate on one guide does not hide the others, prints long output in pages, and deletes its temporary files. Do not call `npx modern-web-guidance` directly. Before you add or change motion, load `emil:animate`. Before you build a new screen in a repository with a design lens, run that lens's before-step.

## After you build {:#after}

1. Run `ui-lenses precheck` from the repository. It scans the diff from the merge base with `main` to the working tree, or `--base`, `--head`, and paths. Exit 0 means no lens applies: spawn nothing and stop here.
2. Otherwise start one fresh reviewer per lens it names, in parallel. Read `ramtoshiya:worker-routing` first and follow your host's rules for starting workers. Each lens has a row, such as `sonnet high`, which is its worker-routing row. Pass the output of `ui-lenses brief <lens> <scope>` as the brief, unchanged. Before you end a turn to wait for them, write the record below with `"status": "pending"` for each lens.
3. When a reviewer reports, run `ui-lenses cost <session>` with the session id it printed, and fill in its lens entry.
4. Judge each finding. Fix what holds, and set `"resolution": "fixed"`. Reject what does not hold with a `"reason"` that a reader can check. When `verify` says a rule recurs, turn it into a check, a UI gate rule, or a spec rule that catches it next time, and set `"resolution": "encoded"` with `"encoded": "<path of that file>"`.
5. Run `ui-lenses verify` with the same scope until it passes, and commit the record with the work.

## Record {:#record}

One file per review round in `.ui-lenses/reviews/`, named `<date>-<topic>.json`:

```json
{
  "lenses": {
    "mwg": {
      "status": "done",
      "session": "<reviewer session id>",
      "seconds": 412,
      "tokens": {"input": 12, "cache_write": 40000, "cache_read": 900000, "output": 9000},
      "findings": [
        {"rule": "tooltip", "where": "src/a.tsx:12", "summary": "...", "fix": "...", "resolution": "fixed"},
        {"rule": "dialog", "where": "src/b.tsx:40", "summary": "...", "fix": "...", "resolution": "rejected", "reason": "..."}
      ]
    },
    "emil": {"status": "pending"}
  }
}
```

`ui-lenses stats` sums time, tokens, and findings per lens over the repository's records.

## Repository lenses {:#repository-lenses}

A repository adds lenses and settings in `.ui-lenses/config.json`. The built-in file `lenses.json` next to this skill has the same shape.

- `ui`: a regular expression over repository paths that replaces the default set of UI files.
- `ignore`: a regular expression for paths to skip, added to the default.
- `gate` and `gate_base`: a regular expression over shell commands, and the branch to diff against, for the command that lands work. The hook splits a command into simple commands and tests the regular expression against each one's command word and unquoted arguments, so a quoted argument that only mentions the command, such as a message text, does not match. It also tests the body of `bash -c`, `sh -c`, `eval`, `$(...)` and backticks, because they run the command.
- `lenses.<name>`: `prompt` (a path relative to the config file, where `{plugin:<name>}` becomes that Claude Code plugin's install path), `row`, `before` (the before-step, where `{cmd}` is the script and `{guides}` the trigger's guides), and `triggers`. A trigger has a `name` and any of `line` (a regular expression over added lines), `path` (a regular expression over the file path), `new_file`, and `guides`.
