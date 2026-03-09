"""
Alert Engine & LLM-Powered Investigation Briefs — Section 8

Handles:
  1. Alert generation when risk threshold is crossed
  2. Evidence collection (24h events, SHAP-ranked)
  3. LLM narrative generation (template-based for hackathon)
  4. Regulatory compliance auto-tagging (Section 8.3)
  5. Case management basics
"""

import uuid
import hashlib
import json
from datetime import datetime, timedelta
from typing import List, Dict, Optional

from models.events import Alert, AlertSeverity, AlertStatus, RiskBand


# Risk score thresholds for alert generation
ALERT_THRESHOLDS = {
    "medium": 31,
    "high": 61,
    "critical": 81,
}

# Regulatory tags (Section 8.3)
REGULATORY_MAPPINGS = {
    "fund_transfer": ["PMLA", "FEMA", "RBI Master Direction on KYC"],
    "bulk_query": ["DPDP Act 2023", "IT Act Section 43A", "RBI Cybersecurity Framework"],
    "customer_data_access": ["DPDP Act 2023", "IT Act Section 43A", "RBI Cybersecurity Framework"],
    "privilege_escalation": ["SEBI Cyber Security Circular", "ISO 27001 A.9"],
    "role_change": ["SEBI Cyber Security Circular", "ISO 27001 A.9"],
    "loan_approval": ["PCI-DSS Requirement 8", "Basel Committee on Internal Controls"],
    "collateral_change": ["PCI-DSS Requirement 8", "Basel Committee on Internal Controls"],
    "swift_message": ["SWIFT CSP", "RBI RTGS/NEFT Security Guidelines"],
    "transaction_initiation": ["SWIFT CSP", "RBI RTGS/NEFT Security Guidelines"],
}


