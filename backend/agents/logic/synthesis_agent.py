"""SynthesisAgent: compiles findings and hypotheses into a grounded Markdown report."""
import re
from typing import Any

from agents.core.llm_client import get_shared_client
from agents.logic import agenerate_validated_json, generate_validated_json
from schemas.agent_outputs import SynthesisOutput

_CITATION_RE = re.compile(r"\[S(\d+)\]")
_REFERENCES_HEADING_RE = re.compile(r"\n{1,3}#{1,3}\s+References\b[\s\S]*$", re.IGNORECASE)


def find_unknown_citations(markdown: str, valid_source_keys: set[str]) -> list[str]:
    unknown: list[str] = []
    seen: set[str] = set()
    for match in _CITATION_RE.finditer(markdown):
        key = f"S{match.group(1)}"
        if key not in valid_source_keys and key not in seen:
            seen.add(key)
            unknown.append(key)
    return unknown


def strip_unknown_citations(markdown: str, valid_source_keys: set[str]) -> str:
    def _replace(match: re.Match) -> str:
        key = f"S{match.group(1)}"
        return match.group(0) if key in valid_source_keys else ""

    cleaned = _CITATION_RE.sub(_replace, markdown)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" ([.,;:])", r"\1", cleaned)
    return cleaned.strip()


def build_deterministic_references(sources: list[Any]) -> str:
    """Build the ## References Markdown section deterministically from DB source records."""
    if not sources:
        return "## References\n\n_No sources recorded._"

    lines = ["## References", ""]
    for src in sources:
        key = getattr(src, "source_key", None) or src["source_key"]
        src_type = getattr(src, "type", None) or src["type"]
        title = getattr(src, "title", None) if hasattr(src, "title") else src.get("title")
        url = getattr(src, "url", None) if hasattr(src, "url") else src.get("url")
        authors = getattr(src, "authors", None) if hasattr(src, "authors") else src.get("authors")
        published = (
            getattr(src, "published_date", None)
            if hasattr(src, "published_date")
            else src.get("published_date")
        )

        title_text = title or (url if url else "Untitled Source")
        meta_parts: list[str] = [str(src_type)]
        if authors:
            meta_parts.append(", ".join(authors))
        if published:
            meta_parts.append(str(published))
        meta = "; ".join(meta_parts)

        if url:
            lines.append(f"- **[{key}]** [{title_text}]({url}) ({meta})")
        else:
            lines.append(f"- **[{key}]** {title_text} ({meta})")

    return "\n".join(lines)


