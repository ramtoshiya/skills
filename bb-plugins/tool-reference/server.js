// Claude-family providers, because only Claude Code sessions run the learning store that reads the variable.
export const PROVIDERS = ['claude-code', 'claudex'];

export default function plugin(bb) {
  bb.agents.configure(() => ({ tools: [], skills: ['tool-reference'] }));
  for (const provider of PROVIDERS) {
    bb.providers.experimental_contributeEnv(provider, async ({ threadId }) => {
      if (threadId === null) return [];
      const { parentThreadId } = await bb.sdk.threads.get({ threadId });
      if (parentThreadId === null) return [];
      return [{
        name: 'TOOL_PARENT_THREAD_ID',
        value: parentThreadId,
        reason: 'Tell tool-neutral code that another thread started this one',
      }];
    });
  }
}
