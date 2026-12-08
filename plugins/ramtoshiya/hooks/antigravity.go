package main

import (
	"cmp"
	"encoding/json"
	"errors"
	"io"
)

var antigravity = host{
	decode: decodeAntigravity,
	write:  writeAntigravity,
	hooks: map[string]hook{
		"commit-trailer": claude.hooks["commit-trailer"],
		"guard":          claude.hooks["guard"],
	},
}

func decodeAntigravity(data []byte) (payload, error) {
	var event struct {
		Cwd      string `json:"cwd"`
		ToolCall struct {
			Name string          `json:"name"`
			Args json.RawMessage `json:"args"`
		} `json:"toolCall"`
	}
	if err := json.Unmarshal(data, &event); err != nil {
		return nil, err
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

func writeAntigravity(o Output, w io.Writer) error {
	answer := struct {
		Decision string `json:"decision"`
		Reason   string `json:"reason,omitempty"`
	}{cmp.Or(o.PermissionDecision, "allow"), o.PermissionDecisionReason}
	return writeJSON(w, answer)
}
