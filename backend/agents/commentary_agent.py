"""
Pavilion — Commentary Agent
Sub-agent responsible for rephrasing raw Cricbuzz commentary using Gemini 1.5 Pro.

Routed to by the MasterOrchestratorAgent on every ball event.
Supports 4 expertise levels × 4 voice personas = 16 distinct commentary styles.
"""

import logging
from services.gemini_service import GeminiService

logger = logging.getLogger("pavilion.commentary_agent")

# ── Prompt template (from product spec) ───────────────────────────────────────
COMMENTARY_PROMPT = """You are a cricket commentary assistant. Rewrite the following commentary line for a {expertise_level} fan in the style of {voice_persona}. Keep it to one or two sentences maximum. Do not add information that was not in the original commentary.

Original commentary: {commentary_line}

Expertise level definitions:
- Casual: simple language, focus on excitement and basic action, avoid jargon.
- Intermediate: some cricket terminology is fine, explain context briefly.
- Stat-head: use statistics, patterns, and analytical language freely.
- Coaching view: focus on technique, field placement, and tactical decision making.

Voice persona definitions:
- The Analyst: calm, precise, data-driven, like a professional analyst.
- The Hype Man: loud, excited, uses exclamations, makes every moment feel big.
- The Old School Purist: nostalgic, references legends, slightly formal, loves good technique.
- The Friend: conversational, warm, explains things naturally like talking to a mate.

Respond with only the rephrased commentary line. No preamble, no quotation marks."""

# ── Human-readable label maps ──────────────────────────────────────────────────
EXPERTISE_LABELS = {
    "casual": "Casual",
    "intermediate": "Intermediate",
    "stat-head": "Stat-head",
    "coaching": "Coaching view",
}

PERSONA_LABELS = {
    "analyst": "The Analyst",
    "hype-man": "The Hype Man",
    "purist": "The Old School Purist",
    "friend": "The Friend",
}

# ── Fallback responses per persona (used when Gemini is unavailable) ──────────
FALLBACK_RESPONSES = {
    "analyst": "Delivery analysed — standard line and length, batsman defends solidly.",
    "hype-man": "OH WOW! What a delivery! The crowd is on their feet!!",
    "purist": "A fine piece of bowling, reminiscent of the great craftsmen of the game.",
    "friend": "Nice ball! Batsman played it pretty well though, no drama there.",
}


class CommentaryAgent:
    """
    Sub-agent that rephrases Cricbuzz commentary using Gemini 1.5 Pro.

    Called by the MasterOrchestratorAgent for every ball event.
    Can also be called directly from the FastAPI /api/commentary endpoint
    for synchronous request-response use cases.
    """

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.gemini = GeminiService(project_id=project_id)
        logger.info("✅ CommentaryAgent initialised")

    async def process(
        self,
        commentary_line: str,
        expertise_level: str,
        voice_persona: str,
    ) -> dict:
        """
        Rephrases a single commentary line using Gemini 1.5 Pro.

        Args:
            commentary_line: Raw text from Cricbuzz API
            expertise_level: casual | intermediate | stat-head | coaching
            voice_persona:   analyst | hype-man | purist | friend

        Returns:
            {"rephrased": str, "expertise_level": str, "voice_persona": str}
        """
        if not commentary_line or not commentary_line.strip():
            return self._fallback(voice_persona)

        # Normalise keys to lowercase
        expertise_key = expertise_level.lower().replace(" ", "-")
        persona_key = voice_persona.lower().replace(" ", "-").replace("the-", "")

        expertise_label = EXPERTISE_LABELS.get(expertise_key, "Casual")
        persona_label = PERSONA_LABELS.get(persona_key, "The Friend")

        prompt = COMMENTARY_PROMPT.format(
            expertise_level=expertise_label,
            voice_persona=persona_label,
            commentary_line=commentary_line.strip(),
        )

        try:
            rephrased = await self.gemini.generate(prompt=prompt, max_tokens=120)
            rephrased = rephrased.strip().strip('"').strip("'")

            logger.info(
                f"💬 Commentary rephrased "
                f"[expertise={expertise_label}, persona={persona_label}]"
            )
            return {
                "rephrased": rephrased,
                "raw": commentary_line,
                "expertise_level": expertise_label,
                "voice_persona": persona_label,
            }

        except Exception as e:
            logger.error(f"CommentaryAgent Gemini error: {e}")
            return self._fallback(persona_key, commentary_line)

    def _fallback(self, persona_key: str, raw: str = "") -> dict:
        """Returns a hardcoded fallback when Gemini is unavailable."""
        persona_key = persona_key.replace("the-", "").strip()
        return {
            "rephrased": FALLBACK_RESPONSES.get(persona_key, raw or "Ball played."),
            "raw": raw,
            "expertise_level": "casual",
            "voice_persona": persona_key,
            "fallback": True,
        }