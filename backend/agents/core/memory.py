"""Per-session AgentMemory with cached all-MiniLM-L6-v2 embeddings + FAISS IndexFlatL2.

Each ResearchOrchestrator run instantiates a fresh, isolated AgentMemory containing
only that session's Finding records. Heavy ML imports (faiss, sentence_transformers)
are loaded lazily and cached at module level so weights are loaded at most once.
"""
import os
import threading
from typing import Any, Optional

_load_lock = threading.Lock()
_faiss_mod: Any = None
_np_mod: Any = None
_cached_model: Any = None
_faiss_checked = False
_model_load_failed = False


def _ensure_faiss() -> tuple[Any, Any]:
    """Lazily import faiss and numpy once per process."""
    global _faiss_mod, _np_mod, _faiss_checked
    if _faiss_checked:
        return _faiss_mod, _np_mod
    with _load_lock:
        if _faiss_checked:
            return _faiss_mod, _np_mod
        try:
            import faiss as _faiss
            import numpy as _np

            _faiss_mod = _faiss
            _np_mod = _np
        except Exception:
            _faiss_mod = None
            _np_mod = None
        _faiss_checked = True
        return _faiss_mod, _np_mod


def get_embedding_model() -> Any:
    """Return a shared cached SentenceTransformer instance (or None if unavailable)."""
    global _cached_model, _model_load_failed
    if _model_load_failed:
        return None
    if _cached_model is not None:
        return _cached_model

    faiss_mod, _ = _ensure_faiss()
    if faiss_mod is None:
        return None

    with _load_lock:
        if _cached_model is not None:
            return _cached_model
        if _model_load_failed:
            return None
        try:
            from sentence_transformers import SentenceTransformer

            try:
                _cached_model = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
            except Exception:
                if os.getenv("HF_HUB_OFFLINE", "").strip() in ("1", "true", "TRUE"):
                    raise
                _cached_model = SentenceTransformer("all-MiniLM-L6-v2")
            return _cached_model
        except Exception:
            _model_load_failed = True
            return None


class AgentMemory:
    """Session-isolated vector memory over Finding records."""

    def __init__(self, dimension: int = 384):
        self.dimension = dimension
        self.entries: list[dict[str, Any]] = []
        self.model = get_embedding_model()
        faiss_mod, np_mod = _ensure_faiss() if self.model is not None else (None, None)
        self._np = np_mod
        self.use_faiss = bool(faiss_mod is not None and np_mod is not None and self.model is not None)
        self.index = faiss_mod.IndexFlatL2(dimension) if self.use_faiss else None

    def add_finding(self, finding_id: int, text: str, kind: Optional[str] = None) -> None:
        if not text or not text.strip():
            return
        cleaned = text.strip()
        self.entries.append(
            {
                "finding_id": finding_id,
                "text": cleaned,
                "kind": kind,
            }
        )
        if self.use_faiss and self.index is not None:
            embedding = self._np.asarray(self.model.encode([cleaned]), dtype="float32")
            self.index.add(embedding)

    def add_fact(self, text: str) -> None:
        """Backward-compatible wrapper for text-only insertion."""
        self.add_finding(finding_id=len(self.entries) + 1, text=text)

    def retrieve_relevant_with_scores(self, query: str, k: int = 3) -> list[dict[str, Any]]:
        """Retrieve top-k (or fewer if < k exist) findings with 1-based rank and float score."""
        if not self.entries or k <= 0:
            return []

        top_k = min(k, len(self.entries))

        if self.use_faiss and self.index is not None and self.index.ntotal > 0:
            query_vec = self._np.asarray(self.model.encode([query]), dtype="float32")
            distances, indices = self.index.search(query_vec, top_k)
            results: list[dict[str, Any]] = []
            for rank_idx, (dist, entry_idx) in enumerate(zip(distances[0], indices[0]), start=1):
                if entry_idx < 0 or entry_idx >= len(self.entries):
                    continue
                entry = self.entries[int(entry_idx)]
                score = float(1.0 / (1.0 + max(0.0, float(dist))))
                results.append(
                    {
                        "finding_id": entry["finding_id"],
                        "text": entry["text"],
                        "kind": entry["kind"],
                        "rank": rank_idx,
                        "score": score,
                    }
                )
            return results

        # Deterministic keyword-overlap fallback when FAISS/model weights are unavailable
        qwords = {w.lower().strip(".,;:!?()[]{}") for w in query.split() if w.strip()}
        scored: list[tuple[float, int, dict[str, Any]]] = []
        for idx, entry in enumerate(self.entries):
            doc_words = {
                w.lower().strip(".,;:!?()[]{}") for w in entry["text"].split() if w.strip()
            }
            overlap = len(qwords & doc_words) if qwords else 0
            score = float(overlap / max(1, len(qwords)))
            scored.append((score, -idx, entry))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [
            {
                "finding_id": entry["finding_id"],
                "text": entry["text"],
                "kind": entry["kind"],
                "rank": rank_idx,
                "score": float(score),
            }
            for rank_idx, (score, _, entry) in enumerate(scored[:top_k], start=1)
        ]

    def retrieve_relevant(self, query: str, k: int = 3) -> list[str]:
        """Return only the text statements of the top-k retrieved findings."""
        return [item["text"] for item in self.retrieve_relevant_with_scores(query, k=k)]
