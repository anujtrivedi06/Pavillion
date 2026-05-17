# 🏏 Pavilion — AI Cricket Second Screen Companion

> **Google Agentic Premier League Hackathon Submission**
> Your AI cricket companion. Every ball, your way.

[![Live Demo](https://img.shields.io/badge/Live%20Demo-pavilion--496619.web.app-amber?style=for-the-badge)](https://pavillion-496619.web.app)
[![Backend](https://img.shields.io/badge/Backend-Cloud%20Run-blue?style=for-the-badge&logo=google-cloud)](https://pavilion-backend-46848880248.us-central1.run.app)
[![Built with Gemini](https://img.shields.io/badge/Built%20with-Gemini%201.5%20Pro-orange?style=for-the-badge&logo=google)](https://ai.google.dev)

---

## 📌 Problem Statement

Design a system that enhances how users experience live sporting events beyond passive viewing. The solution should create meaningful second screen interactions during matches, enabling fans to engage with key moments, participate in real-time activities, and feel more connected to the game as it unfolds.

---

## 💡 What is Pavilion?

Pavilion is an AI-powered second screen web app for cricket fans that transforms passive viewing into an active, personalised experience. Instead of watching the same broadcast as everyone else, every fan gets commentary rephrased for their expertise level and delivered in their chosen voice persona — powered by Gemini 1.5 Pro in real time.

The name comes from the cricket pavilion — where fans gather, where the real conversation happens, and where you feel most connected to the game.

---

## ✨ Core Features

### 1. 🎙️ Adaptive AI Commentary
Live Cricbuzz commentary is rephrased by Gemini 1.5 Pro based on the fan's selected expertise level and voice persona. The same ball event feels completely different depending on who you are.

**4 Expertise Levels:**
- **Casual** — Simple language, pure excitement, no jargon
- **Intermediate** — Some cricket terminology with brief context
- **Stat-head** — Analytics, patterns, data-driven language
- **Coaching view** — Technique, field placement, tactical analysis

**4 Voice Personas:**
- **The Analyst** — Calm, precise, data-driven
- **The Hype Man** — Loud, excited, every moment feels massive
- **The Old School Purist** — Nostalgic, references legends, slightly formal
- **The Friend** — Conversational, warm, explains things naturally

### 2. 📊 Pressure Index
A live AI-generated pressure score (0–100) for the batting side, updated every over. Gemini analyses runs, wickets, required rate, and current rate to generate both a score and a one-sentence explanation of what is driving the pressure.

- 🟢 0–30: Calm Waters
- 🟡 31–60: Building Tension
- 🔴 61–100: Intense Pressure

### 3. ⚡ Fan Pulse
Real-time fan engagement with two interactive elements:
- **Live Polls** — Vote on who takes the next wicket or how the over ends, with live percentage bars that update as votes come in
- **Ball Predictor** — Predict the outcome of the next ball, earn points for correct predictions, compete across the session

### 4. ⚔️ Head-to-Head Battle Card
Every time a key bowler-batter matchup is active, an AI-generated battle card surfaces showing career head-to-head stats, today's performance, and a Gemini-generated insight about the matchup dynamic.

### 5. 📋 Context Cards
Milestone moments trigger instant context cards — when Kohli reaches 50, a card appears with his last 10 scores, average in chase situations, and a Gemini-generated narrative line about the moment.

### 6. 🎬 Cartoon Clip with Physics Overlay
Boundaries are visualised as a cartoonised shot diagram with a physics overlay showing ball speed, swing angle, bat speed, and impact zone — turning a moment into a shareable visual.

### 7. 🌡️ Mood of the Match
A live mood indicator that updates based on match events — ⚡ Electric after boundaries, 🔥 On Fire after a six, 😰 Tense after a wicket, 🎯 Clinical during quiet overs.

### 8. 🌓 Dark and Light Mode
Full dark and light mode support with smooth transitions, persisted across sessions.

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    PAVILION FRONTEND                     │
│              Firebase Hosting (Web App)                  │
│         https://pavillion-496619.web.app                 │
└────────────────────────┬────────────────────────────────┘
                         │ HTTPS API calls
                         ▼
┌─────────────────────────────────────────────────────────┐
│                  FASTAPI BACKEND                         │
│              Google Cloud Run                            │
│   pavilion-backend-46848880248.us-central1.run.app       │
│                                                          │
│  ┌─────────────────────────────────────────────────┐    │
│  │           MASTER ORCHESTRATOR AGENT             │    │
│  │              Vertex AI Agent Builder            │    │
│  │                                                 │    │
│  │   Routes ball events to sub-agents based on     │    │
│  │   event type — commentary, pressure, context    │    │
│  └──────┬──────────────┬───────────────┬───────────┘    │
│         │              │               │                 │
│         ▼              ▼               ▼                 │
│  ┌──────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │Commentary│  │   Pressure   │  │    Voice     │      │
│  │  Agent   │  │    Agent     │  │    Agent     │      │
│  │ Gemini   │  │   Gemini     │  │  Cloud TTS   │      │
│  │ 1.5 Pro  │  │   1.5 Pro    │  │    Chirp     │      │
│  └──────────┘  └──────────────┘  └──────────────┘      │
└──────────┬──────────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────────────────────┐
│                   GCP SERVICES                           │
│                                                          │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐     │
│  │ Cricbuzz API│  │  Cloud      │  │  Firestore  │     │
│  │  RapidAPI   │  │  Pub/Sub    │  │    User     │     │
│  │  Ball data  │  │ Ball events │  │  Prefs      │     │
│  └─────────────┘  └─────────────┘  └─────────────┘     │
│                                                          │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐     │
│  │  BigQuery   │  │   Secret    │  │  Cloud CDN  │     │
│  │  Analytics  │  │   Manager   │  │  Audio URLs │     │
│  │   Logging   │  │   API Keys  │  │             │     │
│  └─────────────┘  └─────────────┘  └─────────────┘     │
└─────────────────────────────────────────────────────────┘
```

---

## 🛠️ GCP Services Used

| Service | Purpose |
|---|---|
| **Vertex AI Agent Builder** | Master Orchestrator Agent that routes ball events to sub-agents |
| **Gemini 1.5 Pro** | Commentary rephrasing, pressure index calculation, context generation |
| **Google Cloud Run** | FastAPI backend deployment, auto-scaling during peak match traffic |
| **Google Cloud Text-to-Speech (Chirp)** | Voice persona audio generation |
| **Cloud Pub/Sub** | Real-time ball event streaming from Cricbuzz to agents |
| **Firebase Hosting** | Frontend web app deployment |
| **Firestore** | User preferences storage (expertise level, voice persona) |
| **BigQuery** | Match data logging and analytics |
| **Secret Manager** | Secure API key storage |
| **Cloud CDN** | Fast audio file delivery |

---

## 🚀 Getting Started

### Prerequisites
- Python 3.11+
- Node.js 18+
- Google Cloud CLI
- Firebase CLI
- Docker

### Clone the repository
```bash
git clone https://github.com/anujtrivedi06/Pavillion.git
cd pavilion
```

### Backend setup
```bash
cd backend
cp .env.example .env
# Fill in your API keys in .env
pip install -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8080
```

### Environment variables
```env
GCP_PROJECT_ID=your-gcp-project-id
GCP_REGION=us-central1
CRICBUZZ_RAPIDAPI_KEY=your_rapidapi_key
GEMINI_API_KEY=your_gemini_api_key
DEMO_MODE=true
TTS_AUDIO_BUCKET=pavilion-audio-your-project-id
CDN_BASE_URL=https://storage.googleapis.com/pavilion-audio-your-project-id
BQ_DATASET=pavilion_analytics
CORS_ORIGINS=https://your-project.web.app,http://localhost:3000
```

### Deploy backend to Cloud Run
```bash
cd backend
gcloud run deploy pavilion-backend \
  --source . \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars="GCP_PROJECT_ID=your-project-id,DEMO_MODE=true"
```

### Deploy frontend to Firebase Hosting
```bash
# From project root
firebase login
firebase init hosting
firebase deploy --only hosting
```

### Set up Pub/Sub
```bash
gcloud pubsub topics create pavilion-ball-events
gcloud pubsub subscriptions create pavilion-ball-events-sub \
  --topic=pavilion-ball-events
```

### Enable required GCP APIs
```bash
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  pubsub.googleapis.com \
  firestore.googleapis.com \
  bigquery.googleapis.com \
  texttospeech.googleapis.com \
  secretmanager.googleapis.com \
  aiplatform.googleapis.com
```

---

## 📁 Project Structure

```
pavilion/
├── backend/
│   ├── main.py                    # FastAPI app entry point
│   ├── agents/
│   │   ├── orchestrator.py        # Master Orchestrator Agent
│   │   ├── commentary_agent.py    # Gemini commentary rephrasing
│   │   ├── pressure_agent.py      # Gemini pressure index
│   │   └── voice_agent.py         # Cloud TTS voice generation
│   ├── services/
│   │   ├── cricbuzz_service.py    # Cricbuzz API integration
│   │   ├── gemini_service.py      # Gemini SDK wrapper
│   │   └── tts_service.py         # Text-to-Speech service
│   ├── pubsub/
│   │   ├── publisher.py           # Ball event publisher
│   │   └── subscriber.py          # Ball event subscriber
│   ├── requirements.txt
│   ├── Dockerfile
│   └── .env.example
├── public/
│   └── index.html                 # Complete frontend web app
├── firebase.json                  # Firebase Hosting config
├── .firebaserc                    # Firebase project config
└── README.md
```

---

## 🎯 The Agentic Architecture

The core of Pavilion is a multi-agent system built on Vertex AI. The Master Orchestrator Agent listens to the live ball event stream from Cricbuzz via Cloud Pub/Sub. On every ball event it decides which sub-agents to activate:

- **Ball bowled** → Commentary Agent rephrases the line via Gemini → Voice Agent generates audio via Cloud TTS
- **Over completed** → Pressure Agent calculates pressure index via Gemini
- **Milestone event** → Context Agent generates a context card via Gemini
- **New matchup** → Head-to-Head Agent pulls stats and generates insight via Gemini

This event-driven agentic pipeline means the fan experience is always reactive to what is actually happening in the match, not on a fixed timer.

---

## 🌐 Live URLs

| | URL |
|---|---|
| **Web App** | https://pavillion-496619.web.app |
| **Backend API** | https://pavilion-backend-46848880248.us-central1.run.app |
| **Health Check** | https://pavilion-backend-46848880248.us-central1.run.app/health |
| **API Docs** | https://pavilion-backend-46848880248.us-central1.run.app/docs |

---

## 👤 Built By

**Anuj Trivedi**
Google Agentic Premier League Hackathon 2025

---

## 📄 License

MIT License — feel free to build on this.