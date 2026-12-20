package config

import (
	"fmt"
	"os"
	"gopkg.in/yaml.v3"
)

type Config struct {
	Personality string `yaml:"personality"`
	LLM LLMConfig `yaml:"llm"`
}
type LLMConfig struct {
	URL string `yaml:"url"`
	Model string `yaml:"model"`
	Temperature float64 `yaml:"temperature"`
	KeepAlive string `yaml:"keep_alive"`
	HistoryTurns int `yaml:"history_turns"`
}
func Defaults() Config {
	return Config{
		Personality:"You are Jarvis, a helpful desktop voice assistant. Keep spoken answers concise.",
		LLM:LLMConfig{URL:"http://localhost:11434", Model:"qwen3:8b", Temperature:0.7, KeepAlive:"30m", HistoryTurns:6},
	}
}
func Load(path string) (Config, error) {
	cfg := Defaults()
	data, err := os.ReadFile(path)
	if err != nil {
		if os.IsNotExist(err) { return cfg, nil }
		return Config{}, fmt.Errorf("read %s: %w", path, err)
	}
	if err := yaml.Unmarshal(data, &cfg); err != nil { return Config{}, fmt.Errorf("parse %s: %w", path, err) }
	if cfg.LLM.URL == "" || cfg.LLM.Model == "" || cfg.LLM.HistoryTurns < 1 {
		return Config{}, fmt.Errorf("llm.url, llm.model and positive llm.history_turns are required")
	}
	return cfg, nil
}
