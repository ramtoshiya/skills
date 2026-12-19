import { execFile } from "node:child_process";
import { access, constants } from "node:fs/promises";
import { homedir } from "node:os";
import { delimiter, join } from "node:path";
import { z } from "zod";
import type { Usage, UsageWindow } from "./contract";

const account = { plan: null, accountEmail: null, planLabel: null } as const;

const AgyUsageOutput = z.object({
  command: z.object({
    data: z.object({
      groups: z.array(z.object({
        name: z.string().min(1),
        buckets: z.array(z.object({
          id: z.string().min(1),
          window: z.string().min(1),
          remaining_fraction: z.number(),
          reset_time: z.string().min(1).nullable().optional(),
        })),
      })),
    }),
  }),
});

const WINDOW_LABEL: Record<string, string> = { "5h": "5h", weekly: "7d" };
const WINDOW_ORDER = ["5h", "weekly"];
const THIRD_PARTY_PREFIX = "3p-";
const RUN_TIMEOUT_MS = 30_000;

export async function findAgy(): Promise<string | null> {
  const dirs = [...(process.env.PATH ?? "").split(delimiter).filter(Boolean), join(homedir(), ".local", "bin")];
  for (const dir of dirs) {
    const candidate = join(dir, "agy");
    if (await access(candidate, constants.X_OK).then(() => true, () => false)) return candidate;
  }
  return null;
}

export async function readAgyUsage(): Promise<Usage> {
  const agy = await findAgy();
  if (agy === null) return { status: "not_installed", ...account };
  const run = await new Promise<{ failed: boolean; stdout: string; stderr: string }>((resolve) => {
    execFile(agy, ["usage", "--json"], { timeout: RUN_TIMEOUT_MS, maxBuffer: 1 << 20 }, (error, stdout, stderr) => {
      resolve({ failed: error !== null, stdout, stderr });
    });
  });
  if (run.failed) {
    return /sign in/i.test(run.stderr)
      ? { status: "unauthenticated", ...account }
      : { status: "error", message: "agy usage failed. Run `agy usage` in a terminal to see why.", ...account };
  }
  const parsed = AgyUsageOutput.safeParse(parseJson(run.stdout));
  if (!parsed.success) return { status: "error", message: "agy usage returned output in an unknown format.", ...account };
  return { status: "ok", windows: toWindows(parsed.data.command.data.groups), ...account };
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function toWindows(groups: z.infer<typeof AgyUsageOutput>["command"]["data"]["groups"]): UsageWindow[] {
  return groups.flatMap((group) => {
    const family = group.name.replace(/\s+models$/i, "");
    return group.buckets
      .filter((bucket) => !bucket.id.startsWith(THIRD_PARTY_PREFIX) || bucket.reset_time)
      .sort((a, b) => rank(a.window) - rank(b.window))
      .map((bucket) => ({
        kind: "custom" as const,
        id: bucket.id,
        label: `${WINDOW_LABEL[bucket.window] ?? bucket.window} ${bucket.id.startsWith(THIRD_PARTY_PREFIX) ? "3P " : ""}${family}`,
        usedPercent: Math.round(Math.min(100, Math.max(0, (1 - bucket.remaining_fraction) * 100)) * 10) / 10,
        resetsAt: bucket.reset_time ?? null,
        model: family,
        cost: null,
      }));
  });
}

function rank(window: string): number {
  const index = WINDOW_ORDER.indexOf(window);
  return index === -1 ? WINDOW_ORDER.length : index;
}
