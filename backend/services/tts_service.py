"""
Pavilion — Text-to-Speech Service
Wraps Google Cloud Text-to-Speech with Chirp voices.

Generated audio files are uploaded to GCS and served via Cloud CDN
for fast global delivery to mobile clients.
"""

import os
import asyncio
import hashlib
import logging
from typing import Optional

from google.cloud import texttospeech
from google.cloud import storage

logger = logging.getLogger("pavilion.tts")

# ── Configuration ──────────────────────────────────────────────────────────────
GCS_BUCKET = os.getenv("TTS_AUDIO_BUCKET", "pavilion-audio")
CDN_BASE_URL = os.getenv("CDN_BASE_URL", f"https://storage.googleapis.com/{GCS_BUCKET}")
AUDIO_FORMAT = texttospeech.AudioEncoding.MP3


class TTSService:
    """
    Google Cloud Text-to-Speech wrapper using Chirp HD voices.

    Audio files are cached in GCS by a hash of (text + voice_name) so
    repeated requests for the same commentary don't re-synthesise.
    Files are served via Cloud CDN for low-latency delivery worldwide.
    """

    def __init__(self, project_id: str):
        self.project_id = project_id
        self._tts_client: Optional[texttospeech.TextToSpeechAsyncClient] = None
        self._gcs_client: Optional[storage.Client] = None

    def _get_tts_client(self) -> texttospeech.TextToSpeechAsyncClient:
        if self._tts_client is None:
            self._tts_client = texttospeech.TextToSpeechAsyncClient()
        return self._tts_client

    def _get_gcs_client(self) -> storage.Client:
        if self._gcs_client is None:
            self._gcs_client = storage.Client(project=self.project_id)
        return self._gcs_client

    async def synthesise(
        self,
        text: str,
        voice_name: str = "en-US-Chirp-HD-O",
        speaking_rate: float = 1.0,
        pitch: float = 0.0,
    ) -> Optional[str]:
        """
        Converts text to MP3 audio using Google Cloud TTS Chirp voices.

        Checks GCS cache first — if the audio was already generated for
        this (text, voice) combination, returns the cached CDN URL.

        Args:
            text:          Text to synthesise (max ~500 chars for commentary)
            voice_name:    Chirp HD voice identifier
            speaking_rate: Speed multiplier (0.5–2.0)
            pitch:         Semitone adjustment (-20.0 to +20.0)

        Returns:
            CDN URL of the generated MP3, or None on failure.
        """
        if not text or not text.strip():
            return None

        # Derive a stable cache key from the content + voice
        cache_key = self._cache_key(text, voice_name, speaking_rate, pitch)
        gcs_path = f"commentary/{cache_key}.mp3"

        # Check GCS cache
        cached_url = await self._check_cache(gcs_path)
        if cached_url:
            logger.info(f"🔊 TTS cache hit: {cache_key[:12]}...")
            return cached_url

        try:
            tts_client = self._get_tts_client()

            # Determine language code from voice name
            lang_code = self._lang_from_voice(voice_name)

            synthesis_input = texttospeech.SynthesisInput(text=text)
            voice_params = texttospeech.VoiceSelectionParams(
                language_code=lang_code,
                name=voice_name,
            )
            audio_config = texttospeech.AudioConfig(
                audio_encoding=AUDIO_FORMAT,
                speaking_rate=speaking_rate,
                pitch=pitch,
                effects_profile_id=["headphone-class-device"],
            )

            response = await tts_client.synthesize_speech(
                input=synthesis_input,
                voice=voice_params,
                audio_config=audio_config,
            )

            # Upload to GCS
            audio_url = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self._upload_to_gcs(response.audio_content, gcs_path),
            )

            logger.info(f"🔊 TTS audio generated and uploaded: {cache_key[:12]}...")
            return audio_url

        except Exception as e:
            logger.error(f"TTS synthesis error: {e}")
            return None

    def _upload_to_gcs(self, audio_bytes: bytes, gcs_path: str) -> str:
        """Uploads audio bytes to GCS and returns the CDN URL."""
        gcs = self._get_gcs_client()
        bucket = gcs.bucket(GCS_BUCKET)
        blob = bucket.blob(gcs_path)
        blob.upload_from_string(audio_bytes, content_type="audio/mpeg")
        blob.cache_control = "public, max-age=86400"  # Cache for 24h via CDN
        blob.patch()
        return f"{CDN_BASE_URL}/{gcs_path}"

    async def _check_cache(self, gcs_path: str) -> Optional[str]:
        """Returns CDN URL if the audio file already exists in GCS."""
        try:
            gcs = self._get_gcs_client()
            bucket = gcs.bucket(GCS_BUCKET)
            blob = bucket.blob(gcs_path)
            exists = await asyncio.get_event_loop().run_in_executor(
                None, blob.exists
            )
            if exists:
                return f"{CDN_BASE_URL}/{gcs_path}"
        except Exception:
            pass
        return None

    def _cache_key(
        self, text: str, voice_name: str, speaking_rate: float, pitch: float
    ) -> str:
        """Deterministic cache key from content + voice parameters."""
        raw = f"{text.strip()}|{voice_name}|{speaking_rate}|{pitch}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    def _lang_from_voice(self, voice_name: str) -> str:
        """Extracts the BCP-47 language code from a Chirp voice name."""
        parts = voice_name.split("-")
        if len(parts) >= 2:
            return f"{parts[0]}-{parts[1]}"
        return "en-US"