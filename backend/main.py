"""
AI-EWS FastAPI Backend — Main Application

Wires together all 5 layers:
  Layer 1: Data Ingestion (Event Bus + Synthetic CDC)
  Layer 2: Stream Processing (3 Flink-equivalent jobs)
  Layer 3: AI Engine (Isolation Forest, LSTM, GNN, Psycho-behavioral)
  Layer 4: Risk Scoring + Alert Engine
  Layer 5: Dashboard API (REST + WebSocket)
"""

import asyncio
import json
import os
import sys
from datetime import datetime
from typing import List, Optional
from contextlib import asynccontextmanager
from collections import defaultdict

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Fix imports
sys.path.insert(0, os.path.dirname(__file__))

from models.events import (
    UniversalEvent, UserProfile, RiskBand, AlertStatus
)
from services.event_bus import event_bus
from services.stream_processor import StreamProcessor
from services.risk_scoring import compute_composite_score, get_risk_band_action
from services.alert_engine import AlertEngine
from ml.feature_engine import FeatureEngine
from ml.isolation_forest import BehavioralBaseline
from ml.lstm_autoencoder import LSTMSequenceDetector
from ml.gnn_collusion import CollusionDetector
from ml.psycho_behavioral import PsychoBehavioralFusion
from data.synthetic_gen import generate_user_profiles, generate_event_stream


# ─── Global State ────────────────────────────────────────────────────

stream_processor = StreamProcessor()
feature_engine = FeatureEngine()
isolation_forest = BehavioralBaseline()
lstm_detector = LSTMSequenceDetector()
gnn_detector = CollusionDetector()
psycho_behavioral = PsychoBehavioralFusion()
alert_engine = AlertEngine()

# WebSocket connections for real-time dashboard updates
ws_connections: List[WebSocket] = []

# Generated data
user_profiles: List[UserProfile] = []
all_events: List[dict] = []
scored_events: List[dict] = []


# ─── Startup: Initialize Pipeline ───────────────────────────────────

