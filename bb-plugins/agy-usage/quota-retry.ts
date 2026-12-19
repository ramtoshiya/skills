import {
  PluginCliError,
  cliCommand,
  defineCli,
  defineRpcContract,
  type BbPluginApi,
} from "@get-bb/plugin-sdk";
import { z } from "zod";

export const ACP_ANTIGRAVITY_PROVIDER_ID = "acp-antigravity";
export const RESUME_MESSAGE_TEXT = "Continue.";
export const DEFAULT_MAX_RETRIES = 4;
export const DEFAULT_MAXIMUM_WAIT = "6 hours";
export const JITTER_MIN_MS = 5_000;
export const JITTER_MAX_MS = 30_000;
export const KV_PREFIX = "quota-retry:";

export const QUOTA_RETRY_STATUS = "quota-retry.v1.status";
export const QUOTA_RETRY_CANCEL = "quota-retry.v1.cancel";

export const MAXIMUM_WAIT_OPTIONS = ["6 hours", "24 hours", "No limit"] as const;
export type MaximumWaitOption = (typeof MAXIMUM_WAIT_OPTIONS)[number];

const MAXIMUM_WAIT_MS: Record<MaximumWaitOption, number | null> = {
  "6 hours": 6 * 60 * 60 * 1_000,
  "24 hours": 24 * 60 * 60 * 1_000,
  "No limit": null,
};

const MaximumWaitOptionSchema = z.enum(MAXIMUM_WAIT_OPTIONS);

const QUOTA_LIMIT_MESSAGE_RE =
  /^(?:⚠\uFE0F?\s*)?Individual quota reached\.[^\r\n]*?\bResets in\s+([^\r\n]+?)\.?$/i;
const RESET_DURATION_RE =
  /^(?:(\d+)d)?\s*(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+)s)?$/i;

const ACTIVE_QUEUE_WAIT_STATES = new Set(["queued", "scheduled", "waiting"]);

export interface QuotaLimitMatch {
  resetMs: number;
  rawDuration: string;
  matchedText: string;
}

const PendingRetryStateSchema = z.object({
  phase: z.literal("pending"),
  threadId: z.string().min(1),
  queuedMessageId: z.string().min(1),
  attempt: z.number().int().positive(),
  resetMs: z.number().int().positive(),
  jitterMs: z.number().int().nonnegative(),
  scheduledAt: z.number().int().nonnegative(),
  sendAt: z.number().int().nonnegative(),
  reason: z.string().min(1),
});

const DispatchedRetryStateSchema = z.object({
  phase: z.literal("dispatched"),
  threadId: z.string().min(1),
  queuedMessageId: z.string().min(1).nullable(),
  attempt: z.number().int().positive(),
  dispatchedAt: z.number().int().nonnegative(),
});

const SkippedRetryStateSchema = z.object({
  phase: z.literal("skipped"),
  threadId: z.string().min(1),
  reason: z.string().min(1),
  at: z.number().int().nonnegative(),
  resetMs: z.number().int().positive(),
  attempt: z.number().int().positive(),
});

export const ThreadRetryStateSchema = z.discriminatedUnion("phase", [
  PendingRetryStateSchema,
  DispatchedRetryStateSchema,
  SkippedRetryStateSchema,
]);
export type ThreadRetryState = z.infer<typeof ThreadRetryStateSchema>;

export const quotaRetryContract = defineRpcContract({
  [QUOTA_RETRY_STATUS]: {
    input: z.object({ threadId: z.string().min(1).optional() }).strict(),
    output: z.object({ entries: z.array(ThreadRetryStateSchema) }),
  },
  [QUOTA_RETRY_CANCEL]: {
    input: z.object({ threadId: z.string().min(1) }).strict(),
    output: z.object({
      cancelled: z.boolean(),
      threadId: z.string().min(1),
      queuedMessageId: z.string().min(1).nullable(),
    }),
  },
});

export interface QuotaRetryOptions {
  now?: () => number;
  random?: () => number;
}

export function parseResetDurationMs(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const match = RESET_DURATION_RE.exec(trimmed);
  if (!match) return null;
  const [, days, hours, minutes, seconds] = match;
  if (!days && !hours && !minutes && !seconds) return null;
  const totalSeconds =
    Number(days ?? 0) * 86_400 +
    Number(hours ?? 0) * 3_600 +
    Number(minutes ?? 0) * 60 +
    Number(seconds ?? 0);
  const ms = totalSeconds * 1_000;
  return Number.isSafeInteger(ms) && ms > 0 ? ms : null;
}

