import tempfile
import unittest
from pathlib import Path

from command_manager import CommandManager


class CommandManagerMatchingTests(unittest.TestCase):
    def make_manager(self, command_files):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        commands = Path(directory.name) / "commands"
        commands.mkdir()
        for filename, content in command_files.items():
            (commands / filename).write_text(content, encoding="utf-8")
        return CommandManager(Path(directory.name))

    def test_show_command_dispatches_sequence_with_exact_trigger(self):
        manager = self.make_manager({
            "morning_show.yaml": (
                "name: morning_show\n"
                "type: show\n"
                "triggers:\n  - включи утреннее шоу\n"
                "steps:\n  - weather\n  - news\n  - closing\n"
                "closing: Приятного дня!\n"
            )
        })
        result = manager.dispatch("Джарвис, включи утреннее шоу")
        self.assertIsNotNone(result)
        self.assertEqual(result["show"]["steps"], ["weather", "news", "closing"])
        self.assertEqual(result["show"]["closing"], "Приятного дня!")
        self.assertFalse(result["shutdown"])

    def test_show_command_matches_small_transcription_error(self):
        manager = self.make_manager({
            "morning_show.yaml": (
                "name: morning_show\n"
                "type: show\n"
                "triggers:\n  - включи утреннее шоу\n"
                "steps:\n  - weather\n"
            )
        })
        result = manager.dispatch("Джарвис, включи утреннее шоо")
        self.assertIsNotNone(result)
        self.assertEqual(result["show"]["steps"], ["weather"])

    def test_fuzzy_matching_allows_words_around_a_mistyped_trigger(self):
        manager = self.make_manager({
            "joke.yaml": (
                "name: joke\n"
                "type: voice\n"
                "triggers:\n  - расскажи анекдот\n"
                "response:\n  - Хорошо!\n"
            )
        })
        result = manager.dispatch("Джарвис, пожалуйста, расскажи анегдот")
        self.assertIsNotNone(result)
        self.assertEqual(result["response"], "Хорошо!")

    def test_destructive_command_does_not_use_fuzzy_matching(self):
        manager = self.make_manager({
            "shutdown.yaml": (
                "name: shutdown\n"
                "type: shutdown\n"
                "triggers:\n  - выключи джарвис\n"
            )
        })
        self.assertIsNone(manager.dispatch("выключи джарвиc"))

    def test_job_command_does_not_use_fuzzy_matching(self):
        manager = self.make_manager({
            "job.yaml": (
                "name: safe_job\n"
                "type: job\n"
                "triggers:\n  - запусти резервное копирование\n"
                "command:\n  - echo\n  - backup\n"
            )
        })
        self.assertIsNone(manager.dispatch("запусти резервное копированее"))

    def test_destructive_command_still_matches_exact_trigger(self):
        manager = self.make_manager({
            "shutdown.yaml": (
                "name: shutdown\n"
                "type: shutdown\n"
                "triggers:\n  - выключи джарвис\n"
            )
        })
        result = manager.dispatch("пожалуйста, выключи джарвис")
        self.assertIsNotNone(result)
        self.assertTrue(result["shutdown"])

    def test_unrelated_phrase_does_not_match(self):
        manager = self.make_manager({
            "morning_show.yaml": (
                "name: morning_show\n"
                "type: show\n"
                "triggers:\n  - включи утреннее шоу\n"
                "steps:\n  - weather\n"
            )
        })
        self.assertIsNone(manager.dispatch("какая сегодня погода"))


if __name__ == "__main__":
    unittest.main()
