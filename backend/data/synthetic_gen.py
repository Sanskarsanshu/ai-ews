"""
Synthetic Data Generator — Realistic Banking Events

Generates synthetic but realistic banking events for demo purposes.
Creates users with normal behavioral patterns AND fraud scenarios
based on the typologies described in the AI-EWS guide:
- Off-hours access patterns
- Bulk data extraction
- Multi-step fraud (create → approve → disburse)
- Collusion rings (coordinated multi-user activity)
- Privilege escalation abuse
- Data exfiltration by departing employees
"""

import random
import uuid
import math
from datetime import datetime, timedelta
from typing import List, Optional
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from models.events import (
    UniversalEvent, EventContext, EntityDetails, EnrichedFields,
    SourceSystem, EventType, UserProfile, SessionAggregates
)


# ─── User Profiles ──────────────────────────────────────────────────

DEPARTMENTS = ["Retail Banking", "Corporate Banking", "Treasury", "Loan Operations", "IT Admin", "Compliance"]
ROLES = ["Teller", "Loan Officer", "Branch Manager", "System Admin", "Treasury Analyst", "Compliance Officer"]
BRANCHES = ["Mumbai HQ", "Delhi NCR", "Bangalore", "Chennai", "Kolkata", "Hyderabad"]
IP_RANGES = ["10.1.{}.{}", "10.2.{}.{}", "192.168.1.{}"]

SYSTEMS_BY_ROLE = {
    "Teller": ["core_banking"],
    "Loan Officer": ["core_banking", "loan_origination"],
    "Branch Manager": ["core_banking", "loan_origination", "crm"],
    "System Admin": ["core_banking", "active_directory", "loan_origination", "crm", "file_server"],
    "Treasury Analyst": ["treasury_swift", "core_banking"],
    "Compliance Officer": ["core_banking", "crm", "loan_origination"],
}


def generate_user_profiles(n_users: int = 25) -> List[UserProfile]:
    """Generate realistic bank employee profiles."""
    profiles = []
    for i in range(n_users):
        role = random.choice(ROLES)
        dept = DEPARTMENTS[ROLES.index(role)]
        branch = random.choice(BRANCHES)

        profile = UserProfile(
            user_id=f"EMP{str(i+1001).zfill(5)}",
            employee_name=random.choice([
                "Rajesh Kumar", "Priya Sharma", "Amit Verma", "Sneha Patel",
                "Vikram Singh", "Ananya Gupta", "Suresh Reddy", "Meena Iyer",
                "Rahul Nair", "Deepa Joshi", "Arjun Malhotra", "Kavita Deshmukh",
                "Nitin Agarwal", "Pooja Mehta", "Sanjay Pillai", "Ritu Banerjee",
                "Manoj Tiwari", "Swati Kulkarni", "Kiran Rao", "Divya Saxena",
                "Anil Chauhan", "Neha Srivastava", "Prakash Menon", "Vandana Kapoor",
                "Rohit Mishra"
            ][i % 25]),
            role=role,
            department=dept,
            branch=branch,
            manager_id=f"EMP{str(random.randint(1001, 1005)).zfill(5)}",
            tenure_days=random.randint(30, 3650),
            access_permissions=SYSTEMS_BY_ROLE.get(role, ["core_banking"]),
            peer_group_id=f"PG-{dept.replace(' ', '_').upper()}",
            avg_events_per_day=random.uniform(20, 80),
            normal_work_hours=(9, 18),
            typical_systems=SYSTEMS_BY_ROLE.get(role, ["core_banking"]),
        )

        # Mark some users with HR risk signals (Section 5.4)
        if i in [3, 7]:   # Departing employees
            profile.resignation_flag = True
        if i == 11:         # On PIP
            profile.pip_flag = True
        if i == 15:         # Recent privilege escalation
            profile.privilege_escalation_flag = True
        if i == 19:         # Declining performance
            profile.declining_performance = True

        profiles.append(profile)

    return profiles


# ─── Event Generation ────────────────────────────────────────────────

