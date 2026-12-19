package main

import (
	"bufio"
	"bytes"
	"cmp"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

var (
	sanitizeName       = regexp.MustCompile(`[^A-Za-z0-9_.-]`)
	userRequestBlock   = regexp.MustCompile(`(?s)<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>`)
	systemInstrBlock   = regexp.MustCompile(`(?s)<system_instructions>.*?</system_instructions>`)
	pstackSlashCommand = regexp.MustCompile(`^/(?:pstack-mode:mode|mode)(?:\s|$)`)
	pstackRelayCommand = regexp.MustCompile(`^\[[^\]]+ message from thread:[^\]\s]+\]\s*\n\s*/pstack-mode:mode(?:\s|$)`)
	pstackBriefPattern = regexp.MustCompile(`\bRead ` + "`?" + `(/[^\s` + "`" + `]+)/mode\.md`)
)

type agState struct {
	LastCheckpoint     int      `json:"lastCheckpoint"`
	LastModuleScanStep int      `json:"lastModuleScanStep"`
	PendingProse       []string `json:"pendingProse,omitempty"`
	PstackRoot         string   `json:"pstackRoot,omitempty"`
	PstackFirstChecked bool     `json:"pstackFirstChecked,omitempty"`
}

func jsonInt(raw json.RawMessage) int {
	var n int
	if json.Unmarshal(raw, &n) != nil {
		return 0
	}
	return n
}

func sanitizeSession(session string) string {
	if session == "" {
		return "unknown"
	}
	return sanitizeName.ReplaceAllString(session, "_")
}

func agStatePath(artifactDir, session string) string {
	if artifactDir != "" {
		return filepath.Join(artifactDir, "scratch", ".hook_state.json")
	}
	return filepath.Join(stateDir(), "antigravity", sanitizeSession(session)+".json")
}

func loadAGState(path string) agState {
	state := agState{LastCheckpoint: -1, LastModuleScanStep: -1}
	data, err := os.ReadFile(path)
	if err != nil {
		return state
	}
	_ = json.Unmarshal(data, &state)
	return state
}

func writeAtomic(path string, data []byte) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o777); err != nil {
		return err
	}
	tmp := filepath.Join(filepath.Dir(path), fmt.Sprintf(".%s.%d.tmp", filepath.Base(path), os.Getpid()))
	if err := os.WriteFile(tmp, data, 0o666); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

func saveAGState(path string, state agState) error {
	data, err := json.Marshal(state)
	if err != nil {
		return err
	}
	return writeAtomic(path, data)
}

type agScanResult struct {
	tokens           int
	tokensFound      bool
	latestCheckpoint int
	maxGenericStep   int
	modules          []string
}

func scanAGTranscript(path string, lastCheckpoint, lastModuleScan int) agScanResult {
	result := agScanResult{latestCheckpoint: -1, maxGenericStep: lastModuleScan}
	if path == "" {
		return result
	}
	file, err := os.Open(path)
	if err != nil {
		return result
	}
	defer file.Close()
	end, err := file.Seek(0, io.SeekEnd)
	if err != nil {
		return result
	}

	checkpointDone := false
	moduleDone := false
	needFull := map[int]bool{}
	var rest []byte

	for position := end; position > 0 && end-position < tailLimit; {
		step := min(chunk, position)
		position -= step
		block := make([]byte, step, step+int64(len(rest)))
		if _, err := file.ReadAt(block, position); err != nil {
			break
		}
		lines := bytes.Split(append(block, rest...), []byte("\n"))
		rest = nil
		if position > 0 {
			rest, lines = lines[0], lines[1:]
		}
		for i := len(lines) - 1; i >= 0; i-- {
			line := bytes.TrimSpace(lines[i])
			if len(line) == 0 {
				continue
			}
			var entry map[string]json.RawMessage
			if json.Unmarshal(line, &entry) != nil {
				continue
			}
			kind := jsonString(entry["type"])
			stepIdx := -1
			if raw, ok := entry["step_index"]; ok {
				if n, err := strconv.Atoi(string(raw)); err == nil {
					stepIdx = n
				}
			}
			if kind == "CHECKPOINT" {
				if !result.tokensFound {
					result.tokens = 0
					result.tokensFound = true
				}
				if !checkpointDone {
					result.latestCheckpoint = stepIdx
					checkpointDone = true
				}
			} else if kind == "PLANNER_RESPONSE" && !result.tokensFound {
				total := 0
				for _, key := range []string{"input_tokens", "cache_read_tokens", "output_tokens"} {
					total += jsonInt(entry[key])
				}
				result.tokens = total
				result.tokensFound = true
			} else if kind == "GENERIC" && !moduleDone && stepIdx > lastModuleScan {
				if stepIdx > result.maxGenericStep {
					result.maxGenericStep = stepIdx
				}
				if isContentTruncated(entry["truncated_fields"]) {
					needFull[stepIdx] = true
				} else {
					result.modules = append(result.modules, findMissingModules(entry["content"])...)
				}
			}
			if stepIdx >= 0 {
				if !checkpointDone && stepIdx <= lastCheckpoint {
					checkpointDone = true
				}
				if !moduleDone && stepIdx <= lastModuleScan {
					moduleDone = true
				}
			}
			if result.tokensFound && checkpointDone && moduleDone {
				break
			}
		}
		if result.tokensFound && checkpointDone && moduleDone {
			break
		}
	}

	if len(needFull) > 0 {
		fullPath := filepath.Join(filepath.Dir(path), "transcript_full.jsonl")
		result.modules = append(result.modules, scanFullTranscriptSteps(fullPath, needFull)...)
	}
	return result
}

