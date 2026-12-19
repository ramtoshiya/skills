package main

import (
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

const (
	sessionStart  = "SessionStart"
	preInvocation = "PreInvocation"
	postToolUse   = "PostToolUse"
)

var uvArgs = []string{
	"run", "--offline", "--no-project", "--managed-python",
	"--python", ">=3.11", "--no-config", "--exclude-newer", "3 days",
	"python",
}

var antigravity = host{
	decode: decodeAntigravity,
	write:  writeAntigravity,
	hooks: map[string]hook{
		"commit-trailer": claude.hooks["commit-trailer"],
		"guard":          claude.hooks["guard"],
		"post-tool-use":  {runAntigravityPostToolUse, Output{HookEventName: postToolUse}},
		"pre-invocation": {runAntigravityPreInvocation, Output{HookEventName: preInvocation}},
		"session-start":  {runSessionStart, Output{HookEventName: sessionStart}},
	},
}

func decodeAntigravity(data []byte) (payload, error) {
	var event struct {
		HookEventName string `json:"hookEventName"`
		Cwd           string `json:"cwd"`
		ToolCall      struct {
			Name string          `json:"name"`
			Args json.RawMessage `json:"args"`
		} `json:"toolCall"`
	}
	if err := json.Unmarshal(data, &event); err != nil {
		return nil, err
	}
	switch event.HookEventName {
	case sessionStart, preInvocation, postToolUse:
		return decode(data)
	}
	switch event.ToolCall.Name {
	case "":
		return nil, errors.New("toolCall.name is missing")
	case "run_command":
	default:
		return payload{}, nil
	}
	var args struct {
		CommandLine *string
		Cwd         string
	}
	if err := json.Unmarshal(event.ToolCall.Args, &args); err != nil {
		return nil, err
	}
	if args.CommandLine == nil {
		return nil, errors.New("run_command has no CommandLine")
	}
	translated, err := json.Marshal(map[string]any{
		"tool_name":  "Bash",
		"cwd":        cmp.Or(args.Cwd, event.Cwd, homeDir()),
		"tool_input": map[string]string{"command": *args.CommandLine},
	})
	if err != nil {
		return nil, err
	}
	return decode(translated)
}

func readInstructions() string {
	data, err := os.ReadFile(filepath.Join(homeDir(), ".claude", "CLAUDE.md"))
	if err != nil {
		return ""
	}
	return string(data)
}

func runSessionStart(payload) (Output, error) {
	var msgs []string
	if text := readInstructions(); strings.TrimSpace(text) != "" {
		msgs = append(msgs, text)
	}
	if hermes := hermesContext("antigravity-session-start"); hermes != "" {
		msgs = append(msgs, hermes)
	}
	return Output{HookEventName: sessionStart, Inject: msgs}, nil
}

func antigravityEditInput(name string, raw json.RawMessage) (proseInput, bool) {
	switch name {
	case "edit_file":
		var args struct {
			Path        string
			Target      string
			Replacement string
			Edits       []struct {
				Target      string
				Replacement string
			}
		}
		if json.Unmarshal(raw, &args) != nil || args.Path == "" {
			return proseInput{}, false
		}
		in := proseInput{FilePath: args.Path, OldString: args.Target, NewString: args.Replacement}
		for _, e := range args.Edits {
			in.Edits = append(in.Edits, struct {
				OldString string `json:"old_string"`
				NewString string `json:"new_string"`
			}{e.Target, e.Replacement})
		}
		return in, true
	case "write_file":
		var args struct {
			Path    string
			Content string
		}
		if json.Unmarshal(raw, &args) != nil || args.Path == "" {
			return proseInput{}, false
		}
		return proseInput{FilePath: args.Path, Content: args.Content}, true
	case "replace_file_content":
		var args struct {
			TargetFile         string
			TargetContent      string
			ReplacementContent string
		}
		if json.Unmarshal(raw, &args) != nil || args.TargetFile == "" {
			return proseInput{}, false
		}
		return proseInput{FilePath: args.TargetFile, OldString: args.TargetContent, NewString: args.ReplacementContent}, true
	case "multi_replace_file_content":
		var args struct {
			TargetFile        string
			ReplacementChunks []struct {
				TargetContent      string
				ReplacementContent string
			}
		}
		if json.Unmarshal(raw, &args) != nil || args.TargetFile == "" {
			return proseInput{}, false
		}
		in := proseInput{FilePath: args.TargetFile}
		for _, c := range args.ReplacementChunks {
			in.Edits = append(in.Edits, struct {
				OldString string `json:"old_string"`
				NewString string `json:"new_string"`
			}{c.TargetContent, c.ReplacementContent})
		}
		return in, true
	case "write_to_file":
		var args struct {
			TargetFile  string
			CodeContent string
		}
		if json.Unmarshal(raw, &args) != nil || args.TargetFile == "" {
			return proseInput{}, false
		}
		return proseInput{FilePath: args.TargetFile, Content: args.CodeContent}, true
	}
	return proseInput{}, false
}

func runAntigravityPostToolUse(p payload) (Output, error) {
	if strings.TrimSpace(jsonString(p["error"])) != "" {
		return Output{HookEventName: postToolUse}, nil
	}
	var call struct {
		Name string          `json:"name"`
		Args json.RawMessage `json:"args"`
	}
	if json.Unmarshal(p["toolCall"], &call) != nil {
		return Output{HookEventName: postToolUse}, nil
	}
	in, ok := antigravityEditInput(call.Name, call.Args)
	if !ok {
		return Output{HookEventName: postToolUse}, nil
	}
	note := proseHintText(in)
	if note == "" {
		return Output{HookEventName: postToolUse}, nil
	}
	path := agStatePath(jsonString(p["artifactDirectoryPath"]), jsonString(p["conversationId"]))
	state := loadAGState(path)
	state.PendingProse = append(state.PendingProse, note)
	_ = saveAGState(path, state)
	return Output{HookEventName: postToolUse}, nil
}

func runAntigravityPreInvocation(p payload) (Output, error) {
	session := jsonString(p["conversationId"])
	artifact := jsonString(p["artifactDirectoryPath"])
	transcript := jsonString(p["transcriptPath"])
	invocation := jsonInt(p["invocationNum"])
	lastUser := jsonString(p["lastUserInput"])

	statePath := agStatePath(artifact, session)
	state := loadAGState(statePath)
	dirty := false

	scan := scanAGTranscript(transcript, state.LastCheckpoint, state.LastModuleScanStep)
	compacted := false
	if scan.latestCheckpoint > state.LastCheckpoint {
		state.LastCheckpoint = scan.latestCheckpoint
		compacted = true
		dirty = true
	}
	if scan.maxGenericStep > state.LastModuleScanStep {
		state.LastModuleScanStep = scan.maxGenericStep
		dirty = true
	}

	var msgs []string
	activatedNow := false
	if invocation == 0 {
		if state.PstackRoot == "" {
			text := cleanUserText(lastUser)
			if text == "" && !state.PstackFirstChecked {
				text = cleanUserText(firstUserInput(transcript))
			}
			if root := matchPstackActivation(text, !state.PstackFirstChecked); root != "" {
				state.PstackRoot = root
				activatedNow = true
				dirty = true
				if mode := readModeText(root); mode != "" {
					msgs = append(msgs, mode)
				}
			}
			if !state.PstackFirstChecked {
				state.PstackFirstChecked = true
				dirty = true
			}
		} else if !compacted {
			msgs = append(msgs, pstackTurnCheck(state.PstackRoot))
		}
	}

	note := joinPath(stateDir(), "handoff/"+session+".md")
	if compacted {
		if text := readInstructions(); strings.TrimSpace(text) != "" {
			msgs = append(msgs, text)
		}
		if msg, err := afterCompactionForSession(session, note); err == nil && msg != "" {
			msgs = append(msgs, msg)
		}
		if state.PstackRoot != "" && !activatedNow {
			if mode := readModeText(state.PstackRoot); mode != "" {
				msgs = append(msgs, mode)
			}
		}
		if hermes := hermesContext("antigravity-memory"); hermes != "" {
			msgs = append(msgs, hermes)
		}
	} else if scan.tokensFound {
		if window, err := compactWindow(p); err == nil && window > 0 {
			if msg, err := budgetNotice(window, scan.tokens, session, note); err == nil && msg != "" {
				msgs = append(msgs, msg)
			}
		}
	}

	if len(state.PendingProse) > 0 {
		msgs = append(msgs, state.PendingProse...)
		state.PendingProse = nil
		dirty = true
	}
	if uiNotes := drainPendingUI(session); len(uiNotes) > 0 {
		msgs = append(msgs, uiNotes...)
	}
	if hint := formatModuleHint(scan.modules); hint != "" {
		msgs = append(msgs, hint)
	}
	if dirty {
		_ = saveAGState(statePath, state)
	}
	return Output{HookEventName: preInvocation, Inject: msgs}, nil
}

func hermesHookScript() string {
	if root := os.Getenv("PLUGIN_ROOT"); root != "" {
		candidate := filepath.Join(root, "..", "ramtoshiya-cc", "hermes-learning", "hook.py")
		if info, err := os.Stat(candidate); err == nil && info.Mode().IsRegular() {
			return candidate
		}
	}
	exe, err := os.Executable()
	if err != nil {
		return ""
	}
	candidate := filepath.Join(filepath.Dir(exe), "..", "..", "ramtoshiya-cc", "hermes-learning", "hook.py")
	if info, err := os.Stat(candidate); err == nil && info.Mode().IsRegular() {
		return candidate
	}
	return ""
}

func hermesStoreExists() bool {
	store := expandUser(cmp.Or(os.Getenv("HERMES_LEARNING_HOME"), filepath.Join(homeDir(), ".hermes", "profiles", "coder")))
	info, err := os.Stat(store)
	return err == nil && info.IsDir()
}

func hermesContext(mode string) string {
	if !hermesStoreExists() {
		return ""
	}
	script := hermesHookScript()
	if script == "" {
		return ""
	}
	uv, err := exec.LookPath("uv")
	if err != nil {
		return ""
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	args := append(append([]string{}, uvArgs...), script, mode)
	cmd := exec.CommandContext(ctx, uv, args...)
	cmd.Stderr = io.Discard
	out, err := cmd.Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(out))
}

func writeAntigravity(o Output, w io.Writer) error {
	switch o.HookEventName {
	case sessionStart, preInvocation:
		return writeInjectSteps(o.Inject, w)
	case postToolUse:
		return writeJSON(w, struct{}{})
	}
	answer := struct {
		Decision string `json:"decision"`
		Reason   string `json:"reason,omitempty"`
	}{cmp.Or(o.PermissionDecision, "allow"), o.PermissionDecisionReason}
	return writeJSON(w, answer)
}

type systemMessage struct {
	SystemMessage string `json:"systemMessage"`
}

type injectStep struct {
	SystemMessage systemMessage `json:"systemMessage"`
}

func writeInjectSteps(texts []string, w io.Writer) error {
	steps := make([]injectStep, 0, len(texts))
	for _, text := range texts {
		if strings.TrimSpace(text) != "" {
			steps = append(steps, injectStep{systemMessage{text}})
		}
	}
	if len(steps) == 0 {
		return writeJSON(w, struct{}{})
	}
	return writeJSON(w, struct {
		InjectSteps []injectStep `json:"injectSteps"`
	}{steps})
}
