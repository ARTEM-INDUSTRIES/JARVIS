package clicommands

// runPlugin forwards "jarvis plugin ..." to the shared Python plugin manager.
func runPlugin(args []string) int {
	return runPythonCLI(append([]string{"plugin"}, args...)...)
}
