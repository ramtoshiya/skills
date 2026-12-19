package main

import (
	"cmp"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
)

const sessionStart = "SessionStart"

var antigravity = host{
	decode: decodeAntigravity,
	write:  writeAntigravity,
	hooks: map[string]hook{
		"commit-trailer": claude.hooks["commit-trailer"],
		"guard":          claude.hooks["guard"],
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
	if event.HookEventName == sessionStart {
		return payload{}, nil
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

func runSessionStart(payload) (Output, error) {
	data, err := os.ReadFile(filepath.Join(homeDir(), ".claude", "CLAUDE.md"))
	return Output{HookEventName: sessionStart, AdditionalContext: string(data)}, err
}

func writeAntigravity(o Output, w io.Writer) error {
	if o.HookEventName == sessionStart {
		return writeSessionStart(o.AdditionalContext, w)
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

func writeSessionStart(text string, w io.Writer) error {
	if strings.TrimSpace(text) == "" {
		return writeJSON(w, struct{}{})
	}
	return writeJSON(w, struct {
		InjectSteps []injectStep `json:"injectSteps"`
	}{[]injectStep{{systemMessage{text}}}})
}
