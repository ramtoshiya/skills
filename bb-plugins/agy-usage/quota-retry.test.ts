import { describe, expect, it, vi } from "vitest";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import {
  createFakePluginHost,
  experimental_scanPublicSdkOnly,
  makeQueueEntry,
  makeThreadResponse,
} from "@get-bb/plugin-sdk/testing";
import {
  ACP_ANTIGRAVITY_PROVIDER_ID,
  JITTER_MAX_MS,
  JITTER_MIN_MS,
  QUOTA_RETRY_CANCEL,
  QUOTA_RETRY_STATUS,
  RESUME_MESSAGE_TEXT,
  computeJitterMs,
  formatDuration,
  parseQuotaLimitMessage,
  parseResetDurationMs,
  registerQuotaRetry,
} from "./quota-retry";

const OBSERVED_QUOTA_TEXT =
  "\n⚠ Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 2h24m2s.\n";

const BASE_NOW = Date.UTC(2026, 11, 19, 8, 0, 0);

type QueuedRow = ReturnType<typeof makeQueueEntry>;

function makeHost(options: {
  now?: number;
  random?: number;
  settings?: Record<string, unknown>;
  initialThreads?: Record<string, ReturnType<typeof makeThreadResponse>>;
  initialQueue?: Record<string, QueuedRow[]>;
  deleteThrowsNotFound?: boolean;
} = {}) {
  let clock = options.now ?? BASE_NOW;
  const randomSample = options.random ?? 0.5;
  let seq = 0;
  const queues = new Map<string, QueuedRow[]>(
    Object.entries(options.initialQueue ?? {}).map(([id, rows]) => [id, [...rows]]),
  );
  const threads = new Map<string, ReturnType<typeof makeThreadResponse>>(
    Object.entries(options.initialThreads ?? {}),
  );

  const send = vi.fn(async (args: {
    threadId: string;
    mode: string;
    input: unknown[];
    sendAt?: number;
    originPluginId?: string;
  }) => {
    const id = `q_${++seq}`;
    const entry = makeQueueEntry({
      id,
      threadId: args.threadId,
      state: args.sendAt !== undefined ? "scheduled" : "queued",
      sendAt: args.sendAt ?? null,
      origin: "plugin",
      originPluginId: args.originPluginId ?? "agy-usage",
    });
    const list = queues.get(args.threadId) ?? [];
    list.push(entry);
    queues.set(args.threadId, list);
    return { ok: true as const, delivery: "queued" as const, queuedMessage: entry };
  });

  const deleteQueued = vi.fn(async (args: { threadId: string; queuedMessageId: string }) => {
    if (options.deleteThrowsNotFound) {
      throw Object.assign(new Error("Queued message not found"), { status: 404, code: "not_found" });
    }
    const list = queues.get(args.threadId) ?? [];
    queues.set(
      args.threadId,
      list.filter((row) => row.id !== args.queuedMessageId),
    );
    return { ok: true as const };
  });

  const listQueued = vi.fn(async (args: { threadId: string }) => [
    ...(queues.get(args.threadId) ?? []),
  ]);

  const getThread = vi.fn(async (args: { threadId: string }) => {
    const thread = threads.get(args.threadId);
    if (!thread) {
      throw Object.assign(new Error("Thread not found"), { status: 404, code: "not_found" });
    }
    return thread;
  });

  const host = createFakePluginHost({
    pluginId: "agy-usage",
    settings: options.settings,
    sdk: {
      threads: {
        send,
        get: getThread,
        queuedMessages: {
          list: listQueued,
          delete: deleteQueued,
        },
      },
    },
  } as never);

  const register = (api = host.bb) =>
    registerQuotaRetry(api, {
      now: () => clock,
      random: () => randomSample,
    });

  register();

  const agyThread = (overrides: Partial<ReturnType<typeof makeThreadResponse>> = {}) => {
    const thread = makeThreadResponse({
      id: "thr_agy",
      providerId: ACP_ANTIGRAVITY_PROVIDER_ID,
      archivedAt: null,
      deletedAt: null,
      ...overrides,
    });
    threads.set(thread.id, thread);
    return thread;
  };

  return {
    host,
    register,
    queues,
    threads,
    send,
    deleteQueued,
    listQueued,
    getThread,
    agyThread,
    advanceClock: (ms: number) => {
      clock += ms;
    },
    setRowState: (threadId: string, queuedMessageId: string, state: QueuedRow["state"]) => {
      const list = queues.get(threadId) ?? [];
      queues.set(
        threadId,
        list.map((row) => (row.id === queuedMessageId ? { ...row, state } : row)),
      );
    },
    async runIdle(thread: ReturnType<typeof makeThreadResponse>, lastAssistantText: string | null) {
      await host.harness.behavior.emitThreadEvent("thread.idle", { thread, lastAssistantText });
    },
    async runActive(thread: ReturnType<typeof makeThreadResponse>) {
      await host.harness.behavior.emitThreadEvent("thread.active", { thread });
    },
    async runDispatched(threadId: string, queuedMessageId: string) {
      await host.harness.behavior.emitThreadEvent("message.dispatched", {
        entry: makeQueueEntry({ id: queuedMessageId, threadId }),
      });
    },
    async runCancelled(threadId: string, queuedMessageId: string) {
      await host.harness.behavior.emitThreadEvent("message.cancelled", {
        entry: makeQueueEntry({ id: queuedMessageId, threadId }),
      });
    },
  };
}

