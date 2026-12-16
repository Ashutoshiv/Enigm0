import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from brain.memory import (
    AssistantMemory,
    DEFAULT_MIN_SIMILARITY,
    resolve_memory_path,
    resolve_min_similarity,
)


class DeterministicEmbeddingFunction:
    """Small test-only embedder; avoids model downloads and external services."""

    def __call__(self, input):
        return [[1.0, 0.0, 0.0, 0.0] for _ in input]


class SemanticEmbeddingFunction:
    """Map named test sentences to controlled vectors for relevance tests."""

    VECTORS = {
        "query:project": [1.0, 0.0, 0.0],
        "fact:project": [1.0, 0.0, 0.0],
        "fact:recipe": [0.0, 1.0, 0.0],
        "query:unrelated": [0.0, 0.0, 1.0],
        "query:rank": [1.0, 0.0, 0.0],
        # The high-cosine vector has a larger L2 distance from the query
        # than the medium-cosine vector, so recall must rerank by cosine.
        "fact:high-cosine": [2.0, 0.0, 0.0],
        "fact:medium-cosine": [0.9, (1.0 - 0.9 ** 2) ** 0.5, 0.0],
        "query:threshold": [1.0, 0.0, 0.0],
        "fact:above-threshold": [0.9, (1.0 - 0.9 ** 2) ** 0.5, 0.0],
        "fact:below-threshold": [0.7, (1.0 - 0.7 ** 2) ** 0.5, 0.0],
    }

    def __call__(self, input):
        return [self.VECTORS[value] for value in input]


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

    def test_minimum_similarity_setting_is_configurable_and_validated(self):
        self.assertEqual(
            resolve_min_similarity(environ={"ENIGMO_MEMORY_MIN_SIMILARITY": "0.65"}),
            0.65,
        )
        self.assertEqual(
            resolve_min_similarity(environ={"ENIGMO_MEMORY_MIN_SIMILARITY": "invalid"}),
            DEFAULT_MIN_SIMILARITY,
        )
        self.assertEqual(
            resolve_min_similarity(environ={"ENIGMO_MEMORY_MIN_SIMILARITY": "1.5"}),
            DEFAULT_MIN_SIMILARITY,
        )
        self.assertEqual(resolve_min_similarity(environ={}), DEFAULT_MIN_SIMILARITY)

    def test_unrelated_memories_below_threshold_are_not_recalled(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = AssistantMemory(
                persist_directory=directory,
                embedding_function=SemanticEmbeddingFunction(),
                minimum_similarity=0.40,
            )
            memory.store_memory("fact:project")
            memory.store_memory("fact:recipe")

            recalled = memory.recall_memory("query:project", n_results=2)

            self.assertIn("fact:project", recalled)
            self.assertNotIn("fact:recipe", recalled)

    def test_recall_returns_empty_when_all_candidates_are_below_threshold(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = AssistantMemory(
                persist_directory=directory,
                embedding_function=SemanticEmbeddingFunction(),
                minimum_similarity=0.40,
            )
            memory.store_memory("fact:recipe")

            self.assertEqual(
                memory.recall_memory("query:unrelated"),
                "",
            )

    def test_configured_threshold_excludes_below_threshold_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = AssistantMemory(
                persist_directory=directory,
                embedding_function=SemanticEmbeddingFunction(),
                minimum_similarity=0.80,
            )
            memory.store_memory("fact:above-threshold")
            memory.store_memory("fact:below-threshold")

            recalled = memory.recall_memory("query:threshold", n_results=2)

            self.assertIn("fact:above-threshold", recalled)
            self.assertNotIn("fact:below-threshold", recalled)

    def test_results_are_reranked_by_cosine_similarity_not_l2_distance(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = AssistantMemory(
                persist_directory=directory,
                embedding_function=SemanticEmbeddingFunction(),
                minimum_similarity=0.40,
            )
            memory.store_memory("fact:high-cosine")
            memory.store_memory("fact:medium-cosine")

            recalled = memory.recall_memory("query:rank", n_results=2)

            self.assertEqual(
                recalled.split(),
                ["fact:high-cosine", "fact:medium-cosine"],
            )

    def test_zero_norm_vectors_have_zero_cosine_similarity(self):
        self.assertEqual(
            AssistantMemory._cosine_similarity([1.0, 0.0], [0.0, 0.0]),
            0.0,
        )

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
