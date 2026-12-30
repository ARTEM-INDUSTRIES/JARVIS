// Package clicommands connects the Go JARVIS executable to the Python plugin SDK CLI.
package clicommands

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// Dispatch handles plugin/runtime subcommands. It returns handled=false for
// ordinary JARVIS console flags and commands so the existing Go app is unchanged.
func Dispatch(args []string) (handled bool, exitCode int) {
	if len(args) == 0 {
		return false, 0
	}

	switch args[0] {
	case "plugin":
		return true, runPlugin(args[1:])
	case "runtime":
		return true, runRuntime(args[1:])
	default:
		return false, 0
	}
}

func runPythonCLI(args ...string) int {
	python, err := findPython()
	if err != nil {
		fmt.Fprintln(os.Stderr, "jarvis: не найден Python 3.11+. Установите Python или задайте JARVIS_PYTHON.")
		return 127
	}

	cmdArgs := append([]string{"-m", "jarvis_plugins"}, args...)
	cmd := exec.Command(python, cmdArgs...)
	cmd.Stdin = os.Stdin
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	cmd.Env = pythonEnvironment()

	if err := cmd.Run(); err != nil {
		if exitErr, ok := err.(*exec.ExitError); ok {
			return exitErr.ExitCode()
		}
		fmt.Fprintf(os.Stderr, "jarvis: не удалось запустить Plugin CLI: %v\n", err)
		return 1
	}
	return 0
}

func findPython() (string, error) {
	if configured := strings.TrimSpace(os.Getenv("JARVIS_PYTHON")); configured != "" {
		return configured, nil
	}

	candidates := []string{}
	if cwd, err := os.Getwd(); err == nil {
		candidates = append(candidates,
			filepath.Join(cwd, ".venv", "bin", "python"),
			filepath.Join(cwd, ".venv", "Scripts", "python.exe"),
		)
	}
	if root := findRepositoryRoot(); root != "" {
		candidates = append(candidates,
			filepath.Join(root, ".venv", "bin", "python"),
			filepath.Join(root, ".venv", "Scripts", "python.exe"),
		)
	}
	for _, name := range []string{"python3", "python"} {
		if path, err := exec.LookPath(name); err == nil {
			candidates = append(candidates, path)
		}
	}
	for _, candidate := range candidates {
		if info, err := os.Stat(candidate); err == nil && !info.IsDir() {
			return candidate, nil
		}
	}
	return "", fmt.Errorf("Python executable not found")
}

func pythonEnvironment() []string {
	env := os.Environ()
	root := findRepositoryRoot()
	if root == "" {
		return env
	}
	current := os.Getenv("PYTHONPATH")
	if current != "" {
		root += string(os.PathListSeparator) + current
	}
	return replaceEnv(env, "PYTHONPATH", root)
}

func replaceEnv(env []string, key, value string) []string {
	prefix := key + "="
	result := make([]string, 0, len(env)+1)
	for _, item := range env {
		if !strings.HasPrefix(item, prefix) {
			result = append(result, item)
		}
	}
	return append(result, prefix+value)
}

func findRepositoryRoot() string {
	starts := []string{}
	if cwd, err := os.Getwd(); err == nil {
		starts = append(starts, cwd)
	}
	if exe, err := os.Executable(); err == nil {
		starts = append(starts, filepath.Dir(exe))
	}
	for _, start := range starts {
		for dir := start; ; dir = filepath.Dir(dir) {
			if _, err := os.Stat(filepath.Join(dir, "jarvis_plugins", "__init__.py")); err == nil {
				return dir
			}
			parent := filepath.Dir(dir)
			if parent == dir {
				break
			}
		}
	}
	return ""
}
