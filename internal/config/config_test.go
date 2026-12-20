package config
import ("os"; "path/filepath"; "testing")
func TestLoadExistingConfigShape(t *testing.T) {
	path := filepath.Join(t.TempDir(), "config.yaml")
	data := []byte("llm:\n  url: http://127.0.0.1:11434\n  model: qwen3:8b\n  history_turns: 4\n")
	if err := os.WriteFile(path, data, 0600); err != nil { t.Fatal(err) }
	cfg, err := Load(path); if err != nil { t.Fatal(err) }
	if cfg.LLM.Model != "qwen3:8b" || cfg.LLM.HistoryTurns != 4 { t.Fatalf("unexpected config: %#v", cfg.LLM) }
}
