"""Strict Pydantic v2 schemas for structured agent outputs."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class PlannerOutput(BaseModel):
    queries: list[str]

    @field_validator("queries")
    @classmethod
    def validate_queries(cls, value: list[str]) -> list[str]:
        if not isinstance(value, list):
            raise ValueError("queries must be a list of strings")
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in value:
            if not isinstance(raw, str):
                raise ValueError("each query must be a string")
            q = " ".join(raw.split()).strip()
            if not q:
                raise ValueError("queries cannot contain empty strings")
            key = q.lower()
            if key in seen:
                raise ValueError(f"duplicate query detected: {q!r}")
            seen.add(key)
            cleaned.append(q)
        if not (1 <= len(cleaned) <= 5):
            raise ValueError("queries must contain between 1 and 5 non-empty unique queries")
        return cleaned


class SourceItem(BaseModel):
    source_key: str
    type: Literal["web", "arxiv"]
    title: Optional[str] = None
    url: Optional[str] = None
    authors: Optional[list[str]] = None
    published_date: Optional[str] = None
    snippet: Optional[str] = None

    @field_validator("source_key")
    @classmethod
    def validate_source_key(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("source_key must not be empty")
        return cleaned

    @field_validator("title", "url", "published_date", "snippet", mode="before")
    @classmethod
    def empty_str_to_none(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value

    @field_validator("authors", mode="before")
    @classmethod
    def clean_authors(cls, value):
        if value is None:
            return None
        if isinstance(value, list):
            cleaned = [str(a).strip() for a in value if isinstance(a, str) and a.strip()]
            return cleaned or None
        return None


class FindingItem(BaseModel):
    kind: Literal["claim", "finding", "contradiction", "gap"]
    statement: str
    source_keys: list[str] = Field(default_factory=list)

    @field_validator("statement")
    @classmethod
    def validate_statement(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("statement must not be empty")
        return cleaned

    @field_validator("source_keys")
    @classmethod
    def clean_source_keys(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        cleaned: list[str] = []
        for k in value:
            if isinstance(k, str):
                key = k.strip()
                if key and key not in seen:
                    seen.add(key)
                    cleaned.append(key)
        return cleaned


class AnalysisOutput(BaseModel):
    items: list[FindingItem] = Field(min_length=1)


def sanitize_analysis_output(
    output: AnalysisOutput,
    valid_source_keys: set[str],
    *,
    strict: bool = False,
) -> AnalysisOutput:
    """Validate/sanitize FindingItems against known session source keys.

    - Drops any source_keys not in `valid_source_keys`.
    - Contradictions require >= 2 valid sources (raises if `strict`, else downgrades
      to 'finding' when 1 source remains or drops when 0 remain).
    - Claims/findings require >= 1 valid source when known sources exist (raises if
      `strict`, else drops if 0 remain).
    - Gaps may have 0 sources.
    """
    sanitized: list[FindingItem] = []
    for item in output.items:
        unknown = [k for k in item.source_keys if k not in valid_source_keys]
        if strict and unknown:
            raise ValueError(f"Unknown source_keys referenced: {unknown}")

        known_keys = [k for k in item.source_keys if k in valid_source_keys]

        if item.kind == "contradiction" and len(known_keys) < 2:
            if strict:
                raise ValueError(
                    f"Contradiction finding must cite at least 2 valid sources: {item.statement!r}"
                )
            if len(known_keys) == 1:
                sanitized.append(
                    FindingItem(kind="finding", statement=item.statement, source_keys=known_keys)
                )
            continue

        if item.kind in ("claim", "finding") and valid_source_keys and len(known_keys) < 1:
            if strict:
                raise ValueError(
                    f"{item.kind} must cite at least 1 valid source: {item.statement!r}"
                )
            continue

        sanitized.append(
            FindingItem(kind=item.kind, statement=item.statement, source_keys=known_keys)
        )

    if not sanitized:
        raise ValueError("Analysis produced no valid findings grounded in session sources.")

    return AnalysisOutput(items=sanitized)


class HypothesisItem(BaseModel):
    statement: str
    independent_variable: str
    dependent_variable: str
    verification_method: str
    evidence_indices: list[int] = Field(default_factory=list)

    @field_validator(
        "statement",
        "independent_variable",
        "dependent_variable",
        "verification_method",
    )
    @classmethod
    def validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("hypothesis field must not be empty")
        return cleaned

    @field_validator("evidence_indices")
    @classmethod
    def clean_indices(cls, value: list[int]) -> list[int]:
        seen: set[int] = set()
        cleaned: list[int] = []
        for idx in value:
            if isinstance(idx, int) and idx >= 0 and idx not in seen:
                seen.add(idx)
                cleaned.append(idx)
        return cleaned


class HypothesisOutput(BaseModel):
    hypotheses: list[HypothesisItem] = Field(min_length=2, max_length=3)


class SynthesisOutput(BaseModel):
    report_markdown: str

    @field_validator("report_markdown")
    @classmethod
    def validate_markdown(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("report_markdown must not be empty")
        return cleaned
