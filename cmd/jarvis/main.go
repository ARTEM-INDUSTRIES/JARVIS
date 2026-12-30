package main

import (
	"bufio"
	"context"
	"flag"
	"fmt"
	"os"
	"strings"
	"time"

	"github.com/artem-industries/jarvis/cmd/jarvis/cli_commands"
	"github.com/artem-industries/jarvis/internal/config"
	"github.com/artem-industries/jarvis/internal/ollama"
	"github.com/artem-industries/jarvis/internal/todo"
)

func main() {
	// Route plugin/runtime commands to the shared Python SDK before parsing Go flags.
	if handled, code := clicommands.Dispatch(os.Args[1:]); handled {
		os.Exit(code)
	}

	configPath := flag.String("config", "config.yaml", "path to the existing Jarvis YAML configuration")
	check := flag.Bool("check", false, "validate configuration and exit")
	flag.Parse()
	cfg, err := config.Load(*configPath)
	if err != nil { fatalf("configuration: %v", err) }
	if *check {
		fmt.Printf("JARVIS Go migration prototype: config OK (model %s)\n", cfg.LLM.Model)
		return
	}
	fmt.Println("JARVIS Go migration prototype")
	fmt.Println("Text console only. Voice capture, QML UI and desktop integration are not migrated yet.")
	fmt.Println("Type a message, or /quit to exit.")
	client := ollama.New(cfg.LLM.URL, cfg.LLM.Model, cfg.LLM.Temperature, cfg.LLM.KeepAlive)
	store, err := todo.Open(todo.DefaultPath())
	if err != nil { fatalf("todo store: %v", err) }
	scanner := bufio.NewScanner(os.Stdin)
	history := make([]ollama.Message, 0, cfg.LLM.HistoryTurns*2)
	for {
		fmt.Print("You> ")
		if !scanner.Scan() { break }
		input := strings.TrimSpace(scanner.Text())
		if input == "" { continue }
		if input == "/quit" || input == "/exit" { break }
		if strings.HasPrefix(strings.ToLower(input), "/todo add ") {
			task, e := store.Add(strings.TrimSpace(input[len("/todo add "):]))
			if e != nil { fmt.Println("Jarvis>", e) } else { fmt.Println("Jarvis> Добавил задачу:", task.Title) }
			continue
		}
		if input == "/todo" {
			tasks, e := store.List()
			if e != nil { fmt.Println("Jarvis>", e); continue }
			if len(tasks) == 0 { fmt.Println("Jarvis> Ваш список задач пока пуст."); continue }
			for _, task := range tasks {
				mark := " "
				if task.Completed { mark = "x" }
				fmt.Printf("[%s] %s\n", mark, task.Title)
			}
			continue
		}
		history = append(history, ollama.Message{Role:"user", Content:input})
		if len(history) > cfg.LLM.HistoryTurns*2 {
			history = append([]ollama.Message(nil), history[len(history)-cfg.LLM.HistoryTurns*2:]...)
		}
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Minute)
		answer, e := client.Chat(ctx, cfg.Personality, history)
		cancel()
		if e != nil {
			fmt.Println("Jarvis> Не удалось связаться с Ollama:", e)
			history = history[:len(history)-1]
			continue
		}
		fmt.Println("Jarvis>", answer)
		history = append(history, ollama.Message{Role:"assistant", Content:answer})
	}
	if err := scanner.Err(); err != nil { fatalf("input: %v", err) }
}
func fatalf(format string, args ...any) {
	fmt.Fprintf(os.Stderr, "jarvis: "+format+"\n", args...)
	os.Exit(1)
}
