# Owner decisions

Each file in this folder records one decision that the owner made. A choice that steers only one task, such as which option to try next, and agents' own rulings and thresholds do not go here. `python3 tools/decisions/decisions.py list` lists the active records.

## Name

Name a new file `YYYY-MM-DD-short-slug.md`, with the date of the owner's first quoted words and a slug of the decision's content. Do not number decisions. If another branch took the same name, Git reports the clash when the branches meet, and the later one picks another slug.

## Content

A record starts with `# Title`, a sentence that states the decision. Then, each only when it applies:

- `Supersedes:` and a Markdown link, for each earlier record that this one replaces in full. The earlier record stops being active. Do not edit the earlier record.
- `Until: YYYY-MM-DD HH:MM +09:00`, with the owner's UTC offset, only when the owner gave the decision a deadline. The record stops being active then.
- `Relations:`, prose with links for a decision that narrows, extends, or partly replaces another one.

The sections:

- "Owner's words": the owner's words, verbatim, with the date, time and UTC offset, and the source, such as a thread and message number or the owner's commit. Quote only words the owner wrote. When they cannot be found, say so and cite where the decision was recorded.
- "Situation": what the owner was looking at and what had happened, so a later agent can compare it with the situation now.
- "Scope": the later work the decision governs after the task it came from ends.
- "Rules out": the methods it rules out, if any.

## After recording

In the same commit, give what the decision requires one home, with a link to the record:

- Make a test, type, or check hold it where one can.
- State it once in the doc section that owns the behavior, such as a section of a spec, a design doc, or a tool's README, and link that section from the `.claude/rules/` topic page of its area. Link a section by the `{:#id}` its heading declares, or by the heading's slug when it declares none.
- Write it on the topic page itself only when it is a rule that needs judgement and no doc section owns it.

When the decision replaces or narrows an earlier one, rewrite the earlier statement instead of adding a second one. `python3 tools/decisions/decisions.py check` fails when an active record is cited neither by a topic page nor in a doc section that a topic page links to, when a topic page links to a file or section that does not exist, when a page cites a fully superseded record, when any Markdown link points at a record that does not exist, and when a record is not named by date and slug.