class AlertEngine:
    """Generates alerts and investigation briefs when risk thresholds are crossed."""

    def __init__(self):
        self.alerts: List[Alert] = []
        self._alert_counts: Dict[str, int] = {"medium": 0, "high": 0, "critical": 0}

    def check_and_generate(
        self,
        user_id: str,
        user_name: str,
        user_role: str,
        user_department: str,
        composite_score: float,
        risk_band: str,
        shap_values: dict,
        trigger_events: List[dict],
        model_scores: dict = None,
    ) -> Optional[Alert]:
        """
        Check if score exceeds threshold and generate alert if needed.

        Only generates alerts for Medium (31+) and above.
        """
        if composite_score < ALERT_THRESHOLDS["medium"]:
            return None

        # Determine severity
        if composite_score >= ALERT_THRESHOLDS["critical"]:
            severity = AlertSeverity.CRITICAL
        elif composite_score >= ALERT_THRESHOLDS["high"]:
            severity = AlertSeverity.HIGH
        else:
            severity = AlertSeverity.MEDIUM

        band = RiskBand(risk_band)

        # Collect regulatory tags based on event types
        reg_tags = set()
        for event in trigger_events:
            evt_type = event.get("event_type", "")
            for tag in REGULATORY_MAPPINGS.get(evt_type, []):
                reg_tags.add(tag)

        # Get top contributing features from SHAP
        sorted_features = sorted(
            shap_values.items(), key=lambda x: abs(x[1]), reverse=True
        )
        top_features = [f[0] for f in sorted_features[:5]]

        # Generate investigation brief
        brief = self._generate_investigation_brief(
            user_name=user_name,
            user_role=user_role,
            user_department=user_department,
            score=composite_score,
            top_features=top_features,
            shap_values=shap_values,
            model_scores=model_scores or {},
            trigger_events=trigger_events[:5],
        )

        # Create evidence hashes (Section 9 — Evidence Vault)
        evidence_hashes = []
        for event in trigger_events[:10]:
            event_str = json.dumps(event, default=str, sort_keys=True)
            hash_val = hashlib.sha256(event_str.encode()).hexdigest()
            evidence_hashes.append(hash_val)

        alert = Alert(
            user_id=user_id,
            user_name=user_name,
            user_role=user_role,
            user_department=user_department,
            composite_risk_score=composite_score,
            risk_band=band,
            severity=severity,
            trigger_events=trigger_events[:10],
            shap_breakdown=shap_values,
            top_features=top_features,
            investigation_brief=brief,
            regulatory_tags=list(reg_tags),
            evidence_hashes=evidence_hashes,
        )

        self.alerts.append(alert)
        self._alert_counts[severity.value] = self._alert_counts.get(severity.value, 0) + 1

        return alert

    def _generate_investigation_brief(
        self,
        user_name: str,
        user_role: str,
        user_department: str,
        score: float,
        top_features: List[str],
        shap_values: dict,
        model_scores: dict,
        trigger_events: List[dict],
    ) -> str:
        """
        Generate LLM-style investigation brief (Section 8.2).

        Uses structured templates — same output format as fine-tuned Mistral-7B.
        Format: User Profile → Detected Behaviour → Contextual Anomalies → Next Steps
        """
        # Build feature descriptions
        feature_descriptions = {
            "isolation_forest": "behavioral pattern significantly deviates from historical baseline",
            "lstm_sequence": "unusual sequence of actions detected in current session",
            "gnn_collusion": "graph analysis reveals suspicious coordination with other users",
            "peer_deviation": "activity significantly differs from peer group norms",
            "access_pattern": "abnormal access patterns detected across systems",
            "hr_risk_signals": "HR indicators suggest elevated insider threat risk",
        }

        top_desc = []
        for feat in top_features[:3]:
            desc = feature_descriptions.get(feat, f"elevated {feat.replace('_', ' ')}")
            contribution = shap_values.get(feat, 0)
            top_desc.append(f"• {desc} (contributing +{contribution:.0f} to risk score)")

        # Determine primary detection source
        if model_scores:
            primary_model = max(model_scores, key=model_scores.get)
        else:
            primary_model = top_features[0] if top_features else "isolation_forest"

        # Count relevant event types
        event_types = [e.get("event_type", "") for e in trigger_events]
        unique_types = set(event_types)

        brief = f"""INVESTIGATION BRIEF — AI-EWS Alert
{'='*50}

📋 USER PROFILE
   Name: {user_name}
   Role: {user_role}
   Department: {user_department}
   Risk Score: {score:.0f}/100 ({'CRITICAL' if score >= 81 else 'HIGH' if score >= 61 else 'MEDIUM'})

🔍 DETECTED BEHAVIOUR
   The AI-EWS system has flagged this employee based on the following
   observations detected by the {primary_model.replace('_', ' ').title()} model:

{chr(10).join(top_desc)}

📊 CONTEXTUAL ANOMALIES
   - {len(trigger_events)} suspicious events recorded in the current monitoring window
   - Event types involved: {', '.join(unique_types)}
   - Primary detection model: {primary_model.replace('_', ' ').title()}
   - Model scores: IF={model_scores.get('isolation_forest', 0):.0f}, LSTM={model_scores.get('lstm_sequence', 0):.0f}, GNN={model_scores.get('gnn_collusion', 0):.0f}

📌 RECOMMENDED NEXT STEPS
   1. Review the entity timeline for the past 24 hours
   2. Cross-reference with peer group activity in same time window
   3. Check for related alerts on connected users (collusion indicator)
   4. {'Initiate immediate evidence preservation and consider SAR filing' if score >= 81 else 'Schedule interview with employee manager within SLA'}

⚠️  Note: This brief was auto-generated by AI-EWS. All findings must be
   verified by a qualified fraud investigator before any action is taken.
"""
        return brief

    def get_alerts(self, status: Optional[str] = None, limit: int = 50) -> List[dict]:
        """Get alerts, optionally filtered by status."""
        alerts = self.alerts
        if status:
            alerts = [a for a in alerts if a.status.value == status]

        # Sort by score descending
        alerts = sorted(alerts, key=lambda a: a.composite_risk_score, reverse=True)

        return [a.model_dump(mode="json") for a in alerts[:limit]]

    def update_alert_status(self, alert_id: str, new_status: str, note: str = "") -> bool:
        """Update alert status (case management)."""
        for alert in self.alerts:
            if alert.alert_id == alert_id:
                alert.status = AlertStatus(new_status)
                if note:
                    alert.case_notes.append({
                        "timestamp": datetime.utcnow().isoformat(),
                        "note": note,
                        "action": new_status,
                    })
                return True
        return False

    def get_stats(self) -> dict:
        return {
            "total_alerts": len(self.alerts),
            "by_severity": self._alert_counts,
            "by_status": {
                status.value: sum(1 for a in self.alerts if a.status == status)
                for status in AlertStatus
            },
        }