export function parseQuotaLimitMessage(text: string): QuotaLimitMatch | null {
  const trimmed = text.trim();
  if (!trimmed || /[\r\n]/.test(trimmed)) return null;
  const match = QUOTA_LIMIT_MESSAGE_RE.exec(trimmed);
  if (!match) return null;
  const rawDuration = match[1].trim();
  const resetMs = parseResetDurationMs(rawDuration);
  if (resetMs === null) return null;
  return { resetMs, rawDuration, matchedText: trimmed };
}

export function maximumWaitToMs(option: string): number | null {
  const parsed = MaximumWaitOptionSchema.safeParse(option);
  return MAXIMUM_WAIT_MS[parsed.success ? parsed.data : DEFAULT_MAXIMUM_WAIT];
}

export function computeJitterMs(random: () => number): number {
  const sample = Math.min(1, Math.max(0, random()));
  const span = JITTER_MAX_MS - JITTER_MIN_MS;
  return JITTER_MIN_MS + Math.min(span, Math.floor(sample * (span + 1)));
}

export function formatDuration(ms: number): string {
  const totalSeconds = Math.max(0, Math.round(ms / 1_000));
  const days = Math.floor(totalSeconds / 86_400);
  const hours = Math.floor((totalSeconds % 86_400) / 3_600);
  const minutes = Math.floor((totalSeconds % 3_600) / 60);
  const seconds = totalSeconds % 60;
  const parts: string[] = [];
  if (days > 0) parts.push(`${days}d`);
  if (hours > 0) parts.push(`${hours}h`);
  if (minutes > 0) parts.push(`${minutes}m`);
  if (seconds > 0 || parts.length === 0) parts.push(`${seconds}s`);
  return parts.join("");
}

function kvKey(threadId: string): string {
  return `${KV_PREFIX}${threadId}`;
}

function isNotFoundError(error: unknown): boolean {
  if (!error || typeof error !== "object") return false;
  const candidate = error as { status?: unknown; code?: unknown; message?: unknown };
  if (candidate.status === 404 || candidate.code === "not_found") return true;
  if (typeof candidate.message === "string" && /not found|no longer exists/i.test(candidate.message)) {
    return true;
  }
  return false;
}

function formatStateLine(state: ThreadRetryState): string {
  switch (state.phase) {
    case "pending":
      return `${state.threadId}  pending  attempt=${state.attempt}  sendAt=${new Date(state.sendAt).toISOString()}  queued=${state.queuedMessageId}  ${state.reason}`;
    case "dispatched":
      return `${state.threadId}  dispatched  attempt=${state.attempt}  at=${new Date(state.dispatchedAt).toISOString()}`;
    case "skipped":
      return `${state.threadId}  skipped  attempt=${state.attempt}  at=${new Date(state.at).toISOString()}  ${state.reason}`;
  }
}

