"""
Pavilion — Gemini Service
Wrapper around the Google Generative AI SDK for Gemini 1.5 Pro.

Used by both the CommentaryAgent and PressureAgent.
Handles retries, token limits, and graceful error propagation.
"""

import os
import asyncio
import logging
from typing import Optional

import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold

logger = logging.getLogger("pavilion.gemini")

# ── Configuration ──────────────────────────────────────────────────────────────
GEMINI_MODEL = "gemini-1.5-pro"
DEFAULT_MAX_TOKENS = 256
MAX_RETRIES = 2
RETRY_DELAY = 1.5  # seconds

# Safety settings — relaxed for sports commentary (no harmful content risk)
SAFETY_SETTINGS = {
    HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_ONLY_HIGH,
    HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_ONLY_HIGH,
    HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_ONLY_HIGH,
    HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_ONLY_HIGH,
}


class GeminiService:
    """
    Async wrapper around Gemini 1.5 Pro.

    Initialises the SDK once and reuses the model instance across all calls.
    API key is loaded from the environment (set by GCP Secret Manager at runtime).
    """

    def __init__(self, project_id: str):
        self.project_id = project_id
        self._model: Optional[genai.GenerativeModel] = None
        self._initialised = False

    def _ensure_initialised(self):
        """Lazy initialisation — avoids hitting the API on import."""
        if self._initialised:
            return

        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if api_key:
            genai.configure(api_key=api_key)
        # If no explicit key, the SDK uses Application Default Credentials (ADC)
        # which works automatically on Cloud Run via the service account

        self._model = genai.GenerativeModel(
            model_name=GEMINI_MODEL,
            safety_settings=SAFETY_SETTINGS,
            generation_config=genai.GenerationConfig(
                temperature=0.7,
                top_p=0.9,
                top_k=40,
            ),
        )
        self._initialised = True
        logger.info(f"✅ GeminiService initialised [model={GEMINI_MODEL}]")

    async def generate(
        self,
        prompt: str,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        response_format: Optional[str] = None,
        temperature: Optional[float] = None,
    ) -> str:
        """
        Sends a prompt to Gemini 1.5 Pro and returns the text response.

        Args:
            prompt:          The full prompt string
            max_tokens:      Maximum output tokens
            response_format: Set to "json" to add JSON enforcement to the prompt
            temperature:     Override default temperature (0.7)

        Returns:
            The model's text response as a plain string.

        Raises:
            Exception: If all retries fail (caller handles gracefully)
        """
        self._ensure_initialised()

        # For JSON responses, add an explicit instruction
        if response_format == "json":
            prompt = prompt + "\n\nIMPORTANT: Return only valid JSON. No markdown, no code fences, no extra text."

        generation_config = genai.GenerationConfig(
            max_output_tokens=max_tokens,
            temperature=temperature if temperature is not None else 0.7,
            top_p=0.9,
        )

        for attempt in range(MAX_RETRIES + 1):
            try:
                # Run the synchronous Gemini call in a thread pool
                # to keep the async FastAPI event loop unblocked
                response = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: self._model.generate_content(
                        prompt,
                        generation_config=generation_config,
                    ),
                )

                text = response.text.strip()
                if text:
                    return text

                logger.warning(f"Gemini returned empty response on attempt {attempt + 1}")

            except Exception as e:
                if attempt < MAX_RETRIES:
                    logger.warning(
                        f"Gemini attempt {attempt + 1} failed: {e} — retrying in {RETRY_DELAY}s"
                    )
                    await asyncio.sleep(RETRY_DELAY)
                else:
                    logger.error(f"Gemini all retries exhausted: {e}")
                    raise

        raise ValueError("Gemini returned no content after all retries")

    async def generate_with_system(
        self,
        system_prompt: str,
        user_message: str,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> str:
        """
        Sends a system + user message pair to Gemini.
        Uses multi-turn chat format for better instruction following.
        """
        self._ensure_initialised()

        full_prompt = f"{system_prompt}\n\n---\n\n{user_message}"
        return await self.generate(prompt=full_prompt, max_tokens=max_tokens)