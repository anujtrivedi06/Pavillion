"""
Pavilion Backend — FastAPI Application Entry Point
Deployed on Google Cloud Run

All API keys are loaded from environment variables (backed by GCP Secret Manager).
CORS is configured to allow the Firebase Hosting demo page to call this backend.
"""

import os
import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from agents.orchestrator import MasterOrchestratorAgent
from services.cricbuzz_service import CricbuzzService
from pubsub.publisher import BallEventPublisher

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("pavilion")

# ── Environment ───────────────────────────────────────────────────────────────
GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID", "pavilion-app")
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"
CORS_ORIGINS = os.getenv(
    "CORS_ORIGINS",
    "https://pavilion-app.web.app,http://localhost:3000,http://localhost:19006"
).split(",")

# ── Shared state ──────────────────────────────────────────────────────────────
cricbuzz_service: Optional[CricbuzzService] = None
orchestrator: Optional[MasterOrchestratorAgent] = None
publisher: Optional[BallEventPublisher] = None
polling_task: Optional[asyncio.Task] = None


# ── Lifespan (startup / shutdown) ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise all GCP clients on startup; clean up on shutdown."""
    global cricbuzz_service, orchestrator, publisher, polling_task

    logger.info("🏏 Pavilion backend starting up...")
    logger.info(f"   Project: {GCP_PROJECT_ID}")
    logger.info(f"   Demo mode: {DEMO_MODE}")

    cricbuzz_service = CricbuzzService()

    try:
        publisher = BallEventPublisher(project_id=GCP_PROJECT_ID)
        logger.info("✅ Pub/Sub publisher initialised")
    except Exception as e:
        logger.warning(f"⚠️ Pub/Sub unavailable, continuing without it: {e}")
        publisher = None

    try:
        orchestrator = MasterOrchestratorAgent(project_id=GCP_PROJECT_ID)
        logger.info("✅ Orchestrator initialised")
    except Exception as e:
        logger.warning(f"⚠️ Orchestrator unavailable, continuing in demo mode: {e}")
        orchestrator = None

    # Start the background Cricbuzz polling loop
    if publisher is not None:
        polling_task = asyncio.create_task(polling_loop())
        logger.info("✅ Background polling loop started")
    else:
        logger.info("⚠️ Skipping polling loop — running in demo mode")
    logger.info("✅ Background polling loop started")

    yield  # App is running

    # Shutdown
    if polling_task:
        polling_task.cancel()
        try:
            await polling_task
        except asyncio.CancelledError:
            pass
    logger.info("👋 Pavilion backend shut down cleanly")


# ── FastAPI app ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="Pavilion API",
    description="AI-powered cricket companion backend — Google Cloud Hackathon",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request / Response models ─────────────────────────────────────────────────
class CommentaryRequest(BaseModel):
    commentary_line: str
    expertise_level: str  # casual | intermediate | stat-head | coaching
    voice_persona: str    # analyst | hype-man | purist | friend
    match_id: Optional[str] = "demo"


class PressureRequest(BaseModel):
    runs: int
    wickets: int
    overs: float
    crr: float
    rrr: float
    overs_remaining: float
    target: int
    match_id: Optional[str] = "demo"


class TTSRequest(BaseModel):
    text: str
    voice_persona: str


# ── Background polling loop ───────────────────────────────────────────────────
async def polling_loop():
    """
    Polls Cricbuzz every 30 seconds for new ball-by-ball commentary.
    Publishes each new commentary line to Cloud Pub/Sub as a ball event.
    Falls back to simulated match data if the API is unavailable.
    """
    last_seen_commentary: dict[str, str] = {}

    while True:
        try:
            logger.info("🔄 Polling Cricbuzz for live commentary...")
            match_data = await cricbuzz_service.get_live_match_data()

            if match_data and match_data.get("commentary"):
                match_id = match_data.get("match_id", "live")
                latest_line = match_data["commentary"][0] if match_data["commentary"] else None

                if latest_line and latest_line != last_seen_commentary.get(match_id):
                    last_seen_commentary[match_id] = latest_line

                    # Publish new ball event to Cloud Pub/Sub
                    event = {
                        "event_type": "ball_commentary",
                        "match_id": match_id,
                        "commentary": latest_line,
                        "match_stats": match_data.get("stats", {}),
                        "over_complete": match_data.get("over_complete", False),
                    }
                    await publisher.publish_ball_event(event)
                    logger.info(f"📡 Published ball event for match {match_id}")
            else:
                logger.info("⚠️  No live match data — demo mode active")

        except Exception as e:
            logger.error(f"❌ Polling error: {e} — continuing with demo data")

        await asyncio.sleep(30)


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "pavilion-backend",
        "demo_mode": DEMO_MODE,
        "project": GCP_PROJECT_ID,
    }


# ── Commentary endpoint ───────────────────────────────────────────────────────
@app.post("/api/commentary")
async def get_commentary(req: CommentaryRequest, background_tasks: BackgroundTasks):
    """
    Takes a raw Cricbuzz commentary line, rephrases it via Gemini 1.5 Pro
    based on expertise level and voice persona, then queues TTS audio generation.

    This endpoint is called directly by the frontend for immediate rephrasing
    (the Pub/Sub pipeline handles the push-based streaming path).
    """
    try:
        result = await orchestrator.process_commentary_request(
            commentary_line=req.commentary_line,
            expertise_level=req.expertise_level,
            voice_persona=req.voice_persona,
            match_id=req.match_id,
        )
        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Commentary endpoint error: {e}")
        # Return a graceful fallback so the frontend never breaks
        return JSONResponse(content={
            "rephrased": req.commentary_line,
            "audio_url": None,
            "error": "AI service temporarily unavailable — showing original commentary",
        })


