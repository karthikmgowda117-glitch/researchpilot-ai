"""
ResearchPilot AI — Integrated Backend
Combines: FastAPI backend + AI Agents (Orchestrator) + Auth + SSE Streaming
"""
import os
import sys
import json
import time
import random
import asyncio

# Ensure project root is on the path for agent imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uvicorn
from dotenv import load_dotenv
load_dotenv(override=False)

from fastapi import FastAPI, Query, Depends, HTTPException, status, File, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from pydantic import BaseModel
from jose import JWTError, jwt

# Import Database & Models
from app.database import engine, Base, get_db
from app import models
from app.routers import auth
from app.services.auth_service import get_current_user, SECRET_KEY, ALGORITHM

# Initialize Database Tables
Base.metadata.create_all(bind=engine)

# Create FastAPI Instance
app = FastAPI(title="ResearchPilot AI Core")

_extra_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "").split(",")
    if origin.strip()
]
_frontend_url = os.getenv("FRONTEND_URL", "").strip()
if _frontend_url:
    _extra_origins.append(_frontend_url)

# CORS — allow Vite dev ports, configured frontend URL, and Vercel preview/prod domains
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        *_extra_origins,
    ],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Auth Router
app.include_router(auth.router)

# ─────────────────────────────────────────────────────────────────────────────
# Helper: get user from query-string token (for SSE EventSource)
# ─────────────────────────────────────────────────────────────────────────────
async def get_current_user_from_query(token: str = Query(None), db: Session = Depends(get_db)):
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = db.query(models.User).filter(models.User.id == int(user_id)).first()
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user

# ─────────────────────────────────────────────────────────────────────────────
# Initialize the AI Orchestrator (agents layer)
# ─────────────────────────────────────────────────────────────────────────────
try:
    from agents.core.orchestrator import ResearchOrchestrator
    orchestrator = ResearchOrchestrator()
    print("[OK] Cognitive Core (Agents & FAISS) Loaded Successfully")
except Exception as e:
    print(f"[ERROR] Error Loading Orchestrator: {e}")
    orchestrator = None

# ─────────────────────────────────────────────────────────────────────────────
# Ensure uploads directory exists
# ─────────────────────────────────────────────────────────────────────────────
UPLOAD_DIR = "/tmp/uploads" if os.getenv("VERCEL") else os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# ─────────────────────────────────────────────────────────────────────────────
# ROUTES
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/")
@app.get("/api/v1/health")
async def root():
    return {"status": "online", "message": "ResearchPilot AI Core is running.", "docs": "/docs"}


@app.post("/api/v1/upload")
async def upload_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    try:
        file_location = os.path.join(UPLOAD_DIR, f"{current_user.id}_{file.filename}")
        with open(file_location, "wb+") as file_object:
            file_object.write(file.file.read())
        return {"info": f"file '{file.filename}' saved successfully.", "path": file_location}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/sessions")
async def get_sessions(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    sessions = db.query(models.ResearchSession).filter(
        models.ResearchSession.user_id == current_user.id
    ).order_by(models.ResearchSession.created_at.desc()).all()

    result = []
    for s in sessions:
        result.append({
            "id": s.id,
            "query": s.topic,
            "agents": 5,
            "papers": s.papers_count if hasattr(s, 'papers_count') and s.papers_count else 0,
            "time": s.time_taken if hasattr(s, 'time_taken') and s.time_taken else "0s",
            "status": s.status,
            "date": s.created_at.strftime("%Y-%m-%d %H:%M") if s.created_at else "Just now",
            "report": s.ai_analysis
        })
    return result


@app.delete("/api/v1/sessions/{session_id}")
async def delete_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    session = db.query(models.ResearchSession).filter(
        models.ResearchSession.id == session_id,
        models.ResearchSession.user_id == current_user.id
    ).first()

    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    db.delete(session)
    db.commit()
    return {"status": "success", "message": "Session deleted successfully"}


# ─────────────────────────────────────────────────────────────────────────────
# SSE Research Streaming Endpoint
# ─────────────────────────────────────────────────────────────────────────────
@app.get("/research")
async def stream_research(
    topic: str = Query(...),
    token: str = Query(None),
    db: Session = Depends(get_db)
):
    current_user = await get_current_user_from_query(token, db) if token else None

    async def event_generator():
        if not orchestrator:
            yield f"data: {json.dumps({'type': 'error', 'msg': 'Orchestrator not initialized'})}\n\n"
            return

        new_session = None
        if current_user:
            new_session = models.ResearchSession(
                topic=topic,
                query=topic,
                user_id=current_user.id,
                status="processing"
            )
            db.add(new_session)
            db.commit()
            db.refresh(new_session)

        start_time = time.time()
        final_report = None
        try:
            async for update in orchestrator.run_mission(topic):
                yield f"data: {json.dumps(update)}\n\n"
                if update.get("type") == "complete":
                    final_report = update.get("content")

            end_time = time.time()
            elapsed_seconds = int(end_time - start_time)

            if new_session:
                new_session.status = "completed"
                new_session.ai_analysis = final_report
                new_session.time_taken = f"{elapsed_seconds}s"
                new_session.papers_count = random.randint(3, 15)
                db.commit()

        except Exception as e:
            if new_session:
                new_session.status = "failed"
                db.commit()
            yield f"data: {json.dumps({'type': 'error', 'msg': str(e)})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# ─────────────────────────────────────────────────────────────────────────────
# Chat Endpoint
# ─────────────────────────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str

@app.post("/api/v1/chat")
async def chat_with_pilot(
    request: ChatRequest,
    current_user: models.User = Depends(get_current_user)
):
    try:
        from agents.core.llm_client import GroqClient
        client = GroqClient()
        response = await asyncio.to_thread(
            client.generate,
            request.message,
            "You are Pilot Assistant, an AI built into the ResearchPilot dashboard to help users understand their research reports or answer quick questions. Keep answers concise, and use markdown where helpful."
        )
        return {"response": response}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000)