class SynthesisAgent:
    """Compiles grounded findings and hypotheses into a structured Markdown report."""

    def __init__(self, llm=None):
        self._llm = llm
        self.system_prompt = (
            "You are the Lead Research Synthesizer for ResearchPilot AI. "
            "Write a cohesive, publication-grade research report in Markdown centered on the user's main research objective, "
            "grounded strictly in the provided findings, hypotheses, recent past-2-year papers, and any user-uploaded files/PDFs/images.\n\n"
            "STRICT RULES:\n"
            "1. Cite sources ONLY using bracketed keys like [S1], [S2] that appear in Valid Source Keys, covering the examined papers and uploads.\n"
            "2. NEVER invent new [S#] numbers, URLs, authors, or publication dates.\n"
            "3. Do NOT include a '## References' section; the server appends the complete References list of all examined papers/uploads deterministically.\n"
            "4. Include an Executive Summary (stating the main objective), Key Findings & Contradictions, Research Gaps, and Proposed Hypotheses.\n"
            '5. Respond ONLY with valid JSON matching: {"report_markdown": "..."}'
        )

    @property
    def llm(self):
        return self._llm or get_shared_client()

    @llm.setter
    def llm(self, value):
        self._llm = value

    def _build_prompt(
        self,
        topic: str,
        sources: list[Any],
        findings: list[Any],
        hypotheses: list[Any],
    ) -> str:
        source_lines = []
        for s in sources:
            key = getattr(s, "source_key", None) or s["source_key"]
            title = getattr(s, "title", None) if hasattr(s, "title") else s.get("title")
            src_type = getattr(s, "type", None) or s["type"]
            published = (
                getattr(s, "published_date", None)
                if hasattr(s, "published_date")
                else s.get("published_date")
            )
            source_lines.append(f"[{key}] ({src_type}) {title or 'Untitled'} | {published or 'Unknown date'}")

        finding_lines = []
        for f in findings:
            kind = getattr(f, "kind", None) or f["kind"]
            stmt = getattr(f, "statement", None) or f["statement"]
            keys = getattr(f, "source_keys", None)
            if keys is None and hasattr(f, "source_links"):
                keys = [link.source.source_key for link in f.source_links if link.source]
            elif keys is None and isinstance(f, dict):
                keys = f.get("source_keys", [])
            keys_str = ", ".join(f"[{k}]" for k in (keys or []))
            finding_lines.append(f"- ({kind}) {stmt} {keys_str}".strip())

        hyp_lines = []
        for idx, h in enumerate(hypotheses, start=1):
            stmt = getattr(h, "statement", None) or h["statement"]
            iv = getattr(h, "independent_variable", None) or h.get("independent_variable", "")
            dv = getattr(h, "dependent_variable", None) or h.get("dependent_variable", "")
            vm = getattr(h, "verification_method", None) or h.get("verification_method", "")
            hyp_lines.append(
                f"{idx}. {stmt} (IV: {iv}; DV: {dv}; Verification: {vm})"
            )

        valid_keys_list = [
            getattr(s, "source_key", None) or s["source_key"] for s in sources
        ]
        return (
            f"Topic: {topic}\n"
            f"Valid Source Keys: {valid_keys_list}\n\n"
            f"Sources:\n" + "\n".join(source_lines) + "\n\n"
            f"Structured Findings:\n" + "\n".join(finding_lines) + "\n\n"
            f"Hypotheses:\n" + "\n".join(hyp_lines) + "\n\n"
            'Return ONLY valid JSON: {"report_markdown": "..."}'
        )

    def _make_post_validator(self, sources: list[Any]):
        valid_keys = {
            getattr(s, "source_key", None) or s["source_key"] for s in sources
        }
        refs_section = build_deterministic_references(sources)

        def _validate(parsed: SynthesisOutput, is_retry: bool) -> SynthesisOutput:
            body = _REFERENCES_HEADING_RE.sub("", parsed.report_markdown).strip()
            unknown = find_unknown_citations(body, valid_keys)
            if unknown:
                if not is_retry:
                    raise ValueError(
                        f"Unknown source citations found in report_markdown: {unknown}. "
                        f"Only use {sorted(valid_keys)}."
                    )
                body = strip_unknown_citations(body, valid_keys)

            if not body:
                raise ValueError("Synthesized report body is empty after sanitization.")

            final_md = f"{body}\n\n{refs_section}"
            return SynthesisOutput(report_markdown=final_md)

        return _validate

    def synthesize_structured(
        self,
        topic: str,
        sources: list[Any],
        findings: list[Any],
        hypotheses: list[Any],
    ) -> SynthesisOutput:
        return generate_validated_json(
            self.llm,
            self._build_prompt(topic, sources, findings, hypotheses),
            self.system_prompt,
            SynthesisOutput,
            post_validator=self._make_post_validator(sources),
        )

    async def asynthesize_structured(
        self,
        topic: str,
        sources: list[Any],
        findings: list[Any],
        hypotheses: list[Any],
    ) -> SynthesisOutput:
        return await agenerate_validated_json(
            self.llm,
            self._build_prompt(topic, sources, findings, hypotheses),
            self.system_prompt,
            SynthesisOutput,
            post_validator=self._make_post_validator(sources),
        )
