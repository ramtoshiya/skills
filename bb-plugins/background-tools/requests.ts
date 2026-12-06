import { randomUUID } from "node:crypto";
import { access, appendFile, readFile, rm } from "node:fs/promises";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { z } from "zod";
import type { MoveResult } from "./result.ts";

const POLL_MS = 20;

const answerSchema = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("moved"), tools: z.array(z.string()) }),
  z.object({ kind: z.literal("nothing") }),
  z.object({ kind: z.literal("refused"), tools: z.array(z.string()) }),
]);

async function readAnswer(path: string): Promise<MoveResult | null> {
  try {
    return answerSchema.safeParse(JSON.parse(await readFile(path, "utf8"))).data ?? null;
  } catch {
    return null;
  }
}

export async function askSession(storage: string, timeoutMs = 5_000): Promise<MoveResult> {
  const requests = join(storage, "background-requests");
  if (!(await access(requests).then(() => true, () => false))) return { kind: "no-session" };
  const id = randomUUID();
  const answerPath = join(storage, `background-answer-${id}`);
  const deadline = Date.now() + timeoutMs;
  await appendFile(requests, `${id}\n`);
  let answer = await readAnswer(answerPath);
  while (answer === null && Date.now() < deadline) {
    await delay(POLL_MS);
    answer = await readAnswer(answerPath);
  }
  await rm(answerPath, { force: true });
  return answer ?? { kind: "no-session" };
}
