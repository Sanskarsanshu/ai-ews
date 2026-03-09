"""
Model 2: Temporal Sequence Anomaly — LSTM Autoencoder (Section 5.2)

Learns typical action sequences per user, flags sessions with unusual
ordering of actions (e.g., create → approve → disburse in 10 minutes).

Architecture: Encoder LSTM (64 units) → Latent (16 dims) → Decoder LSTM (64 units)
Input: Last 20 events as 32-dimensional embeddings
Anomaly: Reconstruction error > 2 std dev from training mean

Note: Uses numpy-based simulation for low-config systems.
PyTorch version available when GPU/higher resources are present.
"""

import numpy as np
from typing import Dict, List, Optional
from collections import defaultdict


# Event type embedding (32 dimensions, simplified)
EVENT_EMBEDDINGS = {
    "account_access": 0, "account_modification": 1, "fund_transfer": 2,
    "balance_query": 3, "login_success": 4, "login_failure": 5,
    "logout": 6, "role_change": 7, "password_reset": 8,
    "privilege_escalation": 9, "loan_application_access": 10,
    "loan_approval": 11, "collateral_change": 12, "loan_disbursement": 13,
    "swift_message": 14, "transaction_initiation": 15,
    "customer_data_access": 16, "bulk_query": 17,
    "profile_modification": 18, "file_access": 19,
    "bulk_download": 20, "usb_activity": 21,
    "email_sent": 22, "attachment_sent": 23,
}

SEQUENCE_LENGTH = 20  # Last 20 events
EMBEDDING_DIM = 32    # 32-dimensional embedding per event


class LSTMSequenceDetector:
    """
    LSTM Autoencoder for temporal sequence anomaly detection.

    For the hackathon, we use a simplified numpy-based approach that
    captures the same detection logic as the full PyTorch LSTM.
    The scoring uses reconstruction error against learned patterns.
    """

    def __init__(self):
        # Per-role-group learned normal sequence patterns
        self._normal_patterns: Dict[str, List[np.ndarray]] = defaultdict(list)
        # Training statistics for anomaly threshold
        self._threshold_stats: Dict[str, dict] = {}
        # Event sequence buffers per user
        self._user_sequences: Dict[str, List[str]] = defaultdict(list)

    def _event_to_embedding(self, event_type: str) -> np.ndarray:
        """Convert event type to 32-dim embedding vector."""
        embedding = np.zeros(EMBEDDING_DIM)
        idx = EVENT_EMBEDDINGS.get(event_type, 0)
        # One-hot base + positional encoding
        embedding[idx % EMBEDDING_DIM] = 1.0
        # Add temporal encoding
        embedding[24 + (idx % 8)] = 0.5
        return embedding

    def _sequence_to_matrix(self, event_types: List[str]) -> np.ndarray:
        """Convert a sequence of event types to a matrix (20 × 32)."""
        matrix = np.zeros((SEQUENCE_LENGTH, EMBEDDING_DIM))
        for i, evt in enumerate(event_types[-SEQUENCE_LENGTH:]):
            matrix[i] = self._event_to_embedding(evt)
        return matrix

    def add_event(self, user_id: str, event_type: str):
        """Add an event to a user's sequence buffer."""
        self._user_sequences[user_id].append(event_type)
        # Keep only last 100 events per user
        if len(self._user_sequences[user_id]) > 100:
            self._user_sequences[user_id] = self._user_sequences[user_id][-100:]

    def train(self, role_group: str, sequences: List[List[str]]):
        """
        Train the model on normal sequences for a role group.

        Args:
            role_group: e.g., "Loan Officer" 
            sequences: List of event-type sequences (each is a list of strings)
        """
        patterns = []
        for seq in sequences:
            if len(seq) >= SEQUENCE_LENGTH:
                matrix = self._sequence_to_matrix(seq)
                patterns.append(matrix)

        if len(patterns) < 5:
            return

        self._normal_patterns[role_group] = patterns

        # Compute reconstruction error statistics
        errors = []
        for p in patterns:
            # Compute pattern similarity to average (simulated reconstruction)
            avg_pattern = np.mean(patterns, axis=0)
            error = np.mean((p - avg_pattern) ** 2)
            errors.append(error)

        self._threshold_stats[role_group] = {
            "mean_error": float(np.mean(errors)),
            "std_error": float(np.std(errors)),
            "threshold": float(np.mean(errors) + 2 * np.std(errors)),  # 2σ threshold
        }

    def score(self, user_id: str, role_group: str) -> float:
        """
        Score the current user's event sequence for anomaly.

        Returns: 0-100 score (0=normal, 100=highly anomalous)
        """
        user_seq = self._user_sequences.get(user_id, [])
        if len(user_seq) < SEQUENCE_LENGTH:
            return 10.0  # Not enough data, return low score

        # Get current sequence matrix
        current = self._sequence_to_matrix(user_seq)

        # Compare to learned normal patterns
        patterns = self._normal_patterns.get(role_group, [])
        stats = self._threshold_stats.get(role_group)

        if not patterns or not stats:
            return self._heuristic_sequence_score(user_seq)

        # Compute reconstruction error
        avg_pattern = np.mean(patterns, axis=0)
        recon_error = float(np.mean((current - avg_pattern) ** 2))

        # Check against 2σ threshold (Section 5.2)
        mean_err = stats["mean_error"]
        std_err = stats["std_error"]

        if std_err > 0:
            z_score = (recon_error - mean_err) / std_err
        else:
            z_score = 0

        # Normalize to 0-100
        score = min(100.0, max(0.0, z_score * 25 + 25))
        return score

    def _heuristic_sequence_score(self, sequence: List[str]) -> float:
        """
        Heuristic scoring based on known suspicious patterns.
        """
        score = 10.0
        recent = sequence[-SEQUENCE_LENGTH:]

        # Detect rapid create → approve → disburse (multi-step loan fraud)
        fraud_sequences = [
            ["loan_application_access", "loan_approval", "loan_disbursement"],
            ["collateral_change", "loan_approval", "loan_disbursement"],
            ["privilege_escalation", "account_modification", "fund_transfer"],
        ]

        for fraud_seq in fraud_sequences:
            if self._is_subsequence(fraud_seq, recent):
                score += 30.0

        # Multiple login failures followed by success
        failure_count = sum(1 for e in recent if e == "login_failure")
        if failure_count >= 3 and "login_success" in recent:
            score += 20.0

        # Bulk operations
        bulk_count = sum(1 for e in recent if "bulk" in e)
        if bulk_count >= 2:
            score += 15.0

        return min(100.0, score)

    @staticmethod
    def _is_subsequence(sub: List[str], seq: List[str]) -> bool:
        """Check if sub is a subsequence of seq."""
        it = iter(seq)
        return all(c in it for c in sub)

    def get_stats(self) -> dict:
        return {
            "users_tracked": len(self._user_sequences),
            "role_groups_trained": len(self._normal_patterns),
            "threshold_stats": self._threshold_stats,
        }