func isContentTruncated(raw json.RawMessage) bool {
	var fields []string
	return json.Unmarshal(raw, &fields) == nil && slices.Contains(fields, "content")
}

func scanFullTranscriptSteps(path string, steps map[int]bool) []string {
	file, err := os.Open(path)
	if err != nil {
		return nil
	}
	defer file.Close()
	scanner := bufio.NewScanner(file)
	scanner.Buffer(make([]byte, 64<<10), 16<<20)
	var modules []string
	for scanner.Scan() {
		line := scanner.Bytes()
		if !bytes.Contains(line, []byte("ModuleNotFoundError")) {
			continue
		}
		var entry struct {
			StepIndex *int            `json:"step_index"`
			Type      string          `json:"type"`
			Content   json.RawMessage `json:"content"`
		}
		if json.Unmarshal(line, &entry) != nil || entry.Type != "GENERIC" || entry.StepIndex == nil {
			continue
		}
		if steps[*entry.StepIndex] {
			modules = append(modules, findMissingModules(entry.Content)...)
		}
	}
	return modules
}

func cleanUserText(raw string) string {
	text := raw
	if match := userRequestBlock.FindStringSubmatch(text); match != nil {
		text = match[1]
	}
	text = systemInstrBlock.ReplaceAllString(text, "")
	return strings.TrimSpace(text)
}

func firstUserInput(transcriptPath string) string {
	file, err := os.Open(transcriptPath)
	if err != nil {
		return ""
	}
	defer file.Close()
	scanner := bufio.NewScanner(file)
	scanner.Buffer(make([]byte, 64<<10), 4<<20)
	for scanner.Scan() {
		var entry struct {
			Type    string `json:"type"`
			Content string `json:"content"`
		}
		if json.Unmarshal(scanner.Bytes(), &entry) == nil && entry.Type == "USER_INPUT" {
			return entry.Content
		}
	}
	return ""
}

func isPstackRoot(dir string) bool {
	data, err := os.ReadFile(filepath.Join(dir, ".claude-plugin", "plugin.json"))
	if err != nil {
		return false
	}
	var manifest struct {
		Name string `json:"name"`
	}
	return json.Unmarshal(data, &manifest) == nil && manifest.Name == "pstack-mode"
}

func stateBaseDir() string {
	return cmp.Or(os.Getenv("XDG_STATE_HOME"), filepath.Join(homeDir(), ".local", "state"))
}

func resolvePstackRoot() string {
	skillsJSON := filepath.Join(stateBaseDir(), "ramtoshiya-agents", "antigravity", "skills.json")
	if data, err := os.ReadFile(skillsJSON); err == nil {
		var list struct {
			Entries []struct {
				Path string `json:"path"`
			} `json:"entries"`
		}
		if json.Unmarshal(data, &list) == nil {
			for _, entry := range list.Entries {
				dir := entry.Path
				for i := 0; i < 4 && dir != "" && dir != "/"; i++ {
					if isPstackRoot(dir) {
						return dir
					}
					dir = filepath.Dir(dir)
				}
			}
		}
	}
	pattern := filepath.Join(stateBaseDir(), "ramtoshiya-agents", "sources", "ramtoshiya", "pstack-mode", "*", "plugins", "pstack-mode")
	matches, _ := filepath.Glob(pattern)
	best := ""
	var bestTime int64
	for _, dir := range matches {
		if !isPstackRoot(dir) {
			continue
		}
		info, err := os.Stat(dir)
		if err != nil {
			continue
		}
		mod := info.ModTime().UnixNano()
		if best == "" || mod > bestTime || (mod == bestTime && dir > best) {
			best = dir
			bestTime = mod
		}
	}
	return best
}

func matchPstackActivation(text string, checkBrief bool) string {
	if text == "" {
		return ""
	}
	if pstackSlashCommand.MatchString(text) || pstackRelayCommand.MatchString(text) {
		return resolvePstackRoot()
	}
	if checkBrief {
		if match := pstackBriefPattern.FindStringSubmatch(text); match != nil && isPstackRoot(match[1]) {
			return match[1]
		}
	}
	return ""
}

func readModeText(root string) string {
	data, err := os.ReadFile(filepath.Join(root, "mode.md"))
	if err != nil {
		return ""
	}
	return strings.ReplaceAll(string(data), "{{PLUGIN_ROOT}}", root)
}

func pstackTurnCheck(root string) string {
	return "[pstack-mode turn check] Make this your first step, before any other tool call: " +
		"check the principle index in " + root + "/mode.md against this turn and read the leaf of " +
		"each principle whose trigger fits. Apply them. In the reply, name each principle " +
		"that shaped a decision and the choice it changed."
}

func drainPendingUI(session string) []string {
	path := filepath.Join(os.TempDir(), "ui-lenses", sanitizeSession(session)+".json")
	data, err := os.ReadFile(path)
	if err != nil {
		return nil
	}
	var doc map[string]json.RawMessage
	if json.Unmarshal(data, &doc) != nil {
		return nil
	}
	raw, ok := doc["pending"]
	if !ok {
		return nil
	}
	var pending []string
	if json.Unmarshal(raw, &pending) != nil || len(pending) == 0 {
		return nil
	}
	doc["pending"] = json.RawMessage("[]")
	if out, err := json.Marshal(doc); err == nil {
		_ = writeAtomic(path, out)
	}
	return pending
}
