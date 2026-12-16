"""Persistent personal memory backed by a local ChromaDB database."""

from pathlib import Path
import os
import uuid

import chromadb
from chromadb.utils import embedding_functions


DEFAULT_EMBEDDING_MODEL = "all-MiniLM-L6-v2"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PERSIST_DIRECTORY = Path(__file__).resolve().parent / "memory_data"


def resolve_memory_path(persist_directory=None, environ=None):
    """Resolve memory storage independently of the process working directory.

    Relative ENIGMO_MEMORY_PATH values are interpreted relative to the project
    root. The default stays at brain/memory_data, preserving the previous
    project-root installation location.
    """
    env = os.environ if environ is None else environ
    configured_path = (
        persist_directory
        if persist_directory is not None
        else env.get("ENIGMO_MEMORY_PATH")
    )

    if configured_path is None or not str(configured_path).strip():
        return DEFAULT_PERSIST_DIRECTORY.resolve()

    path = Path(configured_path).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path

    return path.resolve()


class AssistantMemory:
    """Store and retrieve facts from a persistent local vector collection."""

    def __init__(
        self,
        persist_directory=None,
        embedding_function=None,
        model_name=None,
    ):
        self.persist_directory = resolve_memory_path(persist_directory)
        self.persist_directory.mkdir(parents=True, exist_ok=True)

        # Chroma persists writes automatically; no explicit persist() call is
        # needed. Keep the default path stable even when launched outside root.
        self.client = chromadb.PersistentClient(
            path=str(self.persist_directory)
        )

        configured_model = (
            model_name
            or os.getenv("ENIGMO_MEMORY_MODEL", DEFAULT_EMBEDDING_MODEL)
        )
        self.embedding_model = str(configured_model).strip() or DEFAULT_EMBEDDING_MODEL

        # Tests may inject a deterministic local embedder. The production
        # default remains the same MiniLM model used by earlier ENIGM0 builds,
        # preserving vector dimensionality and semantic compatibility.
        self.sentence_transformer_ef = embedding_function
        if self.sentence_transformer_ef is None:
            self.sentence_transformer_ef = (
                embedding_functions.SentenceTransformerEmbeddingFunction(
                    model_name=self.embedding_model,
                    device="cpu",
                )
            )

        # Compute embeddings explicitly so test embedders need not be
        # registered with Chroma's persisted collection configuration.
        self.collection = self.client.get_or_create_collection(
            name="user_facts",
            embedding_function=None,
        )
        print(
            "[*] Memory Core Initialized "
            f"(persistent database: {self.persist_directory})."
        )

    def _embed(self, text):
        """Return one validated Chroma-compatible embedding vector."""
        embeddings = self.sentence_transformer_ef([text])
        if embeddings is None or len(embeddings) != 1:
            raise ValueError("The memory embedding model returned an invalid result.")

        vector = embeddings[0]
        if hasattr(vector, "tolist"):
            vector = vector.tolist()

        try:
            result = [float(value) for value in vector]
        except (TypeError, ValueError) as exc:
            raise ValueError("The memory embedding model returned an invalid vector.") from exc

        if not result:
            raise ValueError("The memory embedding model returned an empty vector.")

        return result

    def store_memory(self, text_fact):
        """Save a fact to disk-backed storage."""
        if not isinstance(text_fact, str) or not text_fact.strip():
            raise ValueError("Memory facts must be non-empty text.")

        doc_id = f"mem_{uuid.uuid4().hex}"
        self.collection.add(
            documents=[text_fact],
            embeddings=[self._embed(text_fact)],
            ids=[doc_id],
        )
        # Do not echo personal memory contents into terminal/service logs.
        print("[*] Memory stored in the persistent database.")
        return doc_id

    def recall_memory(self, query, n_results=2):
        """Return the closest stored facts for a text query."""
        if not isinstance(query, str) or not query.strip():
            return ""

        count = self.collection.count()
        if count == 0:
            return ""

        try:
            result_limit = int(n_results)
        except (TypeError, ValueError):
            result_limit = 2

        if result_limit <= 0:
            return ""

        results = self.collection.query(
            query_embeddings=[self._embed(query)],
            n_results=min(result_limit, count),
        )

        documents = (results.get("documents") or [[]])[0] or []
        if not documents:
            return ""

        memory_context = " ".join(documents)
        print(f"[*] Recalled {len(documents)} fact(s) from persistent memory.")
        return memory_context


if __name__ == "__main__":
    memory = AssistantMemory()
    memory.store_memory("My favorite programming language is Python.")
    memory.store_memory("I am building a local AI assistant named ENIGM0.")
    print("\n--- Testing Recall ---")
    print(memory.recall_memory("What programming language do I like?"))
