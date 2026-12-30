package clicommands

// runRuntime forwards "jarvis runtime ..." to the shared runtime manager.
func runRuntime(args []string) int {
	return runPythonCLI(append([]string{"runtime"}, args...)...)
}
