import { chmod, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, expect, it } from "vitest";
import { createFakePluginHost } from "@get-bb/plugin-sdk/testing";
import plugin from "./server";

const GET = "provider-usage.v1.getResource";
const LIST = "provider-usage.v1.listResources";

const signedIn = JSON.stringify({
  status: "SUCCESS",
  account: { email: "person@example.com" },
  command: {
    name: "usage",
    data: {
      groups: [
        {
          name: "Gemini Models",
          buckets: [
            { id: "gemini-weekly", window: "weekly", remaining_fraction: 0.9828886389732361, reset_time: "2026-12-26T02:29:56Z" },
            { id: "gemini-5h", window: "5h", remaining_fraction: 0.951554536819458, reset_time: "2026-12-19T07:29:56Z" },
          ],
        },
        {
          name: "Claude and GPT models",
          buckets: [
            { id: "3p-weekly", window: "weekly", remaining_fraction: 0.98, reset_time: "2026-12-26T02:30:13Z" },
            { id: "3p-5h", window: "5h", remaining_fraction: 1 },
          ],
        },
      ],
    },
  },
});

let dir: string;
let saved: { PATH?: string; HOME?: string };

beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), "agy-usage-"));
  await mkdir(join(dir, "bin"));
  saved = { PATH: process.env.PATH, HOME: process.env.HOME };
  process.env.PATH = `${join(dir, "bin")}:/usr/bin:/bin`;
  process.env.HOME = dir;
});

afterEach(async () => {
  process.env.PATH = saved.PATH;
  process.env.HOME = saved.HOME;
  await rm(dir, { recursive: true, force: true });
});

async function fakeAgy(stdout: string, stderr = "", exitCode = 0, location = join(dir, "bin")) {
  await mkdir(location, { recursive: true });
  await writeFile(join(dir, "stdout"), stdout);
  await writeFile(join(dir, "stderr"), stderr);
  const script = `#!/bin/sh\necho run >> "${dir}/runs"\ncat "${dir}/stdout"\ncat "${dir}/stderr" >&2\nexit ${exitCode}\n`;
  await writeFile(join(location, "agy"), script);
  await chmod(join(location, "agy"), 0o755);
}

const runs = () => readFile(join(dir, "runs"), "utf8").then((text) => text.split("\n").filter(Boolean).length, () => 0);

async function withPlugin(test: (call: (method: string, input: unknown) => Promise<any>) => Promise<void>) {
  const host = createFakePluginHost({
    sdk: {
      system: { config: async () => ({ primaryHostId: "host_mac" }) },
      hosts: { list: async () => [{ id: "host_other", name: "Other" }, { id: "host_mac", name: "Mac" }] },
    },
  } as never);
  try {
    plugin(host.bb);
    await test((method, input) => host.harness.callRpc(method, input));
  } finally {
    await host.harness.lifecycle.dispose();
  }
}

it("lists one Antigravity resource on the primary host", () => withPlugin(async (call) => {
  expect(await call(LIST, {})).toEqual({
    resources: [{
      accountKey: null,
      id: "antigravity",
      providerId: "acp-antigravity",
      label: "Antigravity",
      scope: { kind: "host", hostId: "host_mac", hostName: "Mac" },
    }],
  });
}));

it("reports Gemini windows and third-party windows that have a reset time", () => withPlugin(async (call) => {
  await fakeAgy(signedIn);
  const result = await call(GET, { resourceId: "antigravity", refresh: false });
  expect(result.usage).toEqual({
    status: "ok",
    plan: null,
    accountEmail: null,
    planLabel: null,
    windows: [
      { kind: "custom", id: "gemini-5h", label: "5h Gemini", usedPercent: 4.8, resetsAt: "2026-12-19T07:29:56Z", model: "Gemini", cost: null },
      { kind: "custom", id: "gemini-weekly", label: "7d Gemini", usedPercent: 1.7, resetsAt: "2026-12-26T02:29:56Z", model: "Gemini", cost: null },
      { kind: "custom", id: "3p-weekly", label: "7d 3P Claude and GPT", usedPercent: 2, resetsAt: "2026-12-26T02:30:13Z", model: "Claude and GPT", cost: null },
    ],
  });
  expect(result.observedAt).toEqual(expect.any(Number));
  expect(JSON.stringify(result)).not.toContain("@");
}));

it("finds agy in ~/.local/bin when PATH lacks it", () => withPlugin(async (call) => {
  await fakeAgy(signedIn, "", 0, join(dir, ".local", "bin"));
  expect((await call(GET, { resourceId: "antigravity", refresh: false })).usage.status).toBe("ok");
}));

it("reuses a reading for a minute unless asked to refresh", () => withPlugin(async (call) => {
  await fakeAgy(signedIn);
  await call(GET, { resourceId: "antigravity", refresh: false });
  await call(GET, { resourceId: "antigravity", refresh: false });
  expect(await runs()).toBe(1);
  await call(GET, { resourceId: "antigravity", refresh: true });
  expect(await runs()).toBe(2);
}));

it.each([
  ["missing", null, "not_installed"],
  ["signed out", { stdout: "", stderr: "Error: Please sign in to view account usage.", exitCode: 1 }, "unauthenticated"],
  ["failing", { stdout: "", stderr: "boom", exitCode: 2 }, "error"],
  ["unreadable", { stdout: "not json", stderr: "", exitCode: 0 }, "error"],
] as const)("reports %s agy as a usage status", (_, agy, status) => withPlugin(async (call) => {
  if (agy) await fakeAgy(agy.stdout, agy.stderr, agy.exitCode);
  const result = await call(GET, { resourceId: "antigravity", refresh: false });
  expect(result.usage.status).toBe(status);
  expect(result.observedAt).toBeNull();
}));

it("rejects an unknown resource", () => withPlugin(async (call) => {
  await expect(call(GET, { resourceId: "other", refresh: false })).rejects.toThrow();
}));
