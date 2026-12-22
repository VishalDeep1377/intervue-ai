# Intervue AI — Real-Time AI Interview Copilot

A Next.js 15 App Router + Python FastAPI interview preparation and real-time AI copilot platform.

## Architecture

- **Frontend & Auth (`Next.js 15`, `React 19`, `TypeScript`, `Tailwind CSS`):** Marketing pages, Supabase Auth (`/login`, `/signup`), candidate workspace (`/dashboard`, `/onboarding`, `/questions`, `/practice/star`, `/mock-interview`, `/progress`, `/billing`), and the real-time `/copilot` companion UI.
- **Real-Time Backend (`backend/`, `Python FastAPI`):** Authenticated WebSocket audio pipeline (`WS /ws/copilot/{session_id}`), `AudioService` (16 kHz mono `linear16` PCM validation), `DeepgramSTTProvider` (Nova-3 streaming), `QuestionClassifier` (12 categories + follow-up + prompt-injection sanitization), `ContextManager` (session-isolated sliding window), and `AnswerGenerationService` (`OpenAILLMProvider` `gpt-4.1-mini` primary + `GeminiLLMProvider` `gemini-2.5-flash` fallback).

## Requirements

- Node.js 20.9+ (Node 22 recommended) & npm
- Python 3.11+ (tested on Python 3.13)
- Supabase project (optional in `NEXT_PUBLIC_DEMO_MODE=true`)

## 1. Run Next.js Frontend

```bash
cp .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000` (and `http://localhost:3000/copilot` for the Live Copilot).

## 2. Run FastAPI Real-Time Backend

```bash
python -m venv backend/.venv
# Windows PowerShell:
backend\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
```

Health check: `GET http://localhost:8000/health` (returns active provider configuration without exposing secrets).

## 3. Environment Variables & Provider Configuration

Copy `.env.example` to `.env.local` (and `backend/.env` if running FastAPI separately):

- **Supabase Auth & DB:**
  - `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`
  - `SUPABASE_JWT_SECRET` (required on FastAPI when `NEXT_PUBLIC_DEMO_MODE=false` to verify WebSocket & REST JWTs)
- **Deepgram STT (Recommended):**
  - `STT_PROVIDER=deepgram`
  - `DEEPGRAM_API_KEY=<your-deepgram-key>`
  - `DEEPGRAM_MODEL=nova-3`
- **OpenAI Primary LLM:**
  - `LLM_PROVIDER=openai`
  - `AI_API_KEY=<your-openai-key>`
  - `AI_BASE_URL=https://api.openai.com/v1`
  - `AI_MODEL=gpt-4.1-mini`
- **Gemini Fallback LLM:**
  - `LLM_FALLBACK_PROVIDER=gemini`
  - `GEMINI_API_KEY=<your-gemini-key>`
  - `GEMINI_MODEL=gemini-2.5-flash`
- **Frontend -> FastAPI URLs:**
  - `NEXT_PUBLIC_FASTAPI_BACKEND_URL=http://localhost:8000`
  - `NEXT_PUBLIC_WS_BACKEND_URL=ws://localhost:8000`
  - `CORS_ORIGINS=http://localhost:3000`

## 4. Testing

### Automated Backend Tests (Mocked STT & LLM)
```bash
backend\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

### TypeScript & Production Build
```bash
npm run typecheck
npm run build
```

### Browser-Level E2E Tests (Chrome & Edge, Mocked Providers)
```bash
backend\.venv\Scripts\python.exe backend\tests\e2e_browser.py
```

### Live API Verification Procedure
1. Set `NEXT_PUBLIC_DEMO_MODE=false` (or `true` for local testing without Supabase), plus real `DEEPGRAM_API_KEY` and `AI_API_KEY` (and optionally `GEMINI_API_KEY`).
2. Start FastAPI (`uvicorn app.main:app --app-dir backend --port 8000`) and Next.js (`npm run dev`).
3. Open `http://localhost:3000/copilot` in Chrome or Edge, check consent, select Microphone or Tab Audio, click **Start permitted audio session**, and speak a question.
4. Verify live interim/final transcript, category badge, streaming answer, Copy/Expand/Cancel, and Stop/Clear session.

## 5. Docker & Production Deployment

Build and run the FastAPI backend container:

```bash
docker build -t intervue-copilot-api:latest ./backend
docker run --rm -p 8000:8000 --env-file backend/.env intervue-copilot-api:latest
```

See [docs/07-Production-Deployment-and-Staging-Checklist.md](docs/07-Production-Deployment-and-Staging-Checklist.md) for the full production architecture (Next.js + FastAPI + Redis + Supabase + Deepgram + OpenAI/Gemini), HTTPS/WSS requirements, and staging verification checklist.

## 6. Browser Audio Limitations & Known Issues

- **Google Chrome / Microsoft Edge:** Support both Microphone (`getUserMedia`) and Browser Tab Audio (`getDisplayMedia` with *"Share tab audio"*).
- **Firefox / Safari:** Support Microphone mode only; Tab Audio is disabled in the UI when `getDisplayMedia` audio is unsupported.
- **No Stealth / Proctoring Evasion:** INTERVUE AI requires explicit user permission and displays a persistent capture indicator.
- **Known Issues:** Session context and active session state are stored in-memory on FastAPI for single-worker deployments; Redis-backed `ContextStore` is needed for multi-worker horizontal scaling.
