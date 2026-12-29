"""AnalysisAgent: extracts structured, source-grounded findings from Search sources."""
import asyncio

from agents.core.llm_client import get_shared_client
from agents.logic import agenerate_validated_json, generate_validated_json
from schemas.agent_outputs import AnalysisOutput, SourceItem, sanitize_analysis_output

_ANALYSIS_BATCH_SIZE = 6


def format_sources_for_analysis(sources: list[SourceItem]) -> str:
    blocks: list[str] = []
    for src in sources:
        authors_str = ", ".join(src.authors) if src.authors else "Unknown"
        limit = 1800 if src.type == "upload" else 1200
        snippet = (src.snippet or "")[:limit]
        blocks.append(
            f"[{src.source_key}] ({src.type})\n"
            f"Title: {src.title or 'None'}\n"
            f"URL: {src.url or 'None'}\n"
            f"Authors: {authors_str}\n"
            f"Published: {src.published_date or 'Unknown'}\n"
            f"Snippet: {snippet}"
        )
    return "\n\n---\n\n".join(blocks)


class AnalysisAgent:
    """Reasons over collected sources and produces strictly grounded AnalysisOutput."""

    def __init__(self, llm=None):
        self._llm = llm
        self.system_prompt = (
            "You are the Analysis Agent for ResearchPilot AI. "
            "Thoroughly examine all provided sources — including recent papers from the past 2 years (abstracts and full extracts) "
            "as well as any user-uploaded PDFs, documents, or images (type 'upload'). "
            "Focus directly on the user's main research objective and extract factual findings, claims, contradictions, and open research gaps.\n\n"
            "STRICT RULES:\n"
            "1. Only use information present in the provided sources and user uploads.\n"
            "2. Cite ONLY valid source keys (e.g. 'S1', 'S2') in source_keys.\n"
            "3. A 'contradiction' MUST reference at least 2 valid source_keys.\n"
            "4. Each 'claim' or 'finding' MUST reference at least 1 valid source_key.\n"
            "5. A 'gap' may have an empty source_keys list [].\n"
            "6. Respond ONLY with valid JSON matching:\n"
            '{"items": [{"kind": "finding|claim|contradiction|gap", "statement": "...", "source_keys": ["S1"]}]}'
        )

    @property
    def llm(self):
        return self._llm or get_shared_client()

    @llm.setter
    def llm(self, value):
        self._llm = value

    def _build_prompt(self, research_topic: str, sources: list[SourceItem]) -> str:
        formatted = format_sources_for_analysis(sources)
        valid_keys = ", ".join(s.source_key for s in sources)
        return (
            f"Research Topic: {research_topic}\n"
            f"Valid Source Keys: [{valid_keys}]\n\n"
            f"Sources:\n{formatted}\n\n"
            "Extract key findings, claims, contradictions (with >= 2 sources), and gaps as strict JSON."
        )

    def _make_validator(self, valid_keys: set[str]):
        def _validate(parsed: AnalysisOutput, is_retry: bool) -> AnalysisOutput:
            return sanitize_analysis_output(parsed, valid_keys, strict=not is_retry)

        return _validate

    def analyze_sources(self, research_topic: str, sources: list[SourceItem]) -> AnalysisOutput:
        if len(sources) <= _ANALYSIS_BATCH_SIZE:
            valid_keys = {s.source_key for s in sources}
            return generate_validated_json(
                self.llm,
                self._build_prompt(research_topic, sources),
                self.system_prompt,
                AnalysisOutput,
                post_validator=self._make_validator(valid_keys),
            )

        merged_items = []
        for idx in range(0, len(sources), _ANALYSIS_BATCH_SIZE):
            batch = sources[idx : idx + _ANALYSIS_BATCH_SIZE]
            valid_keys = {s.source_key for s in batch}
            batch_out = generate_validated_json(
                self.llm,
                self._build_prompt(research_topic, batch),
                self.system_prompt,
                AnalysisOutput,
                post_validator=self._make_validator(valid_keys),
            )
            merged_items.extend(batch_out.items)
        return AnalysisOutput(items=merged_items)

    async def aanalyze_sources(
        self, research_topic: str, sources: list[SourceItem]
    ) -> AnalysisOutput:
        if len(sources) <= _ANALYSIS_BATCH_SIZE:
            valid_keys = {s.source_key for s in sources}
            return await agenerate_validated_json(
                self.llm,
                self._build_prompt(research_topic, sources),
                self.system_prompt,
                AnalysisOutput,
                post_validator=self._make_validator(valid_keys),
            )

        merged_items = []
        for idx in range(0, len(sources), _ANALYSIS_BATCH_SIZE):
            if idx > 0:
                await asyncio.sleep(1.0)
            batch = sources[idx : idx + _ANALYSIS_BATCH_SIZE]
            valid_keys = {s.source_key for s in batch}
            batch_out = await agenerate_validated_json(
                self.llm,
                self._build_prompt(research_topic, batch),
                self.system_prompt,
                AnalysisOutput,
                post_validator=self._make_validator(valid_keys),
            )
            merged_items.extend(batch_out.items)
        return AnalysisOutput(items=merged_items)
