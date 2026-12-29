"""HypothesisAgent: generates 2-3 falsifiable hypotheses from retrieved FAISS evidence."""
from typing import Any

from agents.core.llm_client import get_shared_client
from agents.logic import agenerate_validated_json, generate_validated_json
from schemas.agent_outputs import HypothesisItem, HypothesisOutput


def format_evidence_for_hypothesis(evidence: list[dict[str, Any]]) -> str:
    if not evidence:
        return "(No prior findings retrieved.)"
    lines: list[str] = []
    for idx, item in enumerate(evidence):
        kind = item.get("kind") or "finding"
        lines.append(f"[{idx}] ({kind}) {item['text']}")
    return "\n".join(lines)


class HypothesisAgent:
    """Proposes 2-3 falsifiable scientific hypotheses grounded in retrieved findings."""

    def __init__(self, llm=None):
        self._llm = llm
        self.system_prompt = (
            "You are the Lead Scientist for ResearchPilot AI. "
            "Directly addressing the user's main research objective, generate 2 to 3 NOVEL, TESTABLE, FALSIFIABLE hypotheses "
            "based strictly on the retrieved evidence (from recent past-2-year papers and any user-uploaded files/PDFs/images).\n\n"
            "STRICT RULES:\n"
            "1. Each hypothesis MUST be falsifiable.\n"
            "2. Specify independent_variable, dependent_variable, and verification_method.\n"
            "3. Set evidence_indices to the 0-based indices of the supporting retrieved evidence items.\n"
            "4. Respond ONLY with valid JSON matching:\n"
            '{"hypotheses": [{"statement": "...", "independent_variable": "...", '
            '"dependent_variable": "...", "verification_method": "...", "evidence_indices": [0]}]}'
        )

    @property
    def llm(self):
        return self._llm or get_shared_client()

    @llm.setter
    def llm(self, value):
        self._llm = value

    def _build_prompt(self, topic: str, evidence: list[dict[str, Any]]) -> str:
        formatted = format_evidence_for_hypothesis(evidence)
        max_idx = max(0, len(evidence) - 1)
        return (
            f"Topic: {topic}\n\n"
            f"Retrieved Evidence (0-based indices 0..{max_idx}):\n{formatted}\n\n"
            "Propose 2 to 3 falsifiable hypotheses as strict JSON."
        )

    def _make_validator(self, evidence_count: int):
        def _validate(parsed: HypothesisOutput, is_retry: bool) -> HypothesisOutput:
            if evidence_count == 0:
                return HypothesisOutput(
                    hypotheses=[
                        HypothesisItem(
                            statement=h.statement,
                            independent_variable=h.independent_variable,
                            dependent_variable=h.dependent_variable,
                            verification_method=h.verification_method,
                            evidence_indices=[],
                        )
                        for h in parsed.hypotheses
                    ]
                )

            cleaned_items: list[HypothesisItem] = []
            for h in parsed.hypotheses:
                bad = [idx for idx in h.evidence_indices if idx < 0 or idx >= evidence_count]
                if bad and not is_retry:
                    raise ValueError(
                        f"evidence_indices {bad} out of range for {evidence_count} evidence items"
                    )
                valid_indices = [idx for idx in h.evidence_indices if 0 <= idx < evidence_count]
                cleaned_items.append(
                    HypothesisItem(
                        statement=h.statement,
                        independent_variable=h.independent_variable,
                        dependent_variable=h.dependent_variable,
                        verification_method=h.verification_method,
                        evidence_indices=valid_indices,
                    )
                )
            return HypothesisOutput(hypotheses=cleaned_items)

        return _validate

    def generate_hypotheses_structured(
        self, topic: str, evidence: list[dict[str, Any]]
    ) -> HypothesisOutput:
        return generate_validated_json(
            self.llm,
            self._build_prompt(topic, evidence),
            self.system_prompt,
            HypothesisOutput,
            post_validator=self._make_validator(len(evidence)),
        )

    async def agenerate_hypotheses_structured(
        self, topic: str, evidence: list[dict[str, Any]]
    ) -> HypothesisOutput:
        return await agenerate_validated_json(
            self.llm,
            self._build_prompt(topic, evidence),
            self.system_prompt,
            HypothesisOutput,
            post_validator=self._make_validator(len(evidence)),
        )