SOURCE_TO_EVENTS = {
    SourceSystem.CORE_BANKING: [
        EventType.ACCOUNT_ACCESS, EventType.ACCOUNT_MODIFICATION,
        EventType.FUND_TRANSFER, EventType.BALANCE_QUERY
    ],
    SourceSystem.ACTIVE_DIRECTORY: [
        EventType.LOGIN_SUCCESS, EventType.LOGIN_FAILURE,
        EventType.LOGOUT, EventType.ROLE_CHANGE, EventType.PASSWORD_RESET
    ],
    SourceSystem.LOAN_ORIGINATION: [
        EventType.LOAN_APPLICATION_ACCESS, EventType.LOAN_APPROVAL,
        EventType.COLLATERAL_CHANGE, EventType.LOAN_DISBURSEMENT
    ],
    SourceSystem.TREASURY_SWIFT: [
        EventType.SWIFT_MESSAGE, EventType.TRANSACTION_INITIATION
    ],
    SourceSystem.CRM: [
        EventType.CUSTOMER_DATA_ACCESS, EventType.BULK_QUERY,
        EventType.PROFILE_MODIFICATION
    ],
}

ACCOUNT_IDS = [f"ACC{str(i).zfill(8)}" for i in range(1, 201)]
LOAN_IDS = [f"LOAN{str(i).zfill(6)}" for i in range(1, 51)]


def _generate_normal_event(
    user: UserProfile,
    base_time: datetime,
    session_id: str,
) -> UniversalEvent:
    """Generate a single normal (non-fraudulent) event."""
    # Pick a system the user normally accesses
    source_key = random.choice(user.typical_systems)
    source = SourceSystem(source_key)
    event_type = random.choice(SOURCE_TO_EVENTS.get(source, [EventType.ACCOUNT_ACCESS]))

    # Normal working hours with some jitter
    hour = random.gauss((user.normal_work_hours[0] + user.normal_work_hours[1]) / 2, 1.5)
    hour = max(user.normal_work_hours[0], min(user.normal_work_hours[1], int(hour)))
    minute = random.randint(0, 59)
    event_time = base_time.replace(hour=hour, minute=minute, second=random.randint(0, 59))

    # Normal data volume
    data_vol = random.randint(100, 5000)

    return UniversalEvent(
        timestamp_utc=event_time,
        source_system=source,
        event_type=event_type,
        user_id=user.user_id,
        session_id=session_id,
        context=EventContext(
            ip_address=f"10.1.{random.randint(1,254)}.{random.randint(1,254)}",
            geo_location=user.branch,
        ),
        entity=EntityDetails(
            affected_entity_type="account" if "account" in event_type.value else "loan",
            affected_entity_id=random.choice(ACCOUNT_IDS if "loan" not in event_type.value else LOAN_IDS),
            action_performed=random.choice(["read", "query", "view"]),
            data_volume_bytes=data_vol,
        ),
    )


def _generate_fraud_event(
    user: UserProfile,
    fraud_type: str,
    base_time: datetime,
    session_id: str,
) -> UniversalEvent:
    """Generate a fraudulent event based on fraud typology."""

    if fraud_type == "off_hours":
        # Late night access — classic insider threat indicator
        hour = random.choice([1, 2, 3, 4, 23, 0])
        event_time = base_time.replace(hour=hour, minute=random.randint(0, 59))
        return UniversalEvent(
            timestamp_utc=event_time,
            source_system=SourceSystem.CORE_BANKING,
            event_type=random.choice([EventType.ACCOUNT_ACCESS, EventType.FUND_TRANSFER]),
            user_id=user.user_id,
            session_id=session_id,
            context=EventContext(
                ip_address=f"192.168.99.{random.randint(1,254)}",  # unusual IP
                geo_location="Unknown Location",
            ),
            entity=EntityDetails(
                affected_entity_type="account",
                affected_entity_id=random.choice(ACCOUNT_IDS),
                action_performed="modify" if random.random() > 0.5 else "transfer",
                data_volume_bytes=random.randint(50000, 500000),
            ),
        )

    elif fraud_type == "bulk_extraction":
        # Bulk data access — data exfiltration pattern
        return UniversalEvent(
            timestamp_utc=base_time.replace(hour=random.randint(10, 16)),
            source_system=SourceSystem.CRM,
            event_type=EventType.BULK_QUERY,
            user_id=user.user_id,
            session_id=session_id,
            context=EventContext(
                ip_address=f"10.1.{random.randint(1,254)}.{random.randint(1,254)}",
                geo_location=user.branch,
            ),
            entity=EntityDetails(
                affected_entity_type="customer_records",
                affected_entity_id="BULK_EXPORT",
                action_performed="bulk_export",
                data_volume_bytes=random.randint(5_000_000, 50_000_000),  # 5-50 MB
            ),
        )

    elif fraud_type == "privilege_escalation":
        return UniversalEvent(
            timestamp_utc=base_time.replace(hour=random.randint(8, 17)),
            source_system=SourceSystem.ACTIVE_DIRECTORY,
            event_type=EventType.PRIVILEGE_ESCALATION,
            user_id=user.user_id,
            session_id=session_id,
            context=EventContext(
                ip_address=f"10.1.{random.randint(1,254)}.{random.randint(1,254)}",
                geo_location=user.branch,
            ),
            entity=EntityDetails(
                affected_entity_type="user_account",
                affected_entity_id=user.user_id,
                action_performed="privilege_escalation",
                data_volume_bytes=256,
            ),
        )

    elif fraud_type == "multi_step_loan":
        # Create → Approve → Disburse in quick succession
        event_types = [
            EventType.LOAN_APPLICATION_ACCESS,
            EventType.COLLATERAL_CHANGE,
            EventType.LOAN_APPROVAL,
            EventType.LOAN_DISBURSEMENT,
        ]
        et = random.choice(event_types)
        return UniversalEvent(
            timestamp_utc=base_time.replace(
                hour=random.randint(10, 15),
                minute=random.randint(0, 59)
            ),
            source_system=SourceSystem.LOAN_ORIGINATION,
            event_type=et,
            user_id=user.user_id,
            session_id=session_id,
            context=EventContext(
                ip_address=f"10.1.{random.randint(1,254)}.{random.randint(1,254)}",
                geo_location=user.branch,
            ),
            entity=EntityDetails(
                affected_entity_type="loan",
                affected_entity_id=random.choice(LOAN_IDS),
                action_performed=et.value.split("_")[-1],
                data_volume_bytes=random.randint(1000, 10000),
            ),
        )

    # Default fallback
    return _generate_normal_event(user, base_time, session_id)


