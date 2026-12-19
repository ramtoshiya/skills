package main

import (
	"encoding/json"
	"slices"
	"strings"
)

var instructionFiles = []string{"AGENTS.md", "CLAUDE.md", "CLAUDE.local.md"}

var instructionDirs = [][]string{{".claude", "rules"}, {".claude", "skills"}, {".agents"}, {".cursor", "rules"}}

var proseTools = map[string]bool{"Edit": true, "Write": true, "MultiEdit": true}

type proseInput struct {
	FilePath  string `json:"file_path"`
	Content   string `json:"content"`
	OldString string `json:"old_string"`
	NewString string `json:"new_string"`
	Edits     []struct {
		OldString string `json:"old_string"`
		NewString string `json:"new_string"`
	} `json:"edits"`
}

func isInstructionFile(path string) bool {
	parts := strings.Split(path, "/")
	last := len(parts) - 1
	if slices.Contains(instructionFiles, parts[last]) {
		return true
	}
	for _, dir := range instructionDirs {
		for i := 0; i+len(dir) <= last; i++ {
			if slices.Equal(parts[i:i+len(dir)], dir) {
				return true
			}
		}
	}
	return false
}

func addsLine(oldText, newText string) bool {
	known := map[string]bool{}
	for _, line := range strings.Split(oldText, "\n") {
		known[strings.TrimSpace(line)] = true
	}
	for _, line := range strings.Split(newText, "\n") {
		if line = strings.TrimSpace(line); line != "" && !known[line] {
			return true
		}
	}
	return false
}

func proseHintText(in proseInput) string {
	if !isInstructionFile(in.FilePath) {
		return ""
	}
	added := addsLine(in.OldString, in.NewString) || addsLine("", in.Content)
	for _, e := range in.Edits {
		added = added || addsLine(e.OldString, e.NewString)
	}
	if !added {
		return ""
	}
	return "You added lines to the agent instructions in " + in.FilePath + ". " +
		"Agents can skip or forget prose, so for each added line: delete it if code, a type, a lint, a test, " +
		"or a check already makes it hold, or if it only tells an incident, a date, or a measurement. " +
		"If a tool fix, a lint or check whose error names the fix, a type, a test, or a shared helper can make " +
		"the line unnecessary, make that change and delete the line. " +
		"Keep a line only for judgement that nothing can check."
}

func runProseHint(p payload) (Output, error) {
	var tool string
	if json.Unmarshal(p["tool_name"], &tool) != nil || !proseTools[tool] {
		return Output{}, nil
	}
	var in proseInput
	if err := json.Unmarshal(p["tool_input"], &in); err != nil {
		return Output{}, err
	}
	return addContext("PostToolUse", proseHintText(in)), nil
}
