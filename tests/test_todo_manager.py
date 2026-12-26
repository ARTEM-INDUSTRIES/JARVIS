import json
import tempfile
import unittest
from pathlib import Path

from todo_manager import TodoManager


class TodoManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "data" / "tasks.json"
        self.manager = TodoManager(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_add_and_persist_tasks(self):
        self.manager.add_task("Поработать над JARVIS")
        loaded = TodoManager(self.path)
        self.assertEqual(loaded.list_tasks()[0]["title"], "Поработать над JARVIS")
        self.assertFalse(loaded.list_tasks()[0]["completed"])

    def test_separate_manager_instances_see_shared_file_updates(self):
        second = TodoManager(self.path)
        self.manager.add_task("Синхронизация клиентов")
        self.assertEqual(second.list_tasks()[0]["title"], "Синхронизация клиентов")
        second.set_completed_by_id(second.list_tasks()[0]["id"], True)
        self.assertTrue(self.manager.list_tasks()[0]["completed"])

    def test_remove_deletes_task(self):
        self.manager.add_task("Сделать видео")
        self.assertTrue(self.manager.remove_task("Сделать видео"))
        self.assertEqual(self.manager.list_tasks(), [])

    def test_cancel_means_uncomplete_not_delete(self):
        self.manager.add_task("Сделать Shorts")
        self.manager.set_completed("Сделать Shorts", True)
        handled, response, should_open = self.manager.handle_voice("Отмени задачу Сделать Shorts")
        self.assertTrue(handled)
        self.assertTrue(should_open)
        self.assertIn("Снял отметку", response)
        self.assertEqual(len(self.manager.list_tasks()), 1)
        self.assertFalse(self.manager.list_tasks()[0]["completed"])

    def test_voice_add_remove_complete_and_show(self):
        self.assertTrue(self.manager.handle_voice("Добавь задачу: Поиграть в CS")[0])
        self.assertTrue(self.manager.handle_voice("Отметь задачу Поиграть в CS выполненной")[0])
        handled, response, should_open = self.manager.handle_voice("Что у меня в тудулисте?")
        self.assertTrue(handled)
        self.assertTrue(should_open)
        self.assertIn("Поиграть в CS — выполнено", response)
        self.assertTrue(self.manager.handle_voice("Убери задачу Поиграть в CS")[0])
        self.assertEqual(self.manager.list_tasks(), [])

    def test_natural_add_phrase_without_colon(self):
        handled, response, should_open = self.manager.handle_voice(
            "Добавь задачу поработать над Jarvis"
        )
        self.assertTrue(handled)
        self.assertTrue(should_open)
        self.assertIn("Добавил задачу", response)
        self.assertEqual(self.manager.list_tasks()[0]["title"], "поработать над jarvis")

    def test_add_to_do_phrase_variants(self):
        phrases = (
            "Добавь в список задач подготовить релиз",
            "Добавь в todo задачу проверить микрофон",
            "Добавь подготовить README в список задач",
        )
        for phrase in phrases:
            handled, _, should_open = self.manager.handle_voice(phrase)
            self.assertTrue(handled, phrase)
            self.assertTrue(should_open, phrase)
        self.assertEqual(len(self.manager.list_tasks()), 3)

    def test_voice_add_understands_spoken_todo_variants(self):
        phrases = (
            "Добавь ту ду сделать видео",
            "Добавь список задач сделать видео",
            "Добавь в список задач сделать видео",
            "Эй, Джарвис, добавь задачу подготовить релиз",
        )
        for phrase in phrases:
            handled, response, should_open = self.manager.handle_voice(phrase)
            self.assertTrue(handled, phrase)
            self.assertTrue(should_open, phrase)
            self.assertIn("Добавил задачу", response, phrase)
        self.assertEqual(
            [task["title"] for task in self.manager.list_tasks()],
            ["сделать видео", "сделать видео", "сделать видео", "подготовить релиз"],
        )

    def test_open_list_after_jarvis_wake_word_variants(self):
        phrases = (
            "Эй, Жарвис, список задач",
            "Эй, Джарвис, список задач",
            "Hey Jarvis, список задач",
            "Жарвис, список задач",
            "Hey Jarvis, hey Jarvis список задач",
            "Эй, Джарвис, эй, Жарвис, список задач",
        )
        for phrase in phrases:
            handled, _, should_open = self.manager.handle_voice(phrase)
            self.assertTrue(handled, phrase)
            self.assertTrue(should_open, phrase)

    def test_open_list_phrase_variants(self):
        for phrase in ("Открой To-Do", "Покажи список задач", "Добавь список задач"):
            handled, _, should_open = self.manager.handle_voice(phrase)
            self.assertTrue(handled, phrase)
            self.assertTrue(should_open, phrase)

    def test_bare_add_task_asks_for_title_and_opens_list(self):
        handled, response, should_open = self.manager.handle_voice("Добавь задачу")
        self.assertTrue(handled)
        self.assertTrue(should_open)
        self.assertIn("Какую задачу", response)
        self.assertEqual(self.manager.list_tasks(), [])

    def test_follow_up_phrase_completes_pending_add_request(self):
        handled, response, should_open = self.manager.handle_voice("Добавь задачу")
        self.assertTrue(handled)
        self.assertIn("Какую задачу", response)
        self.assertTrue(should_open)

        handled, response, should_open = self.manager.handle_voice("Сделать видео")
        self.assertTrue(handled)
        self.assertIn("Добавил задачу: Сделать видео", response)
        self.assertTrue(should_open)
        self.assertEqual(self.manager.list_tasks()[0]["title"], "Сделать видео")

    def test_pending_add_can_be_cancelled(self):
        self.manager.handle_voice("Добавь задачу")
        handled, response, should_open = self.manager.handle_voice("Отмена")
        self.assertTrue(handled)
        self.assertIn("не добавляю", response.lower())
        self.assertFalse(should_open)
        self.assertEqual(self.manager.list_tasks(), [])

    def test_ambiguous_partial_title_is_not_deleted(self):
        self.manager.add_task("Сделать видео")
        self.manager.add_task("Сделать видео для YouTube")
        self.assertFalse(self.manager.remove_task("Сделать видео"))
        self.assertEqual(len(self.manager.list_tasks()), 2)

    def test_fuzzy_title_match_handles_small_recognition_errors(self):
        task = self.manager.add_task("Сделать видео для YouTube")
        self.assertTrue(self.manager.remove_task("Сделат видео для YouTube"))
        self.assertEqual(self.manager.list_tasks(), [])

    def test_fuzzy_title_match_does_not_choose_between_similar_tasks(self):
        self.manager.add_task("Сделать видео для YouTube")
        self.manager.add_task("Сделать видео для TikTok")
        self.assertFalse(self.manager.remove_task("Сделат видео"))
        self.assertEqual(len(self.manager.list_tasks()), 2)

    def test_fuzzy_title_match_does_not_match_unrelated_task(self):
        self.manager.add_task("Поработать над JARVIS")
        self.assertFalse(self.manager.remove_task("Купить молоко"))
        self.assertEqual(len(self.manager.list_tasks()), 1)

    def test_empty_task_rejected(self):
        with self.assertRaises(ValueError):
            self.manager.add_task("   ")

    def test_json_is_written_as_utf8(self):
        self.manager.add_task("Поработать над JARVIS")
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(payload[0]["title"], "Поработать над JARVIS")


if __name__ == "__main__":
    unittest.main()
