package ollama

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"time"
)
type Message struct {
	Role string `json:"role"`
	Content string `json:"content"`
}
type Client struct {
	baseURL, model, keepAlive string
	temperature float64
	http *http.Client
}
func New(baseURL, model string, temperature float64, keepAlive string) *Client {
	return &Client{baseURL:strings.TrimRight(baseURL, "/"), model:model, temperature:temperature,
		keepAlive:keepAlive, http:&http.Client{Timeout:0}}
}
func (c *Client) Chat(ctx context.Context, system string, history []Message) (string, error) {
	messages := make([]Message, 0, len(history)+1)
	if strings.TrimSpace(system) != "" { messages = append(messages, Message{Role:"system", Content:system}) }
	messages = append(messages, history...)
	payload := struct {
		Model string `json:"model"`
		Messages []Message `json:"messages"`
		Stream bool `json:"stream"`
		KeepAlive string `json:"keep_alive,omitempty"`
		Options map[string]any `json:"options,omitempty"`
	}{Model:c.model, Messages:messages, Stream:false, KeepAlive:c.keepAlive,
		Options:map[string]any{"temperature":c.temperature}}
	body, err := json.Marshal(payload)
	if err != nil { return "", fmt.Errorf("encode Ollama request: %w", err) }
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.baseURL+"/api/chat", bytes.NewReader(body))
	if err != nil { return "", err }
	req.Header.Set("Content-Type", "application/json")
	resp, err := c.http.Do(req)
	if err != nil { return "", fmt.Errorf("connect to Ollama at %s: %w", c.baseURL, err) }
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		var apiErr struct { Error string `json:"error"` }
		_ = json.NewDecoder(resp.Body).Decode(&apiErr)
		if apiErr.Error == "" { apiErr.Error = resp.Status }
		return "", fmt.Errorf("Ollama API: %s", apiErr.Error)
	}
	var result struct { Message Message `json:"message"` }
	if err := json.NewDecoder(resp.Body).Decode(&result); err != nil { return "", fmt.Errorf("decode Ollama response: %w", err) }
	answer := strings.TrimSpace(result.Message.Content)
	if answer == "" { return "", fmt.Errorf("Ollama returned an empty response") }
	return answer, nil
}
var _ = time.Second
