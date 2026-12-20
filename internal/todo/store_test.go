package todo
import ("path/filepath"; "testing")
func TestAddAndReload(t *testing.T) {
	path := filepath.Join(t.TempDir(), "tasks.json")
	s, err := Open(path); if err != nil { t.Fatal(err) }
	task, err := s.Add("  Проверить Go-порт  "); if err != nil { t.Fatal(err) }
	if task.Title != "Проверить Go-порт" { t.Fatalf("unexpected title: %q", task.Title) }
	reloaded, err := Open(path); if err != nil { t.Fatal(err) }
	tasks, err := reloaded.List(); if err != nil { t.Fatal(err) }
	if len(tasks) != 1 || tasks[0].ID != task.ID { t.Fatalf("unexpected persisted tasks: %#v", tasks) }
}
