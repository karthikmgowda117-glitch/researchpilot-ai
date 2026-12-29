"""PlannerAgent: decomposes a research topic into 1-5 unique search queries."""
from agents.core.llm_client import get_shared_client
from agents.logic import agenerate_validated_json, generate_validated_json
from schemas.agent_outputs import PlannerOutput


class PlannerAgent:
    def __init__(self, llm=None):
        self._llm = llm
        self.system_prompt = (
            "You are the Strategic Planner for ResearchPilot AI. "
            "Identify the user's core research objective and decompose it into 3 distinct, searchable sub-queries "
            "focused on recent advances and unsolved problems from the past 2 years. "
            "Respond ONLY with valid JSON matching: {\"queries\": [\"query 1\", \"query 2\", \"query 3\"]}. "
            "Requirements: 1 to 5 non-empty, unique query strings."
        )

    @property
    def llm(self):
        return self._llm or get_shared_client()

    @llm.setter
    def llm(self, value):
        self._llm = value

    def _build_prompt(self, topic: str) -> str:
        return (
            f"Topic: {topic}\n\n"
            "Create 3 distinct search queries covering different angles of this topic, "
            "including recent peer-reviewed research papers.\n"
            'Return strictly JSON: {"queries": ["...", "...", "..."]}'
        )

    def generate_plan_output(self, topic: str) -> PlannerOutput:
        return generate_validated_json(
            self.llm,
            self._build_prompt(topic),
            self.system_prompt,
            PlannerOutput,
            model=self.llm.fast_model,
            max_tokens=300,
        )

    async def agenerate_plan_output(self, topic: str) -> PlannerOutput:
        return await agenerate_validated_json(
            self.llm,
            self._build_prompt(topic),
            self.system_prompt,
            PlannerOutput,
            model=self.llm.fast_model,
            max_tokens=300,
        )

    def generate_plan(self, topic: str) -> list[str]:
        return self.generate_plan_output(topic).queries

    async def agenerate_plan(self, topic: str) -> list[str]:
        output = await self.agenerate_plan_output(topic)
        return output.queries
