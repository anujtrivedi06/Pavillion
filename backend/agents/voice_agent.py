"""
Pavilion — Voice Agent
Sub-agent responsible for converting rephrased commentary to audio
using Google Cloud Text-to-Speech with Chirp voices.

Routed to by the MasterOrchestratorAgent after the CommentaryAgent
has produced rephrased text. The generated audio is uploaded to GCS
and served via Cloud CDN.
"""

import logging
from services.tts_service import TTSService

logger = logging.getLogger("pavilion.voice_agent")

# ── Voice persona → TTS voice profile mapping ─────────────────────────────────
# Each persona maps to a different Chirp voice to create a distinct audio experience.
# Chirp voices support natural-sounding speech with prosody control.
PERSONA_VOICE_MAP = {
    "analyst": {
        "voice_name": "en-US-Chirp-HD-D",   # Deep, calm, authoritative male
        "speaking_rate": 0.95,
        "pitch": -1.0,
        "description": "Calm and precise — professional analyst tone",
    },
    "hype-man": {
        "voice_name": "en-US-Chirp-HD-F",   # Energetic female voice
        "speaking_rate": 1.15,
        "pitch": 2.0,
        "description": "High energy, fast, excited",
    },
    "purist": {
        "voice_name": "en-GB-Chirp-HD-D",   # British English for old school feel
        "speaking_rate": 0.90,
        "pitch": -2.0,
        "description": "Measured, classic BBC cricket commentary tone",
    },
    "friend": {
        "voice_name": "en-US-Chirp-HD-O",   # Warm, neutral conversational voice
        "speaking_rate": 1.0,
        "pitch": 0.0,
        "description": "Natural, warm, conversational",
    },
}

# Fallback voice if persona key is unrecognised
DEFAULT_VOICE = PERSONA_VOICE_MAP["friend"]


class VoiceAgent:
    """
    Sub-agent that generates TTS audio for commentary text.

    Called last in the Orchestrator pipeline, after commentary text is ready.
    Returns a Cloud CDN URL pointing to the generated .mp3 audio file.
    """

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.tts_service = TTSService(project_id=project_id)
        logger.info("✅ VoiceAgent initialised")

    async def process(self, text: str, voice_persona: str) -> dict:
        """
        Converts text to speech using the voice profile for the given persona.

        Args:
            text:          The rephrased commentary text to synthesise
            voice_persona: analyst | hype-man | purist | friend

        Returns:
            {"audio_url": str | None, "voice_name": str, "persona": str}
        """
        if not text or not text.strip():
            return {"audio_url": None, "voice_name": None, "persona": voice_persona}

        # Normalise persona key
        persona_key = (
            voice_persona.lower()
            .replace("the ", "")
            .replace("the-", "")
            .replace(" ", "-")
        )
        voice_profile = PERSONA_VOICE_MAP.get(persona_key, DEFAULT_VOICE)

        try:
            audio_url = await self.tts_service.synthesise(
                text=text,
                voice_name=voice_profile["voice_name"],
                speaking_rate=voice_profile["speaking_rate"],
                pitch=voice_profile["pitch"],
            )

            logger.info(
                f"🔊 Audio generated "
                f"[persona={persona_key}, voice={voice_profile['voice_name']}]"
            )

            return {
                "audio_url": audio_url,
                "voice_name": voice_profile["voice_name"],
                "persona": persona_key,
                "description": voice_profile["description"],
            }

        except Exception as e:
            logger.error(f"VoiceAgent TTS error: {e}")
            return {
                "audio_url": None,
                "voice_name": voice_profile["voice_name"],
                "persona": persona_key,
                "error": "Audio generation temporarily unavailable",
            }