export function registerQuotaRetry(bb: BbPluginApi, options: QuotaRetryOptions = {}): void {
  const now = options.now ?? (() => Date.now());
  const random = options.random ?? (() => Math.random());

  const settings = bb.settings.define({
    quotaRetryEnabled: {
      type: "boolean",
      label: "Auto-retry Antigravity quota limits",
      default: true,
    },
    maximumWait: {
      type: "select",
      label: "Maximum quota retry wait",
      options: [...MAXIMUM_WAIT_OPTIONS],
      default: DEFAULT_MAXIMUM_WAIT,
    },
    maxRetries: {
      type: "number",
      label: "Maximum automatic retries per stall",
      experimental_schema: z.number().int().min(1).max(20),
      default: DEFAULT_MAX_RETRIES,
    },
  });

  const locks = new Map<string, Promise<void>>();
  const withThreadLock = <T>(threadId: string, fn: () => Promise<T>): Promise<T> => {
    const previous = locks.get(threadId) ?? Promise.resolve();
    const run = previous.then(fn, fn);
    const tail = run.then(() => undefined, () => undefined);
    locks.set(threadId, tail);
    tail.finally(() => {
      if (locks.get(threadId) === tail) locks.delete(threadId);
    });
    return run;
  };

  const readStateByKey = async (key: string): Promise<ThreadRetryState | null> => {
    const raw = await bb.storage.kv.get<unknown>(key);
    if (raw === undefined || raw === null) return null;
    const parsed = ThreadRetryStateSchema.safeParse(raw);
    return parsed.success ? parsed.data : null;
  };

  const readState = (threadId: string): Promise<ThreadRetryState | null> =>
    readStateByKey(kvKey(threadId));

  const listStates = async (threadId?: string): Promise<ThreadRetryState[]> => {
    if (threadId !== undefined) {
      const state = await readState(threadId);
      return state ? [state] : [];
    }
    const keys = await bb.storage.kv.list(KV_PREFIX);
    const states: ThreadRetryState[] = [];
    for (const key of keys) {
      const state = await readStateByKey(key);
      if (state) states.push(state);
    }
    return states.sort((a, b) => {
      const aTime = a.phase === "pending" ? a.sendAt : a.phase === "dispatched" ? a.dispatchedAt : a.at;
      const bTime = b.phase === "pending" ? b.sendAt : b.phase === "dispatched" ? b.dispatchedAt : b.at;
      return aTime - bTime;
    });
  };

  const writeState = (state: ThreadRetryState): Promise<void> =>
    bb.storage.kv.set(kvKey(state.threadId), state);

  const deleteState = (threadId: string): Promise<void> =>
    bb.storage.kv.delete(kvKey(threadId));

  const tryDeleteQueuedMessage = async (threadId: string, queuedMessageId: string): Promise<void> => {
    try {
      await bb.sdk.threads.queuedMessages.delete({ threadId, queuedMessageId });
    } catch (error) {
      if (!isNotFoundError(error)) {
        bb.log.warn(`failed to delete queued quota retry ${queuedMessageId} on ${threadId}: ${String(error)}`);
      }
    }
  };

  const cancelPendingLocked = async (
    threadId: string,
    existing: ThreadRetryState | null,
  ): Promise<{ cancelled: boolean; threadId: string; queuedMessageId: string | null }> => {
    if (!existing) {
      return { cancelled: false, threadId, queuedMessageId: null };
    }
    if (existing.phase === "pending") {
      await tryDeleteQueuedMessage(threadId, existing.queuedMessageId);
      await deleteState(threadId);
      return { cancelled: true, threadId, queuedMessageId: existing.queuedMessageId };
    }
    return { cancelled: false, threadId, queuedMessageId: null };
  };

  const cancelPending = (threadId: string) =>
    withThreadLock(threadId, async () => {
      const existing = await readState(threadId);
      return cancelPendingLocked(threadId, existing);
    });

  const handleIdle = (thread: { id: string; providerId: string; archivedAt: number | null; deletedAt: number | null }, lastAssistantText: string | null) =>
    withThreadLock(thread.id, async () => {
      if (thread.providerId !== ACP_ANTIGRAVITY_PROVIDER_ID) return;
      const existing = await readState(thread.id);

      if (thread.archivedAt !== null || thread.deletedAt !== null) {
        if (existing?.phase === "pending") {
          await tryDeleteQueuedMessage(thread.id, existing.queuedMessageId);
        }
        if (existing) await deleteState(thread.id);
        return;
      }

      const match = lastAssistantText === null ? null : parseQuotaLimitMessage(lastAssistantText);
      if (!match) {
        if (existing?.phase === "pending") {
          await tryDeleteQueuedMessage(thread.id, existing.queuedMessageId);
        }
        if (existing) await deleteState(thread.id);
        return;
      }

      const currentSettings = await settings.get();
      if (!currentSettings.quotaRetryEnabled) return;

      const maxRetries = currentSettings.maxRetries;
      const nextAttempt =
        existing?.phase === "dispatched"
          ? existing.attempt + 1
          : existing?.phase === "pending"
            ? existing.attempt
            : 1;

      if (existing?.phase === "pending") {
        await tryDeleteQueuedMessage(thread.id, existing.queuedMessageId);
      }

      const timestamp = now();
      if (nextAttempt > maxRetries) {
        const reason = `Maximum automatic retries (${maxRetries}) reached`;
        await writeState({
          phase: "skipped",
          threadId: thread.id,
          reason,
          at: timestamp,
          resetMs: match.resetMs,
          attempt: nextAttempt,
        });
        bb.log.warn(`skipped quota retry for ${thread.id}: ${reason}`);
        return;
      }

      const maxWaitMs = maximumWaitToMs(currentSettings.maximumWait);
      if (maxWaitMs !== null && match.resetMs > maxWaitMs) {
        const reason = `Reset in ${formatDuration(match.resetMs)} exceeds maximumWait (${currentSettings.maximumWait})`;
        await writeState({
          phase: "skipped",
          threadId: thread.id,
          reason,
          at: timestamp,
          resetMs: match.resetMs,
          attempt: nextAttempt,
        });
        bb.log.info(`skipped quota retry for ${thread.id}: ${reason}`);
        return;
      }

      const jitterMs = computeJitterMs(random);
      const sendAt = timestamp + match.resetMs + jitterMs;
      const reason = `Antigravity quota reset in ${match.rawDuration} (attempt ${nextAttempt}/${maxRetries})`;

      try {
        const result = await bb.sdk.threads.send({
          threadId: thread.id,
          mode: "queue-if-active",
          input: [{ type: "text", text: RESUME_MESSAGE_TEXT, mentions: [] }],
          sendAt,
          originPluginId: bb.pluginId,
        });
        if (result.delivery === "queued") {
          await writeState({
            phase: "pending",
            threadId: thread.id,
            queuedMessageId: result.queuedMessage.id,
            attempt: nextAttempt,
            resetMs: match.resetMs,
            jitterMs,
            scheduledAt: timestamp,
            sendAt,
            reason,
          });
          bb.log.info(`scheduled quota retry for ${thread.id} at ${new Date(sendAt).toISOString()} (${reason})`);
        } else {
          await writeState({
            phase: "dispatched",
            threadId: thread.id,
            queuedMessageId: null,
            attempt: nextAttempt,
            dispatchedAt: timestamp,
          });
          bb.log.info(`dispatched quota retry immediately for ${thread.id} (${reason})`);
        }
      } catch (error) {
        bb.log.warn(`failed to schedule quota retry for ${thread.id}: ${String(error)}`);
      }
    });

  const handleActive = (threadId: string) =>
    withThreadLock(threadId, async () => {
      const existing = await readState(threadId);
      if (!existing) return;
      if (existing.phase === "dispatched") return;
      if (existing.phase === "skipped") {
        await deleteState(threadId);
        return;
      }

      let queuedRowState: string | null = null;
      try {
        const queuedMessages = await bb.sdk.threads.queuedMessages.list({ threadId });
        const row = queuedMessages.find((item) => item.id === existing.queuedMessageId);
        queuedRowState = row ? row.state : null;
      } catch (error) {
        bb.log.warn(`failed to inspect queue for ${threadId} on active: ${String(error)}`);
        return;
      }

      if (queuedRowState === null || queuedRowState === "claimed") {
        await writeState({
          phase: "dispatched",
          threadId,
          queuedMessageId: existing.queuedMessageId,
          attempt: existing.attempt,
          dispatchedAt: now(),
        });
        return;
      }

      if (ACTIVE_QUEUE_WAIT_STATES.has(queuedRowState)) {
        await tryDeleteQueuedMessage(threadId, existing.queuedMessageId);
        await deleteState(threadId);
        bb.log.info(`cancelled pending quota retry for ${threadId}: another turn started`);
      }
    });

  const handleMessageDispatched = (threadId: string, queuedMessageId: string) =>
    withThreadLock(threadId, async () => {
      const existing = await readState(threadId);
      if (!existing || existing.phase !== "pending") return;
      if (existing.queuedMessageId !== queuedMessageId) return;
      await writeState({
        phase: "dispatched",
        threadId,
        queuedMessageId,
        attempt: existing.attempt,
        dispatchedAt: now(),
      });
    });

  const handleMessageCancelled = (threadId: string, queuedMessageId: string) =>
    withThreadLock(threadId, async () => {
      const existing = await readState(threadId);
      if (!existing || existing.phase !== "pending") return;
      if (existing.queuedMessageId !== queuedMessageId) return;
      await deleteState(threadId);
      bb.log.info(`cleared pending quota retry for ${threadId}: queued message ${queuedMessageId} was cancelled`);
    });

  const handleThreadRemoved = (threadId: string) =>
    withThreadLock(threadId, async () => {
      const existing = await readState(threadId);
      if (!existing) return;
      if (existing.phase === "pending") {
        await tryDeleteQueuedMessage(threadId, existing.queuedMessageId);
      }
      await deleteState(threadId);
    });

  const reconcile = async (): Promise<void> => {
    const states = await listStates();
    for (const state of states) {
      if (state.phase !== "pending") continue;
      await withThreadLock(state.threadId, async () => {
        const current = await readState(state.threadId);
        if (!current || current.phase !== "pending" || current.queuedMessageId !== state.queuedMessageId) {
          return;
        }
        let thread;
        try {
          thread = await bb.sdk.threads.get({ threadId: state.threadId });
        } catch (error) {
          if (isNotFoundError(error)) {
            await deleteState(state.threadId);
            return;
          }
          bb.log.warn(`failed to reconcile quota retry thread ${state.threadId}: ${String(error)}`);
          return;
        }
        if (thread.archivedAt !== null || thread.deletedAt !== null) {
          await tryDeleteQueuedMessage(state.threadId, current.queuedMessageId);
          await deleteState(state.threadId);
          return;
        }
        try {
          const queuedMessages = await bb.sdk.threads.queuedMessages.list({ threadId: state.threadId });
          const stillQueued = queuedMessages.some((item) => item.id === current.queuedMessageId);
          if (!stillQueued) {
            await deleteState(state.threadId);
          }
        } catch (error) {
          bb.log.warn(`failed to reconcile queued retry on ${state.threadId}: ${String(error)}`);
        }
      });
    }
  };

  bb.events.on("thread.idle", ({ thread, lastAssistantText }) => handleIdle(thread, lastAssistantText));
  bb.events.on("thread.active", ({ thread }) => {
    if (thread.providerId !== ACP_ANTIGRAVITY_PROVIDER_ID) return;
    return handleActive(thread.id);
  });
  bb.events.on("message.dispatched", ({ entry }) => handleMessageDispatched(entry.threadId, entry.id));
  bb.events.on("message.cancelled", ({ entry }) => handleMessageCancelled(entry.threadId, entry.id));
  bb.events.on("thread.archived", ({ thread }) => handleThreadRemoved(thread.id));
  bb.events.on("thread.deleted", ({ thread }) => handleThreadRemoved(thread.id));
  bb.events.on("thread.failed", ({ thread }) => {
    if (thread.providerId !== ACP_ANTIGRAVITY_PROVIDER_ID) return;
    return handleThreadRemoved(thread.id);
  });

  bb.background.service("quota-retry-reconcile", {
    async start(signal) {
      if (signal.aborted) return;
      await reconcile();
    },
  });

  bb.rpc.register(quotaRetryContract, {
    async [QUOTA_RETRY_STATUS]({ threadId }) {
      return { entries: await listStates(threadId) };
    },
    async [QUOTA_RETRY_CANCEL]({ threadId }) {
      return cancelPending(threadId);
    },
  }, {
    experimental_discoverable: true,
    experimental_description: "Inspect or cancel automatic quota-limit retries scheduled for acp-antigravity threads.",
  });

  bb.cli.register(defineCli({
    name: "agy-usage",
    summary: "Inspect and manage automatic Antigravity quota retries",
    commands: {
      status: cliCommand({
        summary: "Show scheduled or last recorded Antigravity quota retries",
        positionals: [{ name: "thread-id", description: "Thread ID to inspect (defaults to all threads)" }],
        options: {
          json: { type: "boolean", description: "Emit machine-readable JSON" },
        },
        async run(input) {
          const threadId = input.positionals["thread-id"];
          const entries = await listStates(threadId);
          if (input.options.json) {
            return { exitCode: 0, stdout: JSON.stringify({ entries }, null, 2) };
          }
          if (entries.length === 0) {
            return {
              exitCode: 0,
              stdout: threadId
                ? `No quota retry recorded for ${threadId}.`
                : "No quota retries recorded.",
            };
          }
          return { exitCode: 0, stdout: entries.map(formatStateLine).join("\n") };
        },
      }),
      cancel: cliCommand({
        summary: "Cancel a pending Antigravity quota retry",
        positionals: [{ name: "thread-id", description: "Thread ID whose pending retry to cancel", required: true }],
        options: {
          json: { type: "boolean", description: "Emit machine-readable JSON" },
        },
        async run(input, ctx) {
          const threadId = input.positionals["thread-id"];
          if (!threadId) {
            throw new PluginCliError("missing thread ID", {
              code: "missing_thread_id",
              hint: ctx.threadId
                ? `Pass ${ctx.threadId} explicitly: bb agy-usage cancel ${ctx.threadId}`
                : "Usage: bb agy-usage cancel <thread-id>",
            });
          }
          const result = await cancelPending(threadId);
          if (input.options.json) {
            return { exitCode: 0, stdout: JSON.stringify(result, null, 2) };
          }
          return {
            exitCode: 0,
            stdout: result.cancelled
              ? `Cancelled pending quota retry ${result.queuedMessageId} on ${threadId}.`
              : `No pending quota retry for ${threadId}.`,
          };
        },
      }),
    },
  }));
}