# ── Latest commentary (polling endpoint for demo page) ────────────────────────
@app.get("/api/commentary/latest")
async def get_latest_commentary(
    expertise_level: str = "casual",
    voice_persona: str = "friend",
    match_id: str = "demo",
):
    """
    Returns the latest rephrased commentary line for the given preferences.
    Used by the Firebase demo page which polls this every 30 seconds.
    """
    try:
        raw_line = await cricbuzz_service.get_latest_commentary_line(match_id)
        result = await orchestrator.process_commentary_request(
            commentary_line=raw_line,
            expertise_level=expertise_level,
            voice_persona=voice_persona,
            match_id=match_id,
        )
        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Latest commentary error: {e}")
        from services.cricbuzz_service import DEMO_COMMENTARY
        import random
        return JSONResponse(content={
            "rephrased": random.choice(DEMO_COMMENTARY),
            "audio_url": None,
            "raw": "Demo mode",
        })


# ── Pressure index endpoint ───────────────────────────────────────────────────
@app.post("/api/pressure")
async def get_pressure(req: PressureRequest):
    """
    Calculates the pressure index (0–100) for the batting side using Gemini.
    Returns the score, color band, and a one-sentence Gemini explanation.
    """
    try:
        result = await orchestrator.process_pressure_request(
            runs=req.runs,
            wickets=req.wickets,
            overs=req.overs,
            crr=req.crr,
            rrr=req.rrr,
            overs_remaining=req.overs_remaining,
            target=req.target,
            match_id=req.match_id,
        )
        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Pressure endpoint error: {e}")
        return JSONResponse(content={
            "score": 45,
            "explanation": "Match is evenly poised — pressure building as required rate climbs.",
            "color": "amber",
            "error": "Using estimated pressure score",
        })


# ── Live pressure (polling endpoint for demo page) ────────────────────────────
@app.get("/api/pressure/live")
async def get_live_pressure(match_id: str = "demo"):
    """
    Returns the current pressure index for the live or demo match.
    Used by the Firebase demo page.
    """
    try:
        stats = await cricbuzz_service.get_match_stats(match_id)
        result = await orchestrator.process_pressure_request(
            **stats,
            match_id=match_id,
        )
        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Live pressure error: {e}")
        # Simulated fallback — demo always works
        import random
        score = random.randint(30, 75)
        color = "green" if score <= 30 else "amber" if score <= 60 else "red"
        return JSONResponse(content={
            "score": score,
            "explanation": "Batting side needs to accelerate as the required rate creeps past the current run rate.",
            "color": color,
        })


# ── TTS endpoint ──────────────────────────────────────────────────────────────
@app.post("/api/tts")
async def synthesise_speech(req: TTSRequest):
    """
    Converts text to speech using Google Cloud TTS Chirp voices.
    Returns a signed GCS URL for the generated audio file (served via Cloud CDN).
    """
    try:
        from services.tts_service import TTSService
        tts = TTSService(project_id=GCP_PROJECT_ID)
        audio_url = await tts.synthesise(
            text=req.text,
            voice_persona=req.voice_persona,
        )
        return JSONResponse(content={"audio_url": audio_url})

    except Exception as e:
        logger.error(f"TTS endpoint error: {e}")
        return JSONResponse(content={"audio_url": None, "error": str(e)})


# ── Live match info (for demo page header) ────────────────────────────────────
@app.get("/api/match/live")
async def get_live_match():
    """
    Returns current live match info for the demo page header.
    Falls back to simulated match data if no live match is available.
    """
    try:
        data = await cricbuzz_service.get_live_match_data()
        if data:
            return JSONResponse(content=data)
        raise ValueError("No live match")
    except Exception:
        # Always return something so the demo page looks live
        return JSONResponse(content={
            "match_id": "demo",
            "teams": ["India", "Australia"],
            "score": "IND 187/3 (32.4 ov)",
            "status": "India need 63 runs from 104 balls",
            "batters": [
                {"name": "Virat Kohli", "runs": 78, "balls": 82},
                {"name": "KL Rahul", "runs": 34, "balls": 41},
            ],
            "bowler": {"name": "Mitchell Starc", "overs": "6.4", "wickets": 2, "runs": 41},
            "is_demo": True,
        })


# ── User preferences (Firestore) ──────────────────────────────────────────────
@app.get("/api/preferences/{user_id}")
async def get_preferences(user_id: str):
    """Fetch user preferences from Firestore."""
    try:
        from google.cloud import firestore
        db = firestore.AsyncClient(project=GCP_PROJECT_ID)
        doc = await db.collection("user_preferences").document(user_id).get()
        if doc.exists:
            return JSONResponse(content=doc.to_dict())
        return JSONResponse(content={"expertise_level": "casual", "voice_persona": "friend"})
    except Exception as e:
        logger.error(f"Firestore read error: {e}")
        return JSONResponse(content={"expertise_level": "casual", "voice_persona": "friend"})


@app.post("/api/preferences/{user_id}")
async def save_preferences(user_id: str, prefs: dict):
    """Save user preferences to Firestore."""
    try:
        from google.cloud import firestore
        db = firestore.AsyncClient(project=GCP_PROJECT_ID)
        await db.collection("user_preferences").document(user_id).set(prefs, merge=True)
        return JSONResponse(content={"status": "saved"})
    except Exception as e:
        logger.error(f"Firestore write error: {e}")
        return JSONResponse(content={"status": "error", "detail": str(e)})


# ── Entry point (local dev) ───────────────────────────────────────────────────
if __name__ == "__main__":
    import os
    import uvicorn
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)