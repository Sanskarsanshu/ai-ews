"""
Model 4: Psycho-Behavioral Risk Indicator Fusion (Section 5.4)

Combines non-invasive HR signals with technical behavioral signals
to create a holistic risk portrait. Enables pre-crime intervention.

HR Signal Weights (from Section 5.4):
  - Resignation / Offboarding: +20%
  - PIP / Disciplinary Action: +12%
  - Privilege Escalation (HR-approved): +10%
  - Declining Performance Reviews: +5%
  - Leave Immediately After Incident: +20%

Max contribution: 25% of total risk score.
"""

from typing import Dict, Optional


class PsychoBehavioralFusion:
    """
    Fuses HR signals with technical behavioral signals.
    HR signals contribute max 25% of total risk score.
    """

    # Signal weights from Section 5.4
    SIGNAL_WEIGHTS = {
        "resignation_flag": 0.20,       # +20%: 68% show data exfiltration (Ponemon 2023)
        "pip_flag": 0.12,               # +12%: Financial stress precursor to fraud
        "privilege_escalation_flag": 0.10,  # +10%: New access exceeding norm
        "declining_performance": 0.05,  # +5%: Correlates with disengagement
        "leave_after_incident": 0.20,   # +20%: Classic cover behaviour
    }

    MAX_HR_CONTRIBUTION = 0.25  # Max 25% of total score

    def __init__(self):
        self._user_hr_signals: Dict[str, dict] = {}

    def load_hr_signals(self, user_id: str, signals: dict):
        """
        Load HR signals for a user (from nightly secure data pull).

        Args:
            user_id: Employee ID
            signals: Dict with boolean flags for each HR signal
        """
        self._user_hr_signals[user_id] = signals

    def compute_hr_risk_weight(self, user_id: str) -> float:
        """
        Compute the HR risk weight multiplier for a user.

        Returns:
            Float weight to multiply with technical score.
            e.g., 0.0 (no HR risk) to 0.25 (max HR risk)
        """
        signals = self._user_hr_signals.get(user_id, {})
        if not signals:
            return 0.0

        total_weight = 0.0
        for signal_name, weight in self.SIGNAL_WEIGHTS.items():
            if signals.get(signal_name, False):
                total_weight += weight

        # Cap at maximum contribution
        return min(total_weight, self.MAX_HR_CONTRIBUTION)

    def get_signal_breakdown(self, user_id: str) -> dict:
        """
        Get detailed breakdown of active HR signals for a user.
        Used for SHAP explainability in the dashboard.
        """
        signals = self._user_hr_signals.get(user_id, {})
        breakdown = {}

        signal_descriptions = {
            "resignation_flag": "Employee has submitted resignation or is in offboarding",
            "pip_flag": "Employee is under Performance Improvement Plan or disciplinary action",
            "privilege_escalation_flag": "Recent HR-approved privilege escalation beyond historical norm",
            "declining_performance": "Declining trend in performance reviews over last 2 cycles",
            "leave_after_incident": "Took leave immediately after a flagged security incident",
        }

        for signal_name, weight in self.SIGNAL_WEIGHTS.items():
            if signals.get(signal_name, False):
                breakdown[signal_name] = {
                    "active": True,
                    "weight": weight,
                    "description": signal_descriptions.get(signal_name, ""),
                    "contribution_pct": f"+{int(weight * 100)}%",
                }

        return breakdown

    def load_from_user_profile(self, user_profile) -> float:
        """
        Load HR signals from a UserProfile object and return the weight.
        """
        signals = {
            "resignation_flag": user_profile.resignation_flag,
            "pip_flag": user_profile.pip_flag,
            "privilege_escalation_flag": user_profile.privilege_escalation_flag,
            "declining_performance": user_profile.declining_performance,
            "leave_after_incident": user_profile.leave_after_incident,
        }
        self._user_hr_signals[user_profile.user_id] = signals
        return self.compute_hr_risk_weight(user_profile.user_id)
