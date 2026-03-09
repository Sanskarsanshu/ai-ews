"""
Risk Scoring Engine — Section 7 of AI-EWS Guide

Combines individual model outputs into a single composite risk score.

Formula (Section 7.1):
  Composite = (IF_Score × 0.35) + (LSTM_Score × 0.25) + (GNN_Score × 0.20)
              + (Peer_Deviation × 0.10) + (Access_Pattern × 0.10)
  Then: Composite × (1 + HR_Risk_Weight), capped at 100

Risk Bands (Section 7.2):
  0-30:  Low      — Log to audit trail only
  31-60: Medium   — Queue to dashboard, email to manager
  61-80: High     — Alert investigator, increase monitoring
  81-100: Critical — Immediate alert, optional session suspension
"""

from typing import Dict, Optional, List
from models.events import RiskBand


# Model weights from Section 7.1
WEIGHTS = {
    "isolation_forest": 0.35,
    "lstm_sequence": 0.25,
    "gnn_collusion": 0.20,
    "peer_deviation": 0.10,
    "access_pattern": 0.10,
}


def compute_composite_score(
    isolation_forest_score: float = 0.0,
    lstm_score: float = 0.0,
    gnn_score: float = 0.0,
    peer_deviation_score: float = 0.0,
    access_pattern_score: float = 0.0,
    hr_risk_weight: float = 0.0,
) -> dict:
    """
    Compute the composite risk score (Section 7.1).

    All input scores should be on 0-100 scale.
    Returns dict with composite score, risk band, and SHAP-like breakdown.
    """
    # Weighted sum
    raw = (
        isolation_forest_score * WEIGHTS["isolation_forest"]
        + lstm_score * WEIGHTS["lstm_sequence"]
        + gnn_score * WEIGHTS["gnn_collusion"]
        + peer_deviation_score * WEIGHTS["peer_deviation"]
        + access_pattern_score * WEIGHTS["access_pattern"]
    )

    # Apply HR risk weight multiplier
    composite = raw * (1 + hr_risk_weight)
    composite = max(0.0, min(100.0, composite))

    # Determine risk band
    if composite <= 30:
        band = RiskBand.LOW
    elif composite <= 60:
        band = RiskBand.MEDIUM
    elif composite <= 80:
        band = RiskBand.HIGH
    else:
        band = RiskBand.CRITICAL

    # SHAP-like feature contribution breakdown (Section 7.3)
    shap_values = {
        "isolation_forest": round(isolation_forest_score * WEIGHTS["isolation_forest"], 1),
        "lstm_sequence": round(lstm_score * WEIGHTS["lstm_sequence"], 1),
        "gnn_collusion": round(gnn_score * WEIGHTS["gnn_collusion"], 1),
        "peer_deviation": round(peer_deviation_score * WEIGHTS["peer_deviation"], 1),
        "access_pattern": round(access_pattern_score * WEIGHTS["access_pattern"], 1),
        "hr_risk_signals": round(raw * hr_risk_weight, 1),
    }

    return {
        "composite_score": round(composite, 1),
        "risk_band": band.value,
        "raw_score": round(raw, 1),
        "hr_multiplier": round(1 + hr_risk_weight, 2),
        "model_scores": {
            "isolation_forest": round(isolation_forest_score, 1),
            "lstm_sequence": round(lstm_score, 1),
            "gnn_collusion": round(gnn_score, 1),
            "peer_deviation": round(peer_deviation_score, 1),
            "access_pattern": round(access_pattern_score, 1),
        },
        "shap_values": shap_values,
    }


def get_risk_band_action(band: str) -> dict:
    """Get automatic and investigator actions for a risk band (Section 7.2)."""
    actions = {
        "low": {
            "automatic": "Log to audit trail only",
            "investigator": "No action required. Available for retrospective analysis.",
            "sla": None,
        },
        "medium": {
            "automatic": "Queue to dashboard. Email to manager.",
            "investigator": "Review within 48 hours. Mark as reviewed or escalate.",
            "sla": "48 hours",
        },
        "high": {
            "automatic": "Alert investigator. Increase monitoring frequency.",
            "investigator": "Review within 4 hours. Interview manager if needed.",
            "sla": "4 hours",
        },
        "critical": {
            "automatic": "Immediate alert. Optional: session suspension (if policy allows).",
            "investigator": "Immediate review. Preserve evidence. Initiate SAR if warranted.",
            "sla": "Immediate",
        },
    }
    return actions.get(band, actions["low"])
