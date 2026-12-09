import assert from 'node:assert/strict';
import { test } from 'node:test';
import plugin, { LEARNING_STORE_PROVIDERS } from '../server.js';

function load(threads) {
  const resolvers = new Map();
  plugin({
    agents: { configure() {} },
    providers: { experimental_contributeEnv: (provider, resolve) => resolvers.set(provider, resolve) },
    sdk: { threads: { get: async ({ threadId }) => threads[threadId] } },
  });
  return resolvers;
}

test('a worker thread gets its parent id on every Claude-family provider', async () => {
  const resolvers = load({ child: { parentThreadId: 'thr_parent' } });
  assert.deepEqual([...resolvers.keys()], LEARNING_STORE_PROVIDERS);
  for (const resolve of resolvers.values()) {
    const [entry, ...rest] = await resolve({ threadId: 'child', projectId: 'p', hostId: 'h' });
    assert.deepEqual(rest, []);
    assert.equal(entry.name, 'TOOL_PARENT_THREAD_ID');
    assert.equal(entry.value, 'thr_parent');
  }
});

test('a top-level thread and a model listing get no variable', async () => {
  const resolve = load({ top: { parentThreadId: null } }).get('claude-code');
  assert.deepEqual(await resolve({ threadId: 'top', projectId: 'p', hostId: 'h' }), []);
  assert.deepEqual(await resolve({ threadId: null, projectId: null, hostId: 'h' }), []);
});
