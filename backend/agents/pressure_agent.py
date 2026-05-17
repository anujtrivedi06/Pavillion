"""
Pavilion — Pressure Agent
Sub-agent responsible for calculating the match pressure index using Gemini 1.5 Pro.

Routed to by the MasterOrchestratorAgent at the end of every over.
Returns a 0–100 score, a color band, and a one-sentence Gemini explanation.
"""

import json
import logging
from services.gemini_service import GeminiService

logger = logging.getLogger("pavilion.pressure_agent")

# ── Prompt template (from product spec) ───────────────────────────────────────
PRESSURE_PROMPT = """You are a cricket analytics engine. Given the following match situation, generate a pressure index score between 0 and 100 for the batting side and a single sentence explanation of what is driving that pressure.

Return your response as JSON with exactly two fields: "score" (integer 0-100) and "explanation" (one sentence string). Return only valid JSON, no other text.

Match situation:
- Runs scored: {runs}
- Wickets fallen: {wickets}
- Overs completed: {overs}
- Current run rate: {crr}
- Required run rate: {rrr}
- Overs remaining: {overs_remaining}
- Target: {target}

Scoring guide:
- 0-30 (Low): batting side is comfortably on track, wickets in hand, run rate manageable
- 31-60 (Medium): match is competitive, some pressure building
- 61-100 (High): batting side under severe pressure — steep required rate, wickets falling, or both"""

# ── Simulated fallback data for demo mode ─────────────────────────────────────
DEMO_PRESSURE_SCENARIOS = [
    {"score": 28, "explanation": "India are cruising — plenty of wickets in hand and the required rate remains below the current run rate.", "color": "green"},
    {"score": 52, "explanation": "The match is evenly poised as the required rate has crept above 8 with five overs remaining.", "color": "amber"},
    {"score": 71, "explanation": "Australia need 67 from the last 5 overs with only 3 wickets remaining — the required rate is climbing fast.", "color": "red"},
    {"score": 44, "explanation": "Middle-order pressure building after two quick wickets, but the required rate is still achievable.", "color": "amber"},
    {"score": 85, "explanation": "Batting side in deep trouble — required rate over 14 with only tail-enders left at the crease.", "color": "red"},
]

_demo_index = 0


