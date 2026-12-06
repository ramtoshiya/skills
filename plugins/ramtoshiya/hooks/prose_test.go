package main

import (
	"encoding/json"
	"strings"
	"testing"
)

func proseHint(t *testing.T, tool string, input map[string]any) Output {
	t.Helper()
	data, err := json.Marshal(map[string]any{"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": input})
	if err != nil {
		t.Fatal(err)
	}
	return dispatch(hooks["prose-hint"], strings.NewReader(string(data)))
}

func edit(path, oldString, newString string) map[string]any {
	return map[string]any{"file_path": path, "old_string": oldString, "new_string": newString}
}

func wantNote(t *testing.T, out Output, path string) {
	t.Helper()
	want := "You added lines to the agent instructions in " + path + ". " +
		"Agents can skip or forget prose, so for each added line: delete it if code, a type, a lint, a test, " +
		"or a check already makes it hold, or if it only tells an incident, a date, or a measurement. " +
		"If a tool fix, a lint or check whose error names the fix, a type, a test, or a shared helper can make " +
		"the line unnecessary, make that change and delete the line. Keep a line only for judgement that nothing can check."
	if out.HookEventName != "PostToolUse" || out.AdditionalContext != want {
		t.Fatalf("got %+v, want PostToolUse note:\n%s", out, want)
	}
}

func wantSilent(t *testing.T, out Output) {
	t.Helper()
	if out != (Output{}) {
		t.Fatalf("got %+v, want no output", out)
	}
}

func TestEditThatAddsALineFires(t *testing.T) {
	out := proseHint(t, "Edit", edit("/repo/.claude/rules/x.md", "keep\n", "keep\nnew rule\n"))
	wantNote(t, out, "/repo/.claude/rules/x.md")
}

func TestEditThatOnlyDeletesOrReordersIsSilent(t *testing.T) {
	path := "/repo/AGENTS.md"
	wantSilent(t, proseHint(t, "Edit", edit(path, "a\nb\nc\n", "a\nc\n")))
	wantSilent(t, proseHint(t, "Edit", edit(path, "a\nb\nc\n", "c\nb\na\n")))
	wantSilent(t, proseHint(t, "Edit", edit(path, "a\n", "a\n\n\n")))
	wantSilent(t, proseHint(t, "Edit", edit(path, "- a\n", "  - a\n")))
}

func TestEditOfACodeFileIsSilent(t *testing.T) {
	wantSilent(t, proseHint(t, "Edit", edit("/repo/main.go", "a\n", "a\nb\n")))
}

func TestWriteFiresOnlyWithContent(t *testing.T) {
	path := "/repo/CLAUDE.md"
	wantNote(t, proseHint(t, "Write", map[string]any{"file_path": path, "content": "# Rules\n"}), path)
	wantSilent(t, proseHint(t, "Write", map[string]any{"file_path": path, "content": " \n"}))
	wantSilent(t, proseHint(t, "Write", map[string]any{"file_path": "/repo/README.md", "content": "# Rules\n"}))
}

func TestMultiEditFiresWhenAnyEditAddsALine(t *testing.T) {
	path := "/repo/.agents/notes.md"
	edits := func(pairs ...string) map[string]any {
		var list []map[string]string
		for i := 0; i < len(pairs); i += 2 {
			list = append(list, map[string]string{"old_string": pairs[i], "new_string": pairs[i+1]})
		}
		return map[string]any{"file_path": path, "edits": list}
	}
	wantNote(t, proseHint(t, "MultiEdit", edits("a\nb\n", "a\n", "x\n", "x\ny\n")), path)
	wantSilent(t, proseHint(t, "MultiEdit", edits("a\nb\n", "a\n", "x\ny\n", "y\n")))
}

func TestAgentInstructionPaths(t *testing.T) {
	fires := []string{
		"/r/AGENTS.md", "/r/CLAUDE.md", "/r/CLAUDE.local.md", "AGENTS.md", "/r/pkg/sub/CLAUDE.md",
		"/r/.claude/rules/x.md", "/r/.claude/rules/a/b.md", "/r/.claude/skills/s/SKILL.md",
		"/r/.agents/x.md", "/r/.agents/skills/s/SKILL.md", "/r/.cursor/rules/x.mdc",
	}
	silent := []string{
		"/r/README.md", "/r/main.go", "/r/docs/decisions/2026-12-06-x.md", "/r/plugins/ramtoshiya/skills/s/SKILL.md",
		"/r/.claude/settings.json", "/r/rules/x.md", "/r/.cursor/mcp.json", "/r/MYAGENTS.md", "/r/AGENTS.md.bak",
		"/r/claude/rules/x.md", "/r/skills/x.md", "",
	}
	for _, path := range fires {
		wantNote(t, proseHint(t, "Write", map[string]any{"file_path": path, "content": "x\n"}), path)
	}
	for _, path := range silent {
		wantSilent(t, proseHint(t, "Write", map[string]any{"file_path": path, "content": "x\n"}))
	}
}

func TestOtherToolsAndUnreadableInputAreSilent(t *testing.T) {
	wantSilent(t, proseHint(t, "Bash", map[string]any{"command": "ls", "file_path": "/r/AGENTS.md", "content": "x"}))
	wantSilent(t, dispatch(hooks["prose-hint"], strings.NewReader("not json")))
	wantSilent(t, dispatch(hooks["prose-hint"], strings.NewReader(`{"tool_name":"Edit","tool_input":"x"}`)))
}
