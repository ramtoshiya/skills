---
paths:
  - ".claude-plugin/marketplace.json"
  - "dev/automation/upstream-updates/**"
  - "docs/upstream-skills.md"
---

# Third-party skills

- `pstack-mode` ships `/no-prose`. Where the skill points at parts of pstack that the package leaves out, the fork's generator rewrites or bundles them, as it does for other selected skills. ([pstack-mode adopts upstream's no-prose skill with an adapting patch](../../docs/decisions/2026-12-06-adopt-no-prose-into-pstack-mode.md))
- Third-party skills that the owner chose to install from their own marketplace have no entry here. [Included skills](../../docs/upstream-skills.md#included-skills) names them and their install commands.