class PressureAgent:
    """
    Sub-agent that calculates match pressure using Gemini 1.5 Pro.

    Called by the MasterOrchestratorAgent at the end of every over.
    Uses live match stats from the Cricbuzz service layer.
    Falls back to simulated scenarios if Gemini or match data is unavailable.
    """

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.gemini = GeminiService(project_id=project_id)
        logger.info("✅ PressureAgent initialised")

    async def process(
        self,
        runs: int,
        wickets: int,
        overs: float,
        crr: float,
        rrr: float,
        overs_remaining: float,
        target: int,
    ) -> dict:
        """
        Calculates the pressure index for the batting side.

        Args:
            runs:             Total runs scored so far
            wickets:          Wickets fallen
            overs:            Overs completed (e.g. 32.4)
            crr:              Current run rate
            rrr:              Required run rate
            overs_remaining:  Overs left in the innings
            target:           Target score (0 for first innings)

        Returns:
            {
                "score": int (0-100),
                "explanation": str,
                "color": "green" | "amber" | "red",
                "runs": int, "wickets": int, ...
            }
        """
        # First innings — pressure index not applicable
        if target == 0:
            score = self._first_innings_score(runs, wickets, overs, overs_remaining)
            return {
                "score": score,
                "explanation": self._first_innings_explanation(score, wickets, overs_remaining),
                "color": self._color_band(score),
                "runs": runs,
                "wickets": wickets,
                "overs": overs,
                "crr": crr,
                "rrr": rrr,
                "overs_remaining": overs_remaining,
                "target": target,
            }

        prompt = PRESSURE_PROMPT.format(
            runs=runs,
            wickets=wickets,
            overs=overs,
            crr=round(crr, 2),
            rrr=round(rrr, 2),
            overs_remaining=overs_remaining,
            target=target,
        )

        try:
            raw_response = await self.gemini.generate(
                prompt=prompt,
                max_tokens=150,
                response_format="json",
            )

            # Parse Gemini JSON response
            parsed = self._parse_gemini_response(raw_response)
            score = max(0, min(100, int(parsed.get("score", 50))))
            explanation = parsed.get(
                "explanation",
                "Pressure building as the match reaches a critical phase.",
            )

            logger.info(f"📊 Pressure index calculated: {score}/100")

            return {
                "score": score,
                "explanation": explanation,
                "color": self._color_band(score),
                "runs": runs,
                "wickets": wickets,
                "overs": overs,
                "crr": crr,
                "rrr": rrr,
                "overs_remaining": overs_remaining,
                "target": target,
            }

        except Exception as e:
            logger.error(f"PressureAgent Gemini error: {e}")
            return self._fallback_scenario(runs, wickets, overs, crr, rrr, overs_remaining, target)

    # ── First innings pressure (no target yet) ────────────────────────────────
    def _first_innings_score(
        self, runs: int, wickets: int, overs: float, overs_remaining: float
    ) -> int:
        """
        Heuristic pressure score for the first innings batting side.
        Pressure comes from wickets falling and slow scoring rate.
        """
        wicket_pressure = wickets * 10          # 0-100 from wickets alone
        pace_factor = max(0, (6.0 - (runs / max(overs, 1))) * 5)
        total = int(wicket_pressure + pace_factor)
        return max(0, min(100, total))

    def _first_innings_explanation(
        self, score: int, wickets: int, overs_remaining: float
    ) -> str:
        if score <= 30:
            return f"First innings going well — {wickets} wickets down with {overs_remaining:.1f} overs remaining."
        elif score <= 60:
            return f"Some pressure in the first innings with {wickets} wickets fallen."
        else:
            return f"First innings in trouble — {wickets} wickets down and scoring rate needs to improve."

    # ── Color band ─────────────────────────────────────────────────────────────
    def _color_band(self, score: int) -> str:
        """Returns the display color for the pressure gauge."""
        if score <= 30:
            return "green"
        elif score <= 60:
            return "amber"
        else:
            return "red"

    # ── JSON response parser ───────────────────────────────────────────────────
    def _parse_gemini_response(self, raw: str) -> dict:
        """
        Safely parses Gemini's JSON response.
        Strips markdown code fences if present.
        """
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            cleaned = "\n".join(lines[1:-1])
        return json.loads(cleaned)

    # ── Demo fallback ──────────────────────────────────────────────────────────
    def _fallback_scenario(
        self, runs, wickets, overs, crr, rrr, overs_remaining, target
    ) -> dict:
        """
        Returns a realistic simulated pressure scenario.
        Rotates through DEMO_PRESSURE_SCENARIOS so each over feels different.
        Also applies a quick heuristic for plausibility.
        """
        global _demo_index
        scenario = DEMO_PRESSURE_SCENARIOS[_demo_index % len(DEMO_PRESSURE_SCENARIOS)]
        _demo_index += 1

        # Override with heuristic if we have real stats
        if target > 0 and rrr > 0:
            heuristic_score = min(100, int(
                (rrr / max(crr, 0.1)) * 30 + wickets * 8
            ))
            scenario = {
                "score": heuristic_score,
                "explanation": (
                    f"Required rate of {rrr:.1f} against current {crr:.1f} "
                    f"with {wickets} wickets down is {'manageable' if heuristic_score < 50 else 'challenging'}."
                ),
                "color": self._color_band(heuristic_score),
            }

        return {
            **scenario,
            "runs": runs,
            "wickets": wickets,
            "overs": overs,
            "crr": crr,
            "rrr": rrr,
            "overs_remaining": overs_remaining,
            "target": target,
            "fallback": True,
        }