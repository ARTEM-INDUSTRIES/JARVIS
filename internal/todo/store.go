package todo

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"time"
)
type Task struct {
	ID string `json:"id"`
	Title string `json:"title"`
	Completed bool `json:"completed"`
}
type Store struct { path string; mu sync.Mutex }
func DefaultPath() string {
	if runtime.GOOS == "windows" {
		root := os.Getenv("APPDATA")
		if root == "" { root, _ = os.UserConfigDir() }
		return filepath.Join(root, "Jarvis", "tasks.json")
	}
	if runtime.GOOS == "darwin" {
		root, _ := os.UserConfigDir()
		return filepath.Join(root, "Jarvis", "tasks.json")
	}
	root := os.Getenv("XDG_DATA_HOME")
	if root == "" { home, _ := os.UserHomeDir(); root = filepath.Join(home, ".local", "share") }
	return filepath.Join(root, "Jarvis", "tasks.json")
}
func Open(path string) (*Store, error) {
	if strings.TrimSpace(path) == "" { return nil, errors.New("empty To-Do path") }
	s := &Store{path:path}
	if _, err := s.read(); err != nil { return nil, err }
	return s, nil
}
func (s *Store) read() ([]Task, error) {
	data, err := os.ReadFile(s.path)
	if os.IsNotExist(err) { return []Task{}, nil }
	if err != nil { return nil, err }
	var tasks []Task
	if err := json.Unmarshal(data, &tasks); err != nil { return nil, fmt.Errorf("invalid To-Do JSON (left untouched): %w", err) }
	if tasks == nil { tasks = []Task{} }
	return tasks, nil
}
func (s *Store) write(tasks []Task) error {
	if err := os.MkdirAll(filepath.Dir(s.path), 0700); err != nil { return err }
	data, err := json.MarshalIndent(tasks, "", "  ")
	if err != nil { return err }
	tmp := s.path + ".tmp-" + fmt.Sprint(time.Now().UnixNano())
	if err := os.WriteFile(tmp, append(data, '\n'), 0600); err != nil { return err }
	if err := os.Rename(tmp, s.path); err != nil { _ = os.Remove(tmp); return err }
	return nil
}
func (s *Store) List() ([]Task, error) {
	s.mu.Lock(); defer s.mu.Unlock()
	return s.read()
}
func (s *Store) Add(title string) (Task, error) {
	title = strings.Join(strings.Fields(title), " ")
	title = strings.Trim(title, " .,!?;:")
	if title == "" { return Task{}, errors.New("Название задачи не может быть пустым.") }
	if len([]rune(title)) > 200 { return Task{}, errors.New("Название задачи слишком длинное (максимум 200 символов).") }
	s.mu.Lock(); defer s.mu.Unlock()
	tasks, err := s.read(); if err != nil { return Task{}, err }
	id := fmt.Sprintf("%d", time.Now().UnixNano())
	task := Task{ID:id, Title:title}
	tasks = append(tasks, task)
	if err := s.write(tasks); err != nil { return Task{}, err }
	return task, nil
}