async def initialize_pipeline():
    """Initialize the full AI-EWS pipeline with synthetic data."""
    global user_profiles, all_events, scored_events

    print("\n" + "="*60)
    print("[*] AI-EWS: Initializing 5-Layer Architecture")
    print("="*60)

    # Layer 1: Data Ingestion
    print("\n[L1] Data Ingestion -- Generating synthetic CDC events...")
    user_profiles = generate_user_profiles(25)
    raw_events = generate_event_stream(
        user_profiles, days=7, events_per_user_per_day=30, fraud_ratio=0.05
    )
    print(f"   [OK] Generated {len(raw_events)} events for {len(user_profiles)} users")

    # Load user profiles into components
    stream_processor.load_user_profiles(user_profiles)
    for profile in user_profiles:
        psycho_behavioral.load_from_user_profile(profile)
        gnn_detector.add_user_node(
            profile.user_id,
            role=profile.role,
            department=profile.department,
            tenure=profile.tenure_days,
        )

    # Layer 2: Stream Processing
    print("\n[L2] Stream Processing -- Running Flink jobs...")
    processed_events = stream_processor.process_batch(raw_events)
    print(f"   [OK] Processed {len(processed_events)} events through 3 Flink jobs")
    print(f"   Stats: {stream_processor.get_stats()}")

    # Layer 3: AI Engine — Train Models
    print("\n[L3] AI Engine -- Training behavioral models...")

    # Prepare per-user feature vectors for Isolation Forest
    events_by_user = defaultdict(list)
    user_peer_groups = {}
    user_history_days = {}

    for event in processed_events:
        uid = event.get("user_id", "")
        fv = feature_engine.get_isolation_forest_vector(event)
        events_by_user[uid].append(fv)

    for profile in user_profiles:
        user_peer_groups[profile.user_id] = profile.peer_group_id
        user_history_days[profile.user_id] = profile.tenure_days

    # Train Isolation Forest (per-user baseline)
    isolation_forest.train_all(events_by_user, user_peer_groups, user_history_days)
    print(f"   [OK] Isolation Forest: {isolation_forest.get_stats()}")

    # Train LSTM Sequence Detector (per-role-group)
    role_sequences = defaultdict(list)
    for event in processed_events:
        role = event.get("enriched", {}).get("user_role", "default")
        role_sequences[role].append(event.get("event_type", "account_access"))
    for role, seq in role_sequences.items():
        # Split into sequences of 20
        subsequences = [seq[i:i+20] for i in range(0, len(seq)-20, 10)]
        lstm_detector.train(role, subsequences)
    print(f"   [OK] LSTM Detector: {lstm_detector.get_stats()}")

    # Build GNN graph from events
    for event in processed_events:
        gnn_detector.process_event(event)
    print(f"   [OK] GNN Graph: {gnn_detector.get_graph_stats()}")

    # Layer 4: Score all events
    print("\n[L4] Risk Scoring -- Computing composite scores...")
    scored_events = []
    alert_count = 0

    for event in processed_events[-500:]:  # Score the most recent 500 events
        uid = event.get("user_id", "")
        enriched = event.get("enriched", {})

        # Get model scores
        fv = feature_engine.get_isolation_forest_vector(event)
        if_score = isolation_forest.score(uid, fv, enriched.get("peer_group_id", ""))

        # LSTM score
        lstm_detector.add_event(uid, event.get("event_type", ""))
        lstm_score = lstm_detector.score(uid, enriched.get("user_role", "default"))

        # GNN score
        gnn_score = gnn_detector.get_user_score(uid)

        # Peer deviation from features
        features = feature_engine.compute_features(event)
        peer_dev = min(100, features.get("peer_deviation_score", 0) * 25)

        # Access pattern score
        access_score = (
            features.get("is_new_system", 0) * 30
            + features.get("is_off_hours", 0) * 30
            + features.get("privilege_escalation_attempt", 0) * 25
            + features.get("bulk_export_flag", 0) * 20
        )
        access_score = min(100, access_score)

        # HR risk weight
        hr_weight = psycho_behavioral.compute_hr_risk_weight(uid)

        # Composite score
        result = compute_composite_score(
            isolation_forest_score=if_score,
            lstm_score=lstm_score,
            gnn_score=gnn_score,
            peer_deviation_score=peer_dev,
            access_pattern_score=access_score,
            hr_risk_weight=hr_weight,
        )

        event["anomaly_score"] = result["composite_score"]
        event["composite_risk_score"] = result["composite_score"]
        event["risk_band"] = result["risk_band"]
        event["shap_values"] = result["shap_values"]
        event["model_scores"] = result["model_scores"]
        scored_events.append(event)

        # Check alert threshold
        if result["composite_score"] >= 31:
            # Find user profile for name
            profile = next((p for p in user_profiles if p.user_id == uid), None)
            name = profile.employee_name if profile else uid

            alert = alert_engine.check_and_generate(
                user_id=uid,
                user_name=name,
                user_role=enriched.get("user_role", ""),
                user_department=enriched.get("user_department", ""),
                composite_score=result["composite_score"],
                risk_band=result["risk_band"],
                shap_values=result["shap_values"],
                trigger_events=[event],
                model_scores=result["model_scores"],
            )
            if alert:
                alert_count += 1

    # Propagate GNN risk scores
    gnn_detector.propagate_risk()

    all_events = scored_events
    print(f"   [OK] Scored {len(scored_events)} events, generated {alert_count} alerts")
    print(f"\n{'='*60}")
    print(f"[OK] AI-EWS READY -- All 5 layers initialized!")
    print(f"   Alerts: {alert_engine.get_stats()}")
    print(f"   Dashboard API: http://localhost:8000/docs")
    print(f"{'='*60}\n")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await initialize_pipeline()
    yield


# ─── FastAPI App ─────────────────────────────────────────────────────

