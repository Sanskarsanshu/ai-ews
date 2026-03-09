"""
Universal Event Schema — Section 3.4 of AI-EWS Implementation Guide

Every event from every source system is normalised into this schema.
This enables cross-system correlation which is critical for detecting
multi-step fraud patterns.
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum
import uuid


# ─── Enums ───────────────────────────────────────────────────────────

class SourceSystem(str, Enum):
    CORE_BANKING = "core_banking"
    ACTIVE_DIRECTORY = "active_directory"
    LOAN_ORIGINATION = "loan_origination"
    TREASURY_SWIFT = "treasury_swift"
    CRM = "crm"
    FILE_SERVER = "file_server"
    EMAIL = "email"


class EventType(str, Enum):
    # Core Banking events
    ACCOUNT_ACCESS = "account_access"
    ACCOUNT_MODIFICATION = "account_modification"
    FUND_TRANSFER = "fund_transfer"
    BALANCE_QUERY = "balance_query"

    # AD / LDAP events
    LOGIN_SUCCESS = "login_success"
    LOGIN_FAILURE = "login_failure"
    LOGOUT = "logout"
    ROLE_CHANGE = "role_change"
    PASSWORD_RESET = "password_reset"
    PRIVILEGE_ESCALATION = "privilege_escalation"

    # Loan events
    LOAN_APPLICATION_ACCESS = "loan_application_access"
    LOAN_APPROVAL = "loan_approval"
    COLLATERAL_CHANGE = "collateral_change"
    LOAN_DISBURSEMENT = "loan_disbursement"

    # Treasury / SWIFT
    SWIFT_MESSAGE = "swift_message"
    TRANSACTION_INITIATION = "transaction_initiation"

    # CRM
    CUSTOMER_DATA_ACCESS = "customer_data_access"
    BULK_QUERY = "bulk_query"
    PROFILE_MODIFICATION = "profile_modification"

    # File Server
    FILE_ACCESS = "file_access"
    BULK_DOWNLOAD = "bulk_download"
    USB_ACTIVITY = "usb_activity"

    # Email
    EMAIL_SENT = "email_sent"
    ATTACHMENT_SENT = "attachment_sent"


class RiskBand(str, Enum):
    LOW = "low"           # 0-30
    MEDIUM = "medium"     # 31-60
    HIGH = "high"         # 61-80
    CRITICAL = "critical" # 81-100


# ─── Context Sub-Models ─────────────────────────────────────────────

class EventContext(BaseModel):
    """Context fields: IP, device fingerprint, geo location."""
    ip_address: str = "0.0.0.0"
    device_fingerprint: Optional[str] = None
    geo_location: Optional[str] = None
    user_agent: Optional[str] = None


class EntityDetails(BaseModel):
    """Details about the entity affected by the event."""
    affected_entity_type: Optional[str] = None   # e.g., "account", "loan", "file"
    affected_entity_id: Optional[str] = None      # e.g., account number
    action_performed: Optional[str] = None        # e.g., "read", "write", "approve"
    data_volume_bytes: int = 0


class EnrichedFields(BaseModel):
    """Fields added by the Flink enrichment job (Job 2)."""
    user_role: Optional[str] = None
    user_department: Optional[str] = None
    manager_id: Optional[str] = None
    user_tenure_days: Optional[int] = None
    peer_group_id: Optional[str] = None
    risk_flags: List[str] = Field(default_factory=list)
    is_off_hours: bool = False
    day_of_week: int = 0      # 0=Monday, 6=Sunday
    hour_of_day: int = 0      # 0-23


# ─── Session Aggregates ─────────────────────────────────────────────

class SessionAggregates(BaseModel):
    """Rolling session aggregates computed by Flink Job 3."""
    session_id: str = ""
    events_in_session: int = 0
    events_per_minute: float = 0.0
    unique_entities_accessed: int = 0
    unique_systems_accessed: int = 0
    data_volume_session_mb: float = 0.0
    session_duration_minutes: float = 0.0
    session_start: Optional[datetime] = None


# ─── Main Universal Event Schema ────────────────────────────────────

class UniversalEvent(BaseModel):
    """
    Universal Event Schema (Section 3.4)

    Every event from every source system MUST conform to this schema.
    This is the backbone of cross-system correlation.
    """
    # Core identifiers
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp_utc: datetime = Field(default_factory=datetime.utcnow)
    source_system: SourceSystem
    event_type: EventType

    # User identity
    user_id: str
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))

    # Context
    context: EventContext = Field(default_factory=EventContext)

    # Entity details
    entity: EntityDetails = Field(default_factory=EntityDetails)

    # Enriched fields (populated by stream processing)
    enriched: EnrichedFields = Field(default_factory=EnrichedFields)

    # Session aggregates (populated by session aggregation job)
    session: SessionAggregates = Field(default_factory=SessionAggregates)

    # Scoring fields (populated by AI engine + risk scoring)
    anomaly_score: Optional[float] = None        # 0-100, from AI models
    composite_risk_score: Optional[float] = None  # 0-100, weighted composite
    risk_band: Optional[RiskBand] = None
    shap_values: Optional[dict] = None            # feature → contribution

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


# ─── Alert Model ─────────────────────────────────────────────────────

class AlertSeverity(str, Enum):
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertStatus(str, Enum):
    OPEN = "open"
    IN_REVIEW = "in_review"
    ESCALATED = "escalated"
    CLOSED_TRUE_POSITIVE = "closed_true_positive"
    CLOSED_FALSE_POSITIVE = "closed_false_positive"


class Alert(BaseModel):
    """Generated when composite risk score exceeds threshold."""
    alert_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    user_id: str
    user_name: str = ""
    user_role: str = ""
    user_department: str = ""
    composite_risk_score: float
    risk_band: RiskBand
    severity: AlertSeverity

    # Evidence
    trigger_events: List[dict] = Field(default_factory=list)
    shap_breakdown: dict = Field(default_factory=dict)
    top_features: List[str] = Field(default_factory=list)

    # LLM narrative
    investigation_brief: str = ""

    # Regulatory tags (Section 8.3)
    regulatory_tags: List[str] = Field(default_factory=list)

    # Case management
    status: AlertStatus = AlertStatus.OPEN
    assigned_to: Optional[str] = None
    case_notes: List[dict] = Field(default_factory=list)
    evidence_hashes: List[str] = Field(default_factory=list)


# ─── User Profile ───────────────────────────────────────────────────

class UserProfile(BaseModel):
    """User profile for enrichment and HR signal fusion."""
    user_id: str
    employee_name: str
    role: str
    department: str
    branch: str = "HQ"
    manager_id: Optional[str] = None
    tenure_days: int = 365
    access_permissions: List[str] = Field(default_factory=list)

    # HR signals for psycho-behavioral fusion (Section 5.4)
    resignation_flag: bool = False
    pip_flag: bool = False
    privilege_escalation_flag: bool = False
    declining_performance: bool = False
    leave_after_incident: bool = False

    # Peer group
    peer_group_id: str = ""

    # Historical baselines
    avg_events_per_day: float = 50.0
    normal_work_hours: tuple = (9, 18)  # start, end
    typical_systems: List[str] = Field(default_factory=list)