describe("parseResetDurationMs", () => {
  it.each([
    ["2h24m2s", ((2 * 3600) + (24 * 60) + 2) * 1000],
    ["45m", 45 * 60 * 1000],
    ["30s", 30 * 1000],
    ["1h5s", 3605 * 1000],
    ["1h 5m 10s", ((1 * 3600) + (5 * 60) + 10) * 1000],
    ["1d2h", ((24 * 3600) + (2 * 3600)) * 1000],
  ])("parses %s", (raw, expected) => {
    expect(parseResetDurationMs(raw)).toBe(expected);
  });

  it.each(["", "   ", "0s", "0h0m", "5s2m", "2h3h", "soon", "-5m", "2m ago"])(
    "rejects %j",
    (raw) => {
      expect(parseResetDurationMs(raw)).toBeNull();
    },
  );
});

describe("parseQuotaLimitMessage", () => {
  it("matches the observed Antigravity quota message with surrounding newlines", () => {
    expect(parseQuotaLimitMessage(OBSERVED_QUOTA_TEXT)).toEqual({
      resetMs: 8_642_000,
      rawDuration: "2h24m2s",
      matchedText: "⚠ Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 2h24m2s.",
    });
  });

  it("matches variants without the warning glyph and with short durations", () => {
    expect(parseQuotaLimitMessage("Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 45m.")?.resetMs).toBe(2_700_000);
    expect(parseQuotaLimitMessage("⚠ Individual quota reached. Resets in 30s.")?.resetMs).toBe(30_000);
    expect(parseQuotaLimitMessage("⚠\uFE0F Individual quota reached. Resets in 1h5m")?.resetMs).toBe(3_900_000);
  });

  it("ignores normal replies, quoted multi-line explanations, and missing durations", () => {
    expect(parseQuotaLimitMessage("Done! All tests pass.")).toBeNull();
    expect(parseQuotaLimitMessage("Here is what it printed: ⚠ Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 2h24m2s.")).toBeNull();
    expect(
      parseQuotaLimitMessage(
        "Summary:\n⚠ Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 2h24m2s.\nNext steps follow.",
      ),
    ).toBeNull();
    expect(parseQuotaLimitMessage("⚠ Individual quota reached. Please upgrade your subscription.")).toBeNull();
    expect(parseQuotaLimitMessage("⚠ Individual quota reached. Resets in 0s.")).toBeNull();
  });
});

