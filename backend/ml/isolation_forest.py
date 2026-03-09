"""
Model 1: Dynamic Behavioral Baseline — Isolation Forest (Section 5.1)

Per-user behavioral baseline profiling using Isolation Forest.
- n_estimators=200, contamination=0.05
- 8-feature vector (hour cyclical, events, data volume, entities, etc.)
- Trained on 90-day rolling window per user
- Cold-start handling: peer-group model for users < 14 days

Score output: 0-100 (0=normal, 100=highly anomalous)
"""

import numpy as np
import pickle
import os
from typing import Dict, Optional, List
from sklearn.ensemble import IsolationForest
from collections import defaultdict


class BehavioralBaseline:
    """
    Per-user Isolation Forest model for behavioral anomaly detection.
    One model per user, updated weekly on 90-day rolling window.
    """

    def __init__(self, model_dir: str = "data/models"):
        self.model_dir = model_dir
        os.makedirs(model_dir, exist_ok=True)

        # Per-user models
        self._user_models: Dict[str, IsolationForest] = {}
        # Peer-group models (for cold-start)
        self._peer_models: Dict[str, IsolationForest] = {}
        # User history days
        self._user_days: Dict[str, int] = {}
        # Training data cache
        self._training_data: Dict[str, List[list]] = defaultdict(list)

    def train_user_model(self, user_id: str, feature_vectors: List[list], history_days: int = 90):
        """
        Train an Isolation Forest for a specific user.

        Args:
            user_id: Employee ID
            feature_vectors: List of 8-feature vectors from historical events
            history_days: Number of days of history available
        """
        if len(feature_vectors) < 20:
            # Not enough data — use peer group model
            return

        X = np.array(feature_vectors)

        model = IsolationForest(
            n_estimators=200,       # From Section 5.1
            contamination=0.05,     # 5% expected anomaly rate
            random_state=42,
            n_jobs=-1,
        )
        model.fit(X)

        self._user_models[user_id] = model
        self._user_days[user_id] = history_days

    def train_peer_model(self, peer_group_id: str, feature_vectors: List[list]):
        """
        Train a peer-group model for cold-start handling (Section 5.1).
        Used for users with < 14 days of history.
        """
        if len(feature_vectors) < 50:
            return

        X = np.array(feature_vectors)

        model = IsolationForest(
            n_estimators=200,
            contamination=0.05,
            random_state=42,
            n_jobs=-1,
        )
        model.fit(X)

        self._peer_models[peer_group_id] = model

    def score(self, user_id: str, feature_vector: list, peer_group_id: str = "") -> float:
        """
        Score a single event for anomaly.

        Returns:
            Score between 0 (normal) and 100 (highly anomalous)
        """
        X = np.array([feature_vector])
        history_days = self._user_days.get(user_id, 0)

        if history_days >= 60:
            # Full individual model (Section 5.1: 100% individual at day 60)
            model = self._user_models.get(user_id)
            if model:
                raw_score = model.decision_function(X)[0]
                return self._normalize_score(raw_score)

        elif history_days >= 14:
            # Blended model (Section 5.1: gradual blend from day 14 to day 60)
            individual_weight = (history_days - 14) / (60 - 14)
            peer_weight = 1 - individual_weight

            individual_score = 50.0  # Default if no model
            peer_score = 50.0

            ind_model = self._user_models.get(user_id)
            if ind_model:
                individual_score = self._normalize_score(ind_model.decision_function(X)[0])

            peer_model = self._peer_models.get(peer_group_id)
            if peer_model:
                peer_score = self._normalize_score(peer_model.decision_function(X)[0])

            return individual_score * individual_weight + peer_score * peer_weight

        else:
            # Cold-start: use peer-group model (Section 5.1)
            peer_model = self._peer_models.get(peer_group_id)
            if peer_model:
                raw_score = peer_model.decision_function(X)[0]
                return self._normalize_score(raw_score)

        # Default score when no model is available
        return self._heuristic_score(feature_vector)

    def _normalize_score(self, raw_score: float) -> float:
        """
        Normalize Isolation Forest decision_function output to 0-100.
        decision_function returns ~-1 (anomalous) to ~+1 (normal).
        We invert and scale: -1 → 100, +1 → 0
        """
        normalized = (1 - raw_score) * 50  # Maps [-1,1] to [0,100]
        return max(0.0, min(100.0, normalized))

    def _heuristic_score(self, feature_vector: list) -> float:
        """
        Heuristic scoring when no trained model is available.
        Uses simple thresholds based on the feature vector.
        """
        score = 10.0  # Base score

        # feature_vector: [hour_sin, hour_cos, events, data_vol, entities, new_system, time_since, peer_dev]
        if len(feature_vector) >= 8:
            # Off-hours (high hour_sin values indicate late night)
            if abs(feature_vector[0]) > 0.8:
                score += 20.0

            # High event count
            if feature_vector[2] > 100:
                score += 15.0

            # High data volume
            if feature_vector[3] > 5.0:  # > 5 MB
                score += 15.0

            # New system access
            if feature_vector[5] > 0.5:
                score += 20.0

            # High peer deviation
            if feature_vector[7] > 2.0:
                score += 15.0

        return min(100.0, score)

    def train_all(self, events_by_user: Dict[str, List[list]],
                  user_peer_groups: Dict[str, str],
                  user_history_days: Dict[str, int]):
        """
        Train models for all users and peer groups.

        Args:
            events_by_user: user_id → list of feature vectors
            user_peer_groups: user_id → peer_group_id
            user_history_days: user_id → number of days of history
        """
        # Group events by peer group for peer models
        peer_events: Dict[str, List[list]] = defaultdict(list)

        for user_id, vectors in events_by_user.items():
            days = user_history_days.get(user_id, 90)
            self._user_days[user_id] = days

            # Train individual model
            self.train_user_model(user_id, vectors, days)

            # Accumulate for peer model
            pg = user_peer_groups.get(user_id, "default")
            peer_events[pg].extend(vectors)

        # Train peer group models
        for pg_id, vectors in peer_events.items():
            self.train_peer_model(pg_id, vectors)

    def get_stats(self) -> dict:
        return {
            "individual_models": len(self._user_models),
            "peer_models": len(self._peer_models),
            "users_tracked": len(self._user_days),
        }
