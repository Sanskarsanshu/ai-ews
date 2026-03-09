"""
Stream Processor — Python Flink Equivalent

Implements the 3 core Flink streaming jobs as Python functions:
  Job 1: Normalisation & Schema Validation (Section 4.2)
  Job 2: Event Enrichment (Section 4.2)
  Job 3: Session Aggregation (Section 4.2)

Production equivalent: Apache Flink with RocksDB state backend
"""

import json
import hashlib
import math
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set
from collections import defaultdict
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from models.events import (
    UniversalEvent, EventContext, EntityDetails, EnrichedFields,
    SourceSystem, EventType, UserProfile, SessionAggregates
)


class StreamProcessor:
    """
    Processes events through the 3-job pipeline:
    raw → normalised → enriched → session-aggregated
    """

    def __init__(self):
        # Session state store (equivalent to RocksDB in Flink)
        self._sessions: Dict[str, dict] = {}  # user_id → session state
        self._dedup_window: Dict[str, float] = {}  # event_hash → timestamp
        self._user_profiles: Dict[str, UserProfile] = {}
        self._dlq: List[dict] = []  # Dead Letter Queue

        # Session config
        self.SESSION_GAP_MINUTES = 30  # Gap > 30 min = new session
        self.DEDUP_WINDOW_SECONDS = 30  # 30-second idempotency window

        # Stats
        self.stats = {
            "normalised": 0,
            "enriched": 0,
            "aggregated": 0,
            "rejected": 0,
            "deduplicated": 0,
        }

    def load_user_profiles(self, profiles: List[UserProfile]):
        """Load user profiles for enrichment (refreshed every 15 min in prod)."""
        for p in profiles:
            self._user_profiles[p.user_id] = p

    # ─── Job 1: Normalisation & Schema Validation ────────────────────

    def normalise(self, raw_event: dict) -> Optional[dict]:
        """
        Flink Job 1: Normalisation & Schema Validation

        - Validates event schema
        - Rejects malformed events to DLQ
        - Deduplicates using 30-second idempotency window
        - Normalises to Universal Event Schema
        """
        try:
            # Schema validation — must have required fields
            required = ["user_id", "source_system", "event_type", "timestamp_utc"]
            for field in required:
                if field not in raw_event or raw_event[field] is None:
                    self._dlq.append({
                        "reason": f"Missing required field: {field}",
                        "event": raw_event
                    })
                    self.stats["rejected"] += 1
                    return None

            # Deduplication — 30-second window
            event_hash = hashlib.md5(
                json.dumps({
                    "user_id": raw_event["user_id"],
                    "event_type": raw_event["event_type"],
                    "timestamp_utc": raw_event["timestamp_utc"],
                }, default=str).encode()
            ).hexdigest()

            now = datetime.utcnow().timestamp()
            if event_hash in self._dedup_window:
                last_seen = self._dedup_window[event_hash]
                if now - last_seen < self.DEDUP_WINDOW_SECONDS:
                    self.stats["deduplicated"] += 1
                    return None

            self._dedup_window[event_hash] = now

            # Clean up old dedup entries
            cutoff = now - self.DEDUP_WINDOW_SECONDS * 2
            self._dedup_window = {
                k: v for k, v in self._dedup_window.items() if v > cutoff
            }

            self.stats["normalised"] += 1
            return raw_event

        except Exception as e:
            self._dlq.append({"reason": str(e), "event": raw_event})
            self.stats["rejected"] += 1
            return None

    # ─── Job 2: Event Enrichment ─────────────────────────────────────

    def enrich(self, event: dict) -> dict:
        """
        Flink Job 2: Event Enrichment

        Adds contextual information:
        - User profile data (role, department, manager, tenure)
        - Peer group identifier
        - Time-of-day and day-of-week normalisation flags
        - Session context (events in session, time since last event)
        """
        user_id = event.get("user_id", "")
        profile = self._user_profiles.get(user_id)

        # Parse timestamp
        ts_str = event.get("timestamp_utc", "")
        if isinstance(ts_str, str):
            try:
                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                ts = datetime.utcnow()
        else:
            ts = ts_str if isinstance(ts_str, datetime) else datetime.utcnow()

        enriched = event.get("enriched", {})

        if profile:
            enriched["user_role"] = profile.role
            enriched["user_department"] = profile.department
            enriched["manager_id"] = profile.manager_id
            enriched["user_tenure_days"] = profile.tenure_days
            enriched["peer_group_id"] = profile.peer_group_id

            # Off-hours detection
            hour = ts.hour
            enriched["hour_of_day"] = hour
            enriched["day_of_week"] = ts.weekday()
            enriched["is_off_hours"] = (
                hour < profile.normal_work_hours[0]
                or hour > profile.normal_work_hours[1]
            )

            # Check if accessing a new system
            source = event.get("source_system", "")
            if source and source not in profile.typical_systems:
                if "risk_flags" not in enriched:
                    enriched["risk_flags"] = []
                enriched["risk_flags"].append("new_system_access")

        event["enriched"] = enriched
        self.stats["enriched"] += 1
        return event

    # ─── Job 3: Session Aggregation ──────────────────────────────────

    def aggregate_session(self, event: dict) -> dict:
        """
        Flink Job 3: Session Aggregation

        Maintains per-user session state and computes rolling aggregates:
        - Events per minute
        - Unique entities accessed
        - Data volume transferred
        - Systems visited
        - Session duration

        A session ends after 30 minutes of inactivity.
        """
        user_id = event.get("user_id", "")
        ts_str = event.get("timestamp_utc", "")

        if isinstance(ts_str, str):
            try:
                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                ts = datetime.utcnow()
        else:
            ts = ts_str if isinstance(ts_str, datetime) else datetime.utcnow()

        # Get or create session state
        session = self._sessions.get(user_id, None)

        if session is None or (ts - session["last_event_time"]).total_seconds() > self.SESSION_GAP_MINUTES * 60:
            # New session
            import uuid
            session = {
                "session_id": str(uuid.uuid4()),
                "start_time": ts,
                "last_event_time": ts,
                "event_count": 0,
                "entities": set(),
                "systems": set(),
                "data_volume_bytes": 0,
            }

        # Update session
        session["event_count"] += 1
        session["last_event_time"] = ts

        entity = event.get("entity", {})
        if entity.get("affected_entity_id"):
            session["entities"].add(entity["affected_entity_id"])
        session["systems"].add(event.get("source_system", ""))
        session["data_volume_bytes"] += entity.get("data_volume_bytes", 0)

        # Compute aggregates
        duration_minutes = max(
            0.1,
            (ts - session["start_time"]).total_seconds() / 60
        )
        events_per_minute = session["event_count"] / duration_minutes

        # Build session aggregate
        session_agg = {
            "session_id": session["session_id"],
            "events_in_session": session["event_count"],
            "events_per_minute": round(events_per_minute, 2),
            "unique_entities_accessed": len(session["entities"]),
            "unique_systems_accessed": len(session["systems"]),
            "data_volume_session_mb": round(session["data_volume_bytes"] / (1024 * 1024), 4),
            "session_duration_minutes": round(duration_minutes, 2),
            "session_start": session["start_time"].isoformat() if isinstance(session["start_time"], datetime) else session["start_time"],
        }

        event["session"] = session_agg
        event["session_id"] = session["session_id"]

        # Save session state
        self._sessions[user_id] = session
        self.stats["aggregated"] += 1
        return event

    # ─── Full Pipeline ───────────────────────────────────────────────

    def process_event(self, raw_event: dict) -> Optional[dict]:
        """
        Process a single event through the full pipeline:
        raw → normalised → enriched → session-aggregated
        """
        # Job 1: Normalise
        normalised = self.normalise(raw_event)
        if normalised is None:
            return None

        # Job 2: Enrich
        enriched = self.enrich(normalised)

        # Job 3: Session Aggregate
        aggregated = self.aggregate_session(enriched)

        return aggregated

    def process_batch(self, events: List[dict]) -> List[dict]:
        """Process a batch of events through the pipeline."""
        results = []
        for event in events:
            result = self.process_event(event)
            if result is not None:
                results.append(result)
        return results

    def get_stats(self) -> dict:
        """Get processing statistics."""
        return {
            **self.stats,
            "active_sessions": len(self._sessions),
            "dlq_size": len(self._dlq),
            "user_profiles_loaded": len(self._user_profiles),
        }