describe("computeJitterMs and formatDuration", () => {
  it("bounds jitter to [5s, 30s]", () => {
    expect(computeJitterMs(() => 0)).toBe(JITTER_MIN_MS);
    expect(computeJitterMs(() => 1)).toBe(JITTER_MAX_MS);
    expect(computeJitterMs(() => -5)).toBe(JITTER_MIN_MS);
    expect(computeJitterMs(() => 5)).toBe(JITTER_MAX_MS);
    const mid = computeJitterMs(() => 0.5);
    expect(mid).toBeGreaterThanOrEqual(JITTER_MIN_MS);
    expect(mid).toBeLessThanOrEqual(JITTER_MAX_MS);
  });

  it("formats durations concisely", () => {
    expect(formatDuration(8_642_000)).toBe("2h24m2s");
    expect(formatDuration(2_700_000)).toBe("45m");
    expect(formatDuration(30_000)).toBe("30s");
    expect(formatDuration(0)).toBe("0s");
  });
});

describe("registerQuotaRetry", () => {
  it("schedules a durable Continue. retry with reset + jitter on acp-antigravity quota idle", async () => {
    const ctx = makeHost({ random: 0 });
    try {
      const thread = ctx.agyThread();
      await ctx.runIdle(thread, OBSERVED_QUOTA_TEXT);

      const expectedSendAt = BASE_NOW + 8_642_000 + JITTER_MIN_MS;
      expect(ctx.send).toHaveBeenCalledTimes(1);
      expect(ctx.send).toHaveBeenCalledWith({
        threadId: "thr_agy",
        mode: "queue-if-active",
        input: [{ type: "text", text: RESUME_MESSAGE_TEXT, mentions: [] }],
        sendAt: expectedSendAt,
        originPluginId: "agy-usage",
      });

      const status = await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, {});
      expect(status).toEqual({
        entries: [{
          phase: "pending",
          threadId: "thr_agy",
          queuedMessageId: "q_1",
          attempt: 1,
          resetMs: 8_642_000,
          jitterMs: JITTER_MIN_MS,
          scheduledAt: BASE_NOW,
          sendAt: expectedSendAt,
          reason: "Antigravity quota reset in 2h24m2s (attempt 1/4)",
        }],
      });

      const cli = await ctx.host.harness.behavior.runCli(["status", "--json"]);
      expect(cli.exitCode).toBe(0);
      expect(JSON.parse(cli.stdout)).toEqual(status);
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("ignores non-antigravity threads and non-quota messages", async () => {
    const ctx = makeHost();
    try {
      await ctx.runIdle(makeThreadResponse({ id: "thr_cc", providerId: "claude-code" }), OBSERVED_QUOTA_TEXT);
      await ctx.runIdle(ctx.agyThread(), "Everything is working.");
      await ctx.runIdle(ctx.agyThread(), null);
      expect(ctx.send).not.toHaveBeenCalled();
      expect(await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, {})).toEqual({ entries: [] });
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("respects quotaRetryEnabled and maximumWait settings", async () => {
    const ctx = makeHost({ settings: { quotaRetryEnabled: false } });
    try {
      await ctx.runIdle(ctx.agyThread(), OBSERVED_QUOTA_TEXT);
      expect(ctx.send).not.toHaveBeenCalled();

      await ctx.host.harness.behavior.setSettings({ quotaRetryEnabled: true, maximumWait: "6 hours" });
      await ctx.runIdle(ctx.agyThread(), "⚠ Individual quota reached. Resets in 6h1m.");
      expect(ctx.send).not.toHaveBeenCalled();
      const skipped = await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" });
      expect((skipped as { entries: Array<{ phase: string; reason: string }> }).entries[0]).toMatchObject({
        phase: "skipped",
        reason: "Reset in 6h1m exceeds maximumWait (6 hours)",
      });

      await ctx.runIdle(ctx.agyThread(), "⚠ Individual quota reached. Resets in 6h.");
      expect(ctx.send).toHaveBeenCalledTimes(1);

      await ctx.host.harness.behavior.setSettings({ maximumWait: "24 hours" });
      await ctx.runIdle(ctx.agyThread({ id: "thr_10h" }), "⚠ Individual quota reached. Resets in 10h.");
      expect(ctx.send).toHaveBeenCalledTimes(2);
      await ctx.runIdle(ctx.agyThread({ id: "thr_25h" }), "⚠ Individual quota reached. Resets in 25h.");
      expect(ctx.send).toHaveBeenCalledTimes(2);

      await ctx.host.harness.behavior.setSettings({ maximumWait: "No limit" });
      await ctx.runIdle(ctx.agyThread({ id: "thr_48h" }), "⚠ Individual quota reached. Resets in 48h.");
      expect(ctx.send).toHaveBeenCalledTimes(3);
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("replaces an existing pending retry when another quota idle arrives", async () => {
    const ctx = makeHost({ random: 0 });
    try {
      const thread = ctx.agyThread();
      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 45m.");
      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");

      expect(ctx.deleteQueued).toHaveBeenCalledWith({ threadId: "thr_agy", queuedMessageId: "q_1" });
      expect(ctx.send).toHaveBeenCalledTimes(2);
      const status = await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" }) as {
        entries: Array<{ phase: string; queuedMessageId: string; attempt: number; sendAt: number }>;
      };
      expect(status.entries).toHaveLength(1);
      expect(status.entries[0]).toMatchObject({
        phase: "pending",
        queuedMessageId: "q_2",
        attempt: 1,
        sendAt: BASE_NOW + 1_800_000 + JITTER_MIN_MS,
      });
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("cancels a pending retry when a manual turn starts, on non-quota idle, or on archive/delete", async () => {
    const ctx = makeHost();
    try {
      const thread = ctx.agyThread();

      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      await ctx.runActive(thread);
      expect(ctx.deleteQueued).toHaveBeenCalledWith({ threadId: "thr_agy", queuedMessageId: "q_1" });
      expect(await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" })).toEqual({ entries: [] });

      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      await ctx.runIdle(thread, "Manual reply completed.");
      expect(ctx.deleteQueued).toHaveBeenCalledWith({ threadId: "thr_agy", queuedMessageId: "q_2" });
      expect(await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" })).toEqual({ entries: [] });

      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      await ctx.host.harness.behavior.emitThreadEvent("thread.archived", { thread });
      expect(ctx.deleteQueued).toHaveBeenCalledWith({ threadId: "thr_agy", queuedMessageId: "q_3" });
      expect(await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" })).toEqual({ entries: [] });

      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      await ctx.host.harness.behavior.emitThreadEvent("thread.deleted", { thread });
      expect(ctx.deleteQueued).toHaveBeenCalledWith({ threadId: "thr_agy", queuedMessageId: "q_4" });
      expect(await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" })).toEqual({ entries: [] });
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("clears pending retry when the queued message is cancelled by the user or thread fails", async () => {
    const ctx = makeHost();
    try {
      const thread = ctx.agyThread();
      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      await ctx.runCancelled("thr_agy", "q_1");
      expect(await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" })).toEqual({ entries: [] });

      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      await ctx.host.harness.behavior.emitThreadEvent("thread.failed", { thread, error: "boom" });
      expect(await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" })).toEqual({ entries: [] });
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("keeps attempt counting when thread.active fires while our retry is claimed", async () => {
    const ctx = makeHost();
    try {
      const thread = ctx.agyThread();
      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      ctx.setRowState("thr_agy", "q_1", "claimed");
      await ctx.runActive(thread);
      expect(ctx.deleteQueued).not.toHaveBeenCalled();

      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      const status = await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" }) as {
        entries: Array<{ phase: string; attempt: number }>;
      };
      expect(status.entries[0]).toMatchObject({ phase: "pending", attempt: 2 });
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("stops after maxRetries (4) consecutive quota stalls", async () => {
    const ctx = makeHost();
    try {
      const thread = ctx.agyThread();
      for (let attempt = 1; attempt <= 4; attempt += 1) {
        await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
        expect(ctx.send).toHaveBeenCalledTimes(attempt);
        await ctx.runDispatched("thr_agy", `q_${attempt}`);
        await ctx.runActive(thread);
        ctx.advanceClock(1_860_000);
      }

      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");
      expect(ctx.send).toHaveBeenCalledTimes(4);
      const status = await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_STATUS, { threadId: "thr_agy" }) as {
        entries: Array<{ phase: string; reason: string; attempt: number }>;
      };
      expect(status.entries[0]).toMatchObject({
        phase: "skipped",
        attempt: 5,
        reason: "Maximum automatic retries (4) reached",
      });
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("persists pending retries across reload and reconciles stale or archived entries", async () => {
    const ctx = makeHost();
    let activeHost = ctx.host;
    try {
      const liveThread = ctx.agyThread({ id: "thr_live" });
      const staleThread = ctx.agyThread({ id: "thr_stale" });
      const archivedThread = ctx.agyThread({ id: "thr_arch" });

      await ctx.runIdle(liveThread, "⚠ Individual quota reached. Resets in 30m.");
      await ctx.runIdle(staleThread, "⚠ Individual quota reached. Resets in 30m.");
      await ctx.runIdle(archivedThread, "⚠ Individual quota reached. Resets in 30m.");

      activeHost = await ctx.host.harness.lifecycle.reload((api) => ctx.register(api));
      ctx.queues.set("thr_stale", []);
      ctx.threads.set("thr_arch", makeThreadResponse({
        id: "thr_arch",
        providerId: ACP_ANTIGRAVITY_PROVIDER_ID,
        archivedAt: BASE_NOW + 1000,
      }));

      const svc = activeHost.harness.behavior.runService("quota-retry-reconcile");
      await svc.done;

      const status = await activeHost.harness.behavior.callRpc(QUOTA_RETRY_STATUS, {}) as {
        entries: Array<{ threadId: string; phase: string }>;
      };
      expect(status.entries.map((entry) => entry.threadId)).toEqual(["thr_live"]);
      expect(ctx.deleteQueued).toHaveBeenCalledWith({ threadId: "thr_arch", queuedMessageId: "q_3" });
    } finally {
      await activeHost.harness.lifecycle.dispose();
    }
  });

  it("supports idempotent cancel via RPC and CLI and tolerates 404 on queued row delete", async () => {
    const ctx = makeHost({ deleteThrowsNotFound: true });
    try {
      const thread = ctx.agyThread();
      await ctx.runIdle(thread, "⚠ Individual quota reached. Resets in 30m.");

      const first = await ctx.host.harness.behavior.callRpc(QUOTA_RETRY_CANCEL, { threadId: "thr_agy" });
      expect(first).toEqual({ cancelled: true, threadId: "thr_agy", queuedMessageId: "q_1" });

      const second = await ctx.host.harness.behavior.runCli(["cancel", "thr_agy", "--json"]);
      expect(second.exitCode).toBe(0);
      expect(JSON.parse(second.stdout)).toEqual({
        cancelled: false,
        threadId: "thr_agy",
        queuedMessageId: null,
      });
    } finally {
      await ctx.host.harness.lifecycle.dispose();
    }
  });

  it("uses only public SDK imports and no private @bb/* dependencies", () => {
    const root = dirname(fileURLToPath(import.meta.url));
    const scan = experimental_scanPublicSdkOnly(root);
    expect(scan.violations).toEqual([]);
    expect(scan.privateDependencies).toEqual([]);
  });
});
