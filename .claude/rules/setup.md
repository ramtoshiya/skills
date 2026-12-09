---
paths:
  - "setup/**"
  - "mise.toml"
  - "docs/setup.md"
---

# Machine setup

The requirements of the machine setup are in [docs/setup.md](../../docs/setup.md). The shared Git configuration is described under [What it changes](../../docs/setup.md#what-it-changes). What the agent sync loads into Google Antigravity is described under [Antigravity](../../docs/agent-pack.md#antigravity).

The instructions that bb adds to every agent thread are in [setup/agents/bb-agents.md](../../setup/agents/bb-agents.md). Its [Defects outside the task](../../setup/agents/bb-agents.md#defects-outside-task) section says when a thread fixes, drops, or drafts a defect outside its task, its [Implementation briefs](../../setup/agents/bb-agents.md#implementation-briefs) section says how implementation work starts pstack mode, and its [BB references and customizations](../../setup/agents/bb-agents.md#bb-references-customizations) section says when to avoid a fork.
