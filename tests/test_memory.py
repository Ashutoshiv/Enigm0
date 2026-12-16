import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from brain.memory import AssistantMemory, resolve_memory_path


class DeterministicEmbeddingFunction:
    """Small test-only embedder; avoids model downloads and external services."""

    def __call__(self, input):
        return [[1.0, 0.0, 0.0, 0.0] for _ in input]


class AssistantMemoryTests(unittest.TestCase):
    def test_store_and_recall_uses_persistent_collection(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = AssistantMemory(
                persist_directory=directory,
                embedding_function=DeterministicEmbeddingFunction(),
            )

            memory.store_memory("I use Arch Linux with Hyprland.")
            recalled = memory.recall_memory("Which desktop system do I use?")

            self.assertIn("Arch Linux with Hyprland", recalled)

    def test_empty_database_and_invalid_queries_return_empty_text(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = AssistantMemory(
                persist_directory=directory,
                embedding_function=DeterministicEmbeddingFunction(),
            )

            self.assertEqual(memory.recall_memory("anything"), "")
            self.assertEqual(memory.recall_memory(""), "")
            self.assertEqual(memory.recall_memory("anything", n_results=0), "")

    def test_recall_result_count_is_clamped_to_existing_records(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = AssistantMemory(
                persist_directory=directory,
                embedding_function=DeterministicEmbeddingFunction(),
            )
            memory.store_memory("Only one fact is stored.")

            self.assertEqual(
                memory.recall_memory("find it", n_results=20),
                "Only one fact is stored.",
            )

    def test_empty_facts_are_rejected_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = AssistantMemory(
                persist_directory=directory,
                embedding_function=DeterministicEmbeddingFunction(),
            )

            for fact in ("", "   ", None, 42):
                with self.subTest(fact=fact):
                    with self.assertRaises(ValueError):
                        memory.store_memory(fact)

            self.assertEqual(memory.collection.count(), 0)

    def test_storage_default_is_independent_of_current_working_directory(self):
        expected = (Path(__file__).resolve().parents[1] / "brain" / "memory_data").resolve()

        with tempfile.TemporaryDirectory() as other_directory:
            previous = Path.cwd()
            try:
                os.chdir(other_directory)
                actual = resolve_memory_path(environ={})
            finally:
                os.chdir(previous)

        self.assertEqual(actual, expected)

    def test_relative_environment_path_is_resolved_from_project_root(self):
        actual = resolve_memory_path(environ={"ENIGMO_MEMORY_PATH": "var/enigmo-memory"})
        expected = (Path(__file__).resolve().parents[1] / "var" / "enigmo-memory").resolve()

        self.assertEqual(actual, expected)

    def test_memory_survives_a_real_python_process_restart(self):
        project_root = Path(__file__).resolve().parents[1]
        test_program = r'''
import sys
from brain.memory import AssistantMemory

class DeterministicEmbeddingFunction:
    def __call__(self, input):
        return [[1.0, 0.0, 0.0, 0.0] for _ in input]

memory = AssistantMemory(
    persist_directory=sys.argv[2],
    embedding_function=DeterministicEmbeddingFunction(),
)
if sys.argv[1] == "write":
    memory.store_memory("I am building ENIGM0 on Arch Linux.")
    print("WRITE_OK")
else:
    print("RESTART_RECALL=" + memory.recall_memory("What project and operating system?"))
'''

        with tempfile.TemporaryDirectory() as directory:
            env = os.environ.copy()
            existing_pythonpath = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = (
                str(project_root)
                if not existing_pythonpath
                else str(project_root) + os.pathsep + existing_pythonpath
            )

            writer = subprocess.run(
                [sys.executable, "-c", test_program, "write", directory],
                cwd=directory,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(
                writer.returncode,
                0,
                msg=f"Memory writer process failed:\n{writer.stdout}\n{writer.stderr}",
            )
            self.assertIn("WRITE_OK", writer.stdout)

            # The second Python process simulates ENIGM0 starting after a restart.
            reader = subprocess.run(
                [sys.executable, "-c", test_program, "read", directory],
                cwd=directory,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(
                reader.returncode,
                0,
                msg=f"Memory reader process failed:\n{reader.stdout}\n{reader.stderr}",
            )
            self.assertIn(
                "I am building ENIGM0 on Arch Linux.",
                reader.stdout,
            )


if __name__ == "__main__":
    unittest.main()
