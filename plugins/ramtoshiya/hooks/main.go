package main

import (
	"fmt"
	"io"
	"os"
	"strings"

	"ramtoshiya-hooks/guard"
	"ramtoshiya-hooks/shell"
)

const couldNotVerify = "The package/Python guard could not verify this tool call or its policy settings. Use literal paths and simple policy settings."

type hook struct {
	run     func(payload) (Output, error)
	onError Output
}

type host struct {
	decode func([]byte) (payload, error)
	write  func(Output, io.Writer) error
	hooks  map[string]hook
}

var claude = host{
	decode: decode,
	write:  Output.write,
	hooks: map[string]hook{
		"commit-trailer": {runTrailer, Output{}},
		"context-budget": {runBudget, Output{}},
		"guard":          {runGuard, deny(couldNotVerify)},
		"module-hint":    {runModuleHint, Output{}},
		"prose-hint":     {runProseHint, Output{}},
	},
}

func runGuard(p payload) (Output, error) {
	call, ok, err := shellCall(p)
	if err != nil || !ok {
		return Output{}, err
	}
	dir := call.Dir
	if dir == "" {
		if dir, err = os.Getwd(); err != nil {
			return Output{}, err
		}
	}
	reason, err := guard.Check(call.Script, shell.State{Dir: shell.NewDir(shell.Absolute(dir)), Env: shell.EnvFrom(os.Environ())})
	return deny(reason), err
}

func dispatch(h hook, decode func([]byte) (payload, error), in io.Reader) (out Output) {
	defer func() {
		if recover() != nil {
			out = h.onError
		}
	}()
	data, err := io.ReadAll(in)
	if err != nil {
		return h.onError
	}
	p, err := decode(data)
	if err != nil {
		return h.onError
	}
	if out, err = h.run(p); err != nil {
		return h.onError
	}
	return out
}

func main() {
	from, args := claude, os.Args[1:]
	if len(args) > 0 && args[0] == "antigravity" {
		from, args = antigravity, args[1:]
	}
	var name string
	if len(args) > 0 {
		name = args[0]
	}
	h, ok := from.hooks[name]
	if !ok {
		fmt.Fprintf(os.Stderr, "ramtoshiya-hooks: unknown subcommand %q\n", strings.Join(os.Args[1:], " "))
		os.Exit(1)
	}
	from.write(dispatch(h, from.decode, os.Stdin), os.Stdout)
}
