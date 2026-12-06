package guard

import (
	"regexp"
	"strings"

	"ramtoshiya-hooks/shell"
)

var signal = regexp.MustCompile(`^-(?:[0-9]+|[A-Z][A-Z0-9]+)$`)

const processValueOptions = "FGPUdgtu"

type processArgs struct {
	flags    string
	patterns words
}

func processRule(c shell.Call) error {
	name := baseName(c.Name)
	if name != "pkill" && name != "pgrep" {
		return nil
	}
	parsed := parseProcessArgs(name, c.Args)
	switch {
	case len(parsed.patterns) > 1:
		return shell.Denial(processDenial)
	case name == "pkill" && len(parsed.patterns) > 0 && strings.ContainsAny(parsed.flags, "fx"):
		return shell.Denial(processSelectDenial)
	}
	return nil
}

func parseProcessArgs(name string, args words) processArgs {
	var flags strings.Builder
	i := 0
	if first, ok := firstLiteral(args); name == "pkill" && ok && signal.MatchString(first) {
		i = 1
	}
	for i < len(args) {
		token := args[i]
		if is(token, "--") {
			return processArgs{flags.String(), args[i+1:]}
		}
		if is(token, "-") || !dashed(token) {
			return processArgs{flags.String(), args[i:]}
		}
		letters := token.Prefix()[1:]
		_, complete := token.Literal()
		for position, letter := range letters {
			if strings.ContainsRune(processValueOptions, letter) {
				if complete && position == len(letters)-1 {
					i++
				}
				break
			}
			flags.WriteRune(letter)
		}
		i++
	}
	return processArgs{flags: flags.String()}
}

func firstLiteral(args words) (string, bool) {
	if len(args) == 0 {
		return "", false
	}
	return args[0].Literal()
}
