"""
Feature Engineering Pipeline — Section 6 of AI-EWS Guide

Transforms raw event data into numerical inputs for AI models.
Four feature categories:
  6.1 Temporal Features (hour_sin/cos, is_off_hours, etc.)
  6.2 Volume & Velocity Features (accounts_accessed, data_volume, etc.)
  6.3 Access Pattern Features (new_system, cross_dept, etc.)
  6.4 Privilege & Permission Features
"""

import math
import numpy as np
from typing import Dict, List, Optional
from collections import defaultdict


class FeatureEngine:
    """Computes all features from Section 6 of the guide."""

    def __init__(self):
        # Historical baselines per user (updated during training)
        self._user_baselines: Dict[str, dict] = {}
        # Peer group baselines
        self._peer_baselines: Dict[str, dict] = {}

    def set_user_baseline(self, user_id: str, baseline: dict):
        """Set historical baseline for a user (from 90-day training window)."""
        self._user_baselines[user_id] = baseline

    def set_peer_baseline(self, peer_group_id: str, baseline: dict):
        """Set peer group baseline for peer deviation scoring."""
        self._peer_baselines[peer_group_id] = baseline

    def compute_features(self, event: dict) -> dict:
        """
        Compute the full feature vector for an event.
        Returns a dict of feature_name → value.
        """
        features = {}

        # ─── 6.1 Temporal Features ───────────────────────────────
        enriched = event.get("enriched", {})
        session = event.get("session", {})

        hour = enriched.get("hour_of_day", 12)
        day = enriched.get("day_of_week", 0)

        # Cyclical encoding of hour (Section 6.1)
        features["hour_sin"] = math.sin(2 * math.pi * hour / 24)
        features["hour_cos"] = math.cos(2 * math.pi * hour / 24)

        # Off-hours flag
        features["is_off_hours"] = 1.0 if enriched.get("is_off_hours", False) else 0.0

        # Day of week one-hot (Section 5.1)
        for d in range(7):
            features[f"day_{d}"] = 1.0 if day == d else 0.0

        # Session duration
        features["session_duration_minutes"] = session.get("session_duration_minutes", 0.0)

        # Events per minute z-score
        epm = session.get("events_per_minute", 0.0)
        user_id = event.get("user_id", "")
        baseline = self._user_baselines.get(user_id, {})
        mean_epm = baseline.get("mean_events_per_minute", 2.0)
        std_epm = baseline.get("std_events_per_minute", 1.0)
        if std_epm > 0:
            features["events_per_minute_zscore"] = (epm - mean_epm) / std_epm
        else:
            features["events_per_minute_zscore"] = 0.0

        # ─── 6.2 Volume & Velocity Features ──────────────────────

        features["events_in_session"] = float(session.get("events_in_session", 1))
        features["data_volume_session_mb"] = session.get("data_volume_session_mb", 0.0)
        features["unique_entities_accessed"] = float(session.get("unique_entities_accessed", 0))

        # Bulk export flag
        entity = event.get("entity", {})
        data_vol = entity.get("data_volume_bytes", 0)
        features["bulk_export_flag"] = 1.0 if data_vol > 5_000_000 else 0.0

        # Data volume z-score vs historical
        mean_vol = baseline.get("mean_data_volume_mb", 0.5)
        std_vol = baseline.get("std_data_volume_mb", 0.3)
        current_vol = session.get("data_volume_session_mb", 0.0)
        if std_vol > 0:
            features["data_volume_zscore"] = (current_vol - mean_vol) / std_vol
        else:
            features["data_volume_zscore"] = 0.0

        # ─── 6.3 Access Pattern Features ─────────────────────────

        risk_flags = enriched.get("risk_flags", [])
        features["is_new_system"] = 1.0 if "new_system_access" in risk_flags else 0.0

        # Cross-department entity access
        features["cross_department_access"] = 1.0 if "cross_dept_access" in risk_flags else 0.0

        # High-value account flag
        features["high_value_account"] = 1.0 if "high_value_account" in risk_flags else 0.0

        # Peer group deviation score
        peer_group = enriched.get("peer_group_id", "")
        peer_baseline = self._peer_baselines.get(peer_group, {})
        peer_mean_epm = peer_baseline.get("mean_events_per_minute", 2.0)
        peer_std_epm = peer_baseline.get("std_events_per_minute", 1.0)
        if peer_std_epm > 0:
            features["peer_deviation_score"] = abs(epm - peer_mean_epm) / peer_std_epm
        else:
            features["peer_deviation_score"] = 0.0

        # ─── 6.4 Privilege & Permission Features ─────────────────

        features["privilege_escalation_attempt"] = (
            1.0 if event.get("event_type") == "privilege_escalation" else 0.0
        )
        features["admin_outside_change_window"] = 0.0  # Would need change window config

        # Time since last event (approximation from session data)
        features["time_since_last_event_seconds"] = (
            (session.get("session_duration_minutes", 0) * 60)
            / max(session.get("events_in_session", 1), 1)
        )

        return features

    def get_isolation_forest_vector(self, event: dict) -> list:
        """
        Get the 8-feature vector for the Isolation Forest model (Section 5.1):
        [hour_of_day, day_of_week, events_in_session, data_volume_mb,
         unique_entities, is_new_system, time_since_last_event, peer_deviation]
        """
        features = self.compute_features(event)
        return [
            features["hour_sin"],  # cyclical hour encoding
            features["hour_cos"],
            features["events_in_session"],
            features["data_volume_session_mb"],
            features["unique_entities_accessed"],
            features["is_new_system"],
            features["time_since_last_event_seconds"],
            features["peer_deviation_score"],
        ]

    def get_full_feature_vector(self, event: dict) -> list:
        """Get the complete feature vector for risk scoring."""
        features = self.compute_features(event)
        return [
            features["hour_sin"],
            features["hour_cos"],
            features["is_off_hours"],
            features["session_duration_minutes"],
            features["events_per_minute_zscore"],
            features["events_in_session"],
            features["data_volume_session_mb"],
            features["unique_entities_accessed"],
            features["bulk_export_flag"],
            features["data_volume_zscore"],
            features["is_new_system"],
            features["cross_department_access"],
            features["high_value_account"],
            features["peer_deviation_score"],
            features["privilege_escalation_attempt"],
            features["time_since_last_event_seconds"],
        ]

    def get_feature_names(self) -> List[str]:
        """Get feature names corresponding to the full vector."""
        return [
            "hour_sin", "hour_cos", "is_off_hours",
            "session_duration_minutes", "events_per_minute_zscore",
            "events_in_session", "data_volume_session_mb",
            "unique_entities_accessed", "bulk_export_flag",
            "data_volume_zscore", "is_new_system",
            "cross_department_access", "high_value_account",
            "peer_deviation_score", "privilege_escalation_attempt",
            "time_since_last_event_seconds",
        ]
