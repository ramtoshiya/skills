package main

import (
	"regexp"
	"slices"
	"strings"
)

var missingModule = regexp.MustCompile(`ModuleNotFoundError: No module named '([A-Za-z0-9_]+)`)

func findMissingModules(output []byte) []string {
	var modules []string
	for _, match := range missingModule.FindAllSubmatch(output, -1) {
		modules = append(modules, string(match[1]))
	}
	return modules
}

func formatModuleHint(modules []string) string {
	if len(modules) == 0 {
		return ""
	}
	slices.Sort(modules)
	return "Python could not import `" + strings.Join(slices.Compact(modules), "`, `") + "`" +
		". The tool can still run: rerun the same command as " +
		"`uv run --with PACKAGE==VERSION python SCRIPT ARGS`, with one `--with` per missing " +
		"package. PACKAGE is the distribution that provides the module and its name can differ, " +
		"for example `pyyaml` provides `yaml`. Pin an exact version released at least three days " +
		"ago, and add `--offline` to use only versions already in uv's cache. Do not install into " +
		"the system Python."
}

func runModuleHint(p payload) (Output, error) {
	event, output := "PostToolUse", p["tool_response"]
	if jsonString(p["hook_event_name"]) == "PostToolUseFailure" {
		event, output = "PostToolUseFailure", p["error"]
	}
	return addContext(event, formatModuleHint(findMissingModules(output))), nil
}
