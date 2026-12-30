package clicommands

import "testing"

func TestDispatchRecognizesPluginAndRuntime(t *testing.T) {
	for _, args := range [][]string{{"plugin", "--help"}, {"runtime", "list"}} {
		handled, _ := Dispatch(args)
		if !handled {
			t.Fatalf("Dispatch(%v) did not handle command", args)
		}
	}
}

func TestDispatchLeavesExistingGoCLIAlone(t *testing.T) {
	for _, args := range [][]string{{"--check"}, {"--config", "config.yaml"}, {"help"}} {
		handled, _ := Dispatch(args)
		if handled {
			t.Fatalf("Dispatch(%v) unexpectedly intercepted existing command", args)
		}
	}
}
