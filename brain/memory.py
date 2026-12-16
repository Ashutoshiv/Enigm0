"""Persistent personal memory backed by a local ChromaDB database."""

from pathlib import Path
import math
import os
import uuid

import chromadb
from chromadb.utils import embedding_functions


DEFAULT_EMBEDDING_MODEL = "all-MiniLM-L6-v2"
DEFAULT_MIN_SIMILARITY = 0.40
MIN_SIMILARITY_ENV = "ENIGMO_MEMORY_MIN_SIMILARITY"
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


def resolve_min_similarity(value=None, environ=None):
    """Resolve the minimum cosine similarity, falling back safely if invalid."""
    env = os.environ if environ is None else environ
    configured_value = (
        value if value is not None else env.get(MIN_SIMILARITY_ENV)
    )

    if configured_value is None or not str(configured_value).strip():
        return DEFAULT_MIN_SIMILARITY

    try:
        threshold = float(configured_value)
    except (TypeError, ValueError):
        threshold = float("nan")

    if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        print(
            f"[!] Invalid {MIN_SIMILARITY_ENV}; "
            f"using the default threshold {DEFAULT_MIN_SIMILARITY:.2f}."
        )
        return DEFAULT_MIN_SIMILARITY

    return threshold


class AssistantMemory:
    """Store and retrieve facts from a persistent local vector collection."""

    def __init__(
        self,
        persist_directory=None,
        embedding_function=None,
        model_name=None,
        minimum_similarity=None,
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

        self.minimum_similarity = resolve_min_similarity(minimum_similarity)

        # Keep the existing collection and its index configuration intact.
        # Candidate vectors are re-scored with cosine similarity below, so
        # older databases using Chroma's default L2 metric need no migration.
        self.collection = self.client.get_or_create_collection(
            name="user_facts",
            embedding_function=None,
        )
        print(
            "[*] Memory Core Initialized "
            f"(persistent database: {self.persist_directory}; "
            f"minimum cosine similarity: {self.minimum_similarity:.2f})."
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

    @staticmethod
    def _cosine_similarity(left, right):
        """Compute cosine similarity without depending on Chroma's index metric."""
        try:
            left_values = [float(value) for value in left]
            right_values = [float(value) for value in right]
        except (TypeError, ValueError):
            return 0.0

        if (
            not left_values
            or len(left_values) != len(right_values)
            or any(not math.isfinite(value) for value in left_values)
            or any(not math.isfinite(value) for value in right_values)
        ):
            return 0.0

        dot_product = sum(
            left_value * right_value
            for left_value, right_value in zip(left_values, right_values)
        )
        left_norm_squared = sum(value * value for value in left_values)
        right_norm_squared = sum(value * value for value in right_values)

        if left_norm_squared <= 0.0 or right_norm_squared <= 0.0:
            return 0.0

        similarity = dot_product / math.sqrt(
            left_norm_squared * right_norm_squared
        )
        if not math.isfinite(similarity):
            return 0.0

        # Guard against tiny floating-point excursions outside [-1, 1].
        return max(-1.0, min(1.0, similarity))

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
        """Return only sufficiently similar facts, ranked by cosine similarity."""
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

        query_embedding = self._embed(query)

        # Retrieve a wider candidate pool than the final response limit. This
        # reduces the chance that L2 candidate ordering hides a better cosine
        # match, while keeping the query bounded by the collection size.
        candidate_limit = min(result_limit * 5, count)
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=candidate_limit,
            include=["documents", "embeddings"],
        )

        document_batches = results.get("documents")
        embedding_batches = results.get("embeddings")
        if (
            document_batches is None
            or len(document_batches) == 0
            or embedding_batches is None
            or len(embedding_batches) == 0
        ):
            return ""

        documents = document_batches[0] or []
        stored_embeddings = embedding_batches[0]
        scored_documents = []

        for document, stored_embedding in zip(documents, stored_embeddings):
            if not isinstance(document, str) or not document.strip():
                continue

            similarity = self._cosine_similarity(
                query_embedding,
                stored_embedding,
            )
            if similarity >= self.minimum_similarity:
                scored_documents.append((similarity, document))

        if not scored_documents:
            return ""

        scored_documents.sort(key=lambda item: item[0], reverse=True)
        selected_documents = [
            document
            for _, document in scored_documents[:result_limit]
        ]

        print(
            f"[*] Recalled {len(selected_documents)} relevant fact(s) "
            f"(minimum cosine similarity: {self.minimum_similarity:.2f})."
        )
        return " ".join(selected_documents)


if __name__ == "__main__":
    memory = AssistantMemory()
    memory.store_memory("My favorite programming language is Python.")
    memory.store_memory("I am building a local AI assistant named ENIGM0.")
    print("\n--- Testing Recall ---")
    print(memory.recall_memory("What programming language do I like?"))