def generate_event_stream(
    users: List[UserProfile],
    days: int = 7,
    events_per_user_per_day: int = 40,
    fraud_ratio: float = 0.05,
) -> List[dict]:
    """
    Generate a complete event stream with normal + fraud events.

    Args:
        users: List of user profiles
        days: Number of days to simulate
        events_per_user_per_day: Average events per user per day
        fraud_ratio: Fraction of events that are fraudulent

    Returns:
        List of event dicts sorted by timestamp
    """
    events = []
    base_date = datetime.utcnow() - timedelta(days=days)

    # Users designated as fraudulent
    fraud_user_ids = set()
    for u in users:
        if u.resignation_flag or u.pip_flag:
            fraud_user_ids.add(u.user_id)
    # Also add 2 random users as fraudulent
    normal_users = [u for u in users if u.user_id not in fraud_user_ids]
    for u in random.sample(normal_users, min(2, len(normal_users))):
        fraud_user_ids.add(u.user_id)

    fraud_types = ["off_hours", "bulk_extraction", "privilege_escalation", "multi_step_loan"]

    for day in range(days):
        current_date = base_date + timedelta(days=day)

        for user in users:
            session_id = str(uuid.uuid4())
            n_events = max(5, int(random.gauss(events_per_user_per_day, 10)))

            for _ in range(n_events):
                is_fraud = (
                    user.user_id in fraud_user_ids
                    and random.random() < fraud_ratio * 3  # higher fraud rate for flagged users
                )

                if is_fraud:
                    event = _generate_fraud_event(
                        user,
                        random.choice(fraud_types),
                        current_date,
                        session_id,
                    )
                    event.enriched.risk_flags.append("synthetic_fraud")
                else:
                    event = _generate_normal_event(user, current_date, session_id)

                # Add basic enrichment
                event.enriched.user_role = user.role
                event.enriched.user_department = user.department
                event.enriched.manager_id = user.manager_id
                event.enriched.user_tenure_days = user.tenure_days
                event.enriched.peer_group_id = user.peer_group_id
                event.enriched.hour_of_day = event.timestamp_utc.hour
                event.enriched.day_of_week = event.timestamp_utc.weekday()
                event.enriched.is_off_hours = (
                    event.timestamp_utc.hour < user.normal_work_hours[0]
                    or event.timestamp_utc.hour > user.normal_work_hours[1]
                )

                events.append(event.model_dump(mode="json"))

    # Sort by timestamp
    events.sort(key=lambda e: e["timestamp_utc"])
    return events


if __name__ == "__main__":
    users = generate_user_profiles(25)
    events = generate_event_stream(users, days=7, events_per_user_per_day=30)
    print(f"Generated {len(events)} events for {len(users)} users over 7 days")
    print(f"Sample event keys: {list(events[0].keys())}")

    # Count fraud events
    fraud_count = sum(1 for e in events if "synthetic_fraud" in e.get("enriched", {}).get("risk_flags", []))
    print(f"Fraud events: {fraud_count} ({fraud_count/len(events)*100:.1f}%)")
