import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

const root = fileURLToPath(new URL('../../../', import.meta.url));

// Units every agent CLI loads with or without a tool. docs/tool-contract.md says how they reach a tool instead.
const NEUTRAL = ['plugins', 'setup/agents/preferences.md'];
const TOOL = /(?<!\w)bb(?:_|(?!\w))|paseo|t3 ?code/gi;

function toolMentions(repository) {
  const files = execFileSync('git', ['-C', repository, 'ls-files', '-z', '--', ...NEUTRAL], { encoding: 'utf8' })
    .split('\0').filter(Boolean);
  return files.flatMap((file) => readFileSync(join(repository, file), 'utf8').split('\n')
    .flatMap((line, index) => [...line.matchAll(TOOL)].map((match) => `${file}:${index + 1}: ${match[0]}`)));
}

test('tool-neutral units name no tool', () => {
  assert.deepEqual(toolMentions(root), []);
});

test('the check reports a tool named in a tool-neutral unit and nowhere else', () => {
  const repository = mkdtempSync(join(tmpdir(), 'tool-neutral-'));
  try {
    const plant = (file, text) => {
      mkdirSync(dirname(join(repository, file)), { recursive: true });
      writeFileSync(join(repository, file), text);
    };
    plant('plugins/p/skills/s/SKILL.md', 'Start it with `bb nest spawn`.\nRead $BB_THREAD_ID.\n');
    plant('plugins/p/hooks/host.go', 'os.Getenv("PASEO_AGENT_ID") // T3 Code\n');
    plant('setup/agents/preferences.md', 'In bb, ask.\nA bbq and a hubbub are fine.\n');
    plant('bb-plugins/tool-reference/SKILL.md', 'bb nest spawn\n');
    execFileSync('git', ['init', '--quiet', repository]);
    execFileSync('git', ['-C', repository, 'add', '.']);
    assert.deepEqual(toolMentions(repository).sort(), [
      'plugins/p/hooks/host.go:1: PASEO',
      'plugins/p/hooks/host.go:1: T3 Code',
      'plugins/p/skills/s/SKILL.md:1: bb',
      'plugins/p/skills/s/SKILL.md:2: BB_',
      'setup/agents/preferences.md:1: bb',
    ]);
  } finally {
    rmSync(repository, { recursive: true, force: true });
  }
});
