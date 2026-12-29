import asyncio
from agents.core.memory import AgentMemory


class ResearchOrchestrator:
    def __init__(self):
        print("--- Initializing ResearchOrchestrator ---")
        self.memory = AgentMemory()

        from agents.logic.planner_agent import PlannerAgent
        from agents.logic.search_agent import SearchAgent
        from agents.logic.analysis_agent import AnalysisAgent
        from agents.logic.hypothesis_agent import HypothesisAgent
        from agents.logic.synthesis_agent import SynthesisAgent

        self.planner = PlannerAgent()
        self.searcher = SearchAgent()
        self.analyzer = AnalysisAgent()
        self.hypothesizer = HypothesisAgent()
        self.synthesizer = SynthesisAgent()

    async def run_mission(self, topic: str):
        try:
            yield {"agent": "Planner", "status": "active", "msg": "Planning research sub-queries..."}
            plan = await self.planner.agenerate_plan(topic)

            async def _investigate(query: str):
                raw_data = await self.searcher.aexecute_search(query)
                self.memory.add_fact(raw_data)
                analysis = await self.analyzer.aanalyze_results(query, raw_data)
                return analysis

            yield {"agent": "Search", "status": "active", "msg": f"Searching {len(plan)} sub-queries in parallel..."}
            yield {"agent": "Analysis", "status": "active", "msg": "Analyzing retrieved sources..."}
            results = await asyncio.gather(*(_investigate(q) for q in plan))

            yield {"agent": "Hypothesis", "status": "active", "msg": "Generating testable hypotheses..."}
            context = "\n".join(self.memory.retrieve_relevant(topic, k=3))
            hypotheses = await self.hypothesizer.agenerate_hypotheses(topic, context)

            yield {"agent": "Synthesis", "status": "active", "msg": "Synthesizing final research brief..."}
            final_report = await self.synthesizer.asynthesize(topic, list(results) + [hypotheses])

            yield {"type": "complete", "content": final_report}
        except Exception as e:
            yield {"type": "error", "msg": str(e)}
