"""
Pavilion Master Orchestrator Agent
Routes ball events to the correct sub-agents using Gemini directly.
"""

import logging
from agents.commentary_agent import CommentaryAgent
from agents.pressure_agent import PressureAgent

logger = logging.getLogger("pavilion.orchestrator")

class MasterOrchestratorAgent:
    def __init__(self, project_id: str):
        self.project_id = project_id
        try:
            self.commentary_agent = CommentaryAgent(project_id=project_id)
            self.pressure_agent = PressureAgent(project_id=project_id)
            logger.info("✅ MasterOrchestratorAgent initialised")
        except Exception as e:
            logger.warning(f"⚠️ Agent init error: {e}")

    async def process_commentary_request(
        self,
        commentary_line: str,
        expertise_level: str,
        voice_persona: str,
        match_id: str = "demo",
    ):
        return await self.commentary_agent.process(
            commentary_line=commentary_line,
            expertise_level=expertise_level,
            voice_persona=voice_persona,
        )

    async def process_pressure_request(
        self,
        runs: int,
        wickets: int,
        overs: float,
        crr: float,
        rrr: float,
        overs_remaining: float,
        target: int,
        match_id: str = "demo",
    ):
        return await self.pressure_agent.process(
            runs=runs,
            wickets=wickets,
            overs=overs,
            crr=crr,
            rrr=rrr,
            overs_remaining=overs_remaining,
            target=target,
        )