app = FastAPI(
    title="AI-EWS: AI-Driven Early Warning System",
    description="Behavioral intelligence platform for internal & privileged user fraud detection",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── API Endpoints ──────────────────────────────────────────────────

@app.get("/")
async def root():
    return {
        "system": "AI-EWS: AI-Driven Early Warning System",
        "version": "1.0.0",
        "status": "operational",
        "layers": {
            "L1_ingestion": "active",
            "L2_stream_processing": stream_processor.get_stats(),
            "L3_ai_engine": {
                "isolation_forest": isolation_forest.get_stats(),
                "lstm_detector": lstm_detector.get_stats(),
                "gnn_detector": gnn_detector.get_graph_stats(),
            },
            "L4_alert_engine": alert_engine.get_stats(),
            "L5_dashboard": "ready",
        },
    }


# ─── Dashboard API (Layer 5) ────────────────────────────────────────

@app.get("/api/alerts")
async def get_alerts(status: Optional[str] = None, limit: int = 50):
    """Module 1: Alert Triage Queue — Get all alerts sorted by risk score."""
    return alert_engine.get_alerts(status=status, limit=limit)


@app.get("/api/alerts/{alert_id}")
async def get_alert_detail(alert_id: str):
    """Get detailed alert with investigation brief."""
    for alert in alert_engine.alerts:
        if alert.alert_id == alert_id:
            return alert.model_dump(mode="json")
    return JSONResponse(status_code=404, content={"error": "Alert not found"})


@app.put("/api/alerts/{alert_id}/status")
async def update_alert(alert_id: str, status: str, note: str = ""):
    """Module 5: Case Management — Update alert status."""
    success = alert_engine.update_alert_status(alert_id, status, note)
    if success:
        # Notify WebSocket clients
        for ws in ws_connections:
            try:
                await ws.send_json({"type": "alert_updated", "alert_id": alert_id, "status": status})
            except:
                pass
        return {"success": True}
    return JSONResponse(status_code=404, content={"error": "Alert not found"})


@app.get("/api/users")
async def get_users():
    """Get all user profiles."""
    return [p.model_dump(mode="json") for p in user_profiles]


@app.get("/api/users/{user_id}/timeline")
async def get_user_timeline(user_id: str, limit: int = 100):
    """Module 2: Entity Timeline — Get chronological event timeline for a user."""
    user_events = [e for e in all_events if e.get("user_id") == user_id]
    user_events.sort(key=lambda e: e.get("timestamp_utc", ""), reverse=True)
    return user_events[:limit]


@app.get("/api/users/{user_id}/risk")
async def get_user_risk(user_id: str):
    """Module 3: Risk Score Breakdown — Get latest risk analysis for a user."""
    user_events = [e for e in all_events if e.get("user_id") == user_id]
    if not user_events:
        return {"error": "No events found for user"}

    latest = user_events[-1]
    profile = next((p for p in user_profiles if p.user_id == user_id), None)

    return {
        "user_id": user_id,
        "user_name": profile.employee_name if profile else user_id,
        "composite_score": latest.get("composite_risk_score", 0),
        "risk_band": latest.get("risk_band", "low"),
        "model_scores": latest.get("model_scores", {}),
        "shap_values": latest.get("shap_values", {}),
        "hr_signals": psycho_behavioral.get_signal_breakdown(user_id),
        "actions": get_risk_band_action(latest.get("risk_band", "low")),
    }


@app.get("/api/users/{user_id}/peers")
async def get_peer_comparison(user_id: str):
    """Module 4: Peer Group Comparison."""
    profile = next((p for p in user_profiles if p.user_id == user_id), None)
    if not profile:
        return {"error": "User not found"}

    # Get peer group users
    peers = [p for p in user_profiles if p.peer_group_id == profile.peer_group_id and p.user_id != user_id]

    # Compute stats for user vs peers
    user_events = [e for e in all_events if e.get("user_id") == user_id]
    peer_events_counts = {}
    for peer in peers:
        count = sum(1 for e in all_events if e.get("user_id") == peer.user_id)
        peer_events_counts[peer.user_id] = count

    avg_peer_events = sum(peer_events_counts.values()) / max(len(peer_events_counts), 1)

    return {
        "user_id": user_id,
        "peer_group_id": profile.peer_group_id,
        "user_event_count": len(user_events),
        "avg_peer_event_count": round(avg_peer_events, 1),
        "peers": [
            {
                "user_id": p.user_id,
                "name": p.employee_name,
                "role": p.role,
                "event_count": peer_events_counts.get(p.user_id, 0),
            }
            for p in peers
        ],
    }


@app.get("/api/graph/stats")
async def get_graph_stats():
    """GNN graph statistics."""
    return gnn_detector.get_graph_stats()


@app.get("/api/graph/collusion")
async def get_collusion_groups():
    """Detected collusion groups from GNN."""
    groups = gnn_detector.get_collusion_groups(min_shared_entities=2)
    return {
        "groups": groups,
        "total_groups": len(groups),
    }


@app.get("/api/stats")
async def get_system_stats():
    """System-wide statistics."""
    return {
        "event_bus": event_bus.get_stats(),
        "stream_processor": stream_processor.get_stats(),
        "ai_engine": {
            "isolation_forest": isolation_forest.get_stats(),
            "lstm": lstm_detector.get_stats(),
            "gnn": gnn_detector.get_graph_stats(),
        },
        "alerts": alert_engine.get_stats(),
        "total_events": len(all_events),
        "total_users": len(user_profiles),
    }


@app.get("/api/events/recent")
async def get_recent_events(limit: int = 50):
    """Get most recent scored events."""
    return all_events[-limit:]


# ─── WebSocket for Real-Time Updates ─────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """Real-time WebSocket for dashboard updates (Section 9)."""
    await websocket.accept()
    ws_connections.append(websocket)
    try:
        # Send current alerts on connect
        alerts = alert_engine.get_alerts(limit=20)
        await websocket.send_json({
            "type": "initial_alerts",
            "data": alerts,
        })

        # Keep connection alive
        while True:
            data = await websocket.receive_text()
            # Handle incoming commands from dashboard
            msg = json.loads(data)
            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        ws_connections.remove(websocket)
    except Exception:
        if websocket in ws_connections:
            ws_connections.remove(websocket)


# ─── Run ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
