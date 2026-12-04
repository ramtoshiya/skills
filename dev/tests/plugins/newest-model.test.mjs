import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(
	new URL("../../../plugins/ramtoshiya/skills/worker-routing/scripts/newest-model", import.meta.url),
);

const run = (...args) => spawnSync(script, args, { encoding: "utf8" });

test("prints the Claude family alias, which resolves to the newest model", () => {
	const result = run("fable");
	assert.equal(result.status, 0, result.stderr);
	assert.equal(result.stdout, "fable\n");
});

test("prints nothing for a family outside Claude", () => {
	const result = run("sol");
	assert.equal(result.status, 2);
	assert.equal(result.stdout, "");
});
