import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(
	new URL("../../../plugins/ramtoshiya/skills/worker-routing/scripts/newest-model", import.meta.url),
);

const run = (args, input = "") => spawnSync(script, args, { encoding: "utf8", input });

const entry = (id, displayName) => ({ id, model: id, displayName, supportedReasoningEfforts: [] });
const catalog = (...entries) => JSON.stringify(entries);

test("prints the Claude family alias, which resolves to the newest model", () => {
	for (const args of [["fable"], ["sonnet", "claude-code"]]) {
		const result = run(args);
		assert.equal(result.status, 0, result.stderr);
		assert.equal(result.stdout, `${args[0]}\n`);
	}
});

test("prints the newest Gemini Helium or Neon ID from the catalog, whatever its version", () => {
	const listed = catalog(
		entry("gemini-4-neon", "Gemini Neon"),
		entry("gemini-5-neon", "Gemini Neon"),
		entry("gemini-pro-orchestrator-neon", "Orchestrator (Neon)"),
		entry("gemini-helium", "Gemini Helium"),
		entry("gemini-4-hydrogen", "Gemini Hydrogen"),
		entry("claude-opus-5-5", "Claude Opus 5.5"),
	);
	for (const [args, expected] of [
		[["neon"], "gemini-5-neon\n"],
		[["neon", "acp-antigravity"], "gemini-5-neon\n"],
		[["helium"], "gemini-helium\n"],
		[["helium", "acp-antigravity"], "gemini-helium\n"],
	]) {
		const result = run(args, listed);
		assert.equal(result.status, 0, result.stderr);
		assert.equal(result.stdout, expected);
	}
});

test("exits 1 with no output when the catalog lists no matching Gemini family", () => {
	const listed = catalog(entry("gemini-4-hydrogen", "Gemini Hydrogen"));
	for (const family of ["neon", "helium"]) {
		const result = run([family], listed);
		assert.equal(result.status, 1, family);
		assert.equal(result.stdout, "");
	}
});

test("exits 2 with no output when the catalog cannot be read", () => {
	for (const input of ["", "Error: provider unavailable", "{}"]) {
		const result = run(["neon"], input);
		assert.equal(result.status, 2, input);
		assert.equal(result.stdout, "");
	}
});

test("rejects a family outside Claude and Gemini, and a family on the other provider", () => {
	for (const args of [["sol"], ["opus", "acp-antigravity"], ["neon", "claude-code"], ["helium", "claude-code"]]) {
		const result = run(args, "[]");
		assert.equal(result.status, 2, args.join(" "));
		assert.equal(result.stdout, "");
	}
});
