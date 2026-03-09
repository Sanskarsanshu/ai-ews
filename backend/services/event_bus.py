"""
Event Bus — In-Memory Kafka Simulator

Replaces Apache Kafka for lightweight Windows deployment.
Implements the same pub/sub topic-based messaging with:
- Named topics matching Section 4.1 (ews.raw.*, ews.normalised, etc.)
- Multiple subscribers per topic
- Async publish/subscribe
- Event persistence to SQLite for replay

Production equivalent: Apache Kafka with Zookeeper
"""

import asyncio
import json
import sqlite3
import os
from datetime import datetime
from typing import Dict, List, Callable, Any, Optional
from collections import defaultdict


class EventBus:
    """
    Lightweight Kafka-like event bus using asyncio queues.

    Topics (from Section 4.1):
    - ews.raw.core_banking     (12 partitions in prod)
    - ews.raw.active_directory (12 partitions in prod)
    - ews.raw.loan_origination (12 partitions in prod)
    - ews.normalised           (24 partitions in prod)
    - ews.enriched             (24 partitions in prod)
    - ews.scored               (12 partitions in prod)
    - ews.alerts               (6 partitions in prod)
    """

    # Topic definitions matching Section 4.1
    TOPICS = [
        "ews.raw.core_banking",
        "ews.raw.active_directory",
        "ews.raw.loan_origination",
        "ews.raw.treasury_swift",
        "ews.raw.crm",
        "ews.raw.file_server",
        "ews.raw.email",
        "ews.normalised",
        "ews.enriched",
        "ews.scored",
        "ews.alerts",
        "ews.dlq",  # Dead Letter Queue for malformed events
    ]

    def __init__(self, db_path: str = "data/ews_events.db"):
        self._subscribers: Dict[str, List[asyncio.Queue]] = defaultdict(list)
        self._handlers: Dict[str, List[Callable]] = defaultdict(list)
        self._db_path = db_path
        self._event_count: Dict[str, int] = defaultdict(int)
        self._running = False
        self._init_db()

    def _init_db(self):
        """Initialize SQLite for event persistence (simulates Kafka log)."""
        os.makedirs(os.path.dirname(self._db_path) if os.path.dirname(self._db_path) else ".", exist_ok=True)
        conn = sqlite3.connect(self._db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                event_data TEXT NOT NULL,
                timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
                processed INTEGER DEFAULT 0
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_topic ON events(topic)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_timestamp ON events(timestamp)")
        conn.commit()
        conn.close()

    async def publish(self, topic: str, event_data: dict):
        """
        Publish an event to a topic.
        Equivalent to KafkaProducer.send() in production.
        """
        # Persist to SQLite (simulates Kafka log durability)
        conn = sqlite3.connect(self._db_path)
        conn.execute(
            "INSERT INTO events (topic, event_data) VALUES (?, ?)",
            (topic, json.dumps(event_data, default=str))
        )
        conn.commit()
        conn.close()

        self._event_count[topic] += 1

        # Deliver to all subscribers
        for queue in self._subscribers.get(topic, []):
            await queue.put(event_data)

        # Call registered handlers
        for handler in self._handlers.get(topic, []):
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(event_data)
                else:
                    handler(event_data)
            except Exception as e:
                print(f"[EventBus] Handler error on {topic}: {e}")

    def subscribe(self, topic: str) -> asyncio.Queue:
        """
        Subscribe to a topic. Returns a queue that receives events.
        Equivalent to KafkaConsumer.subscribe() in production.
        """
        queue = asyncio.Queue(maxsize=10000)
        self._subscribers[topic].append(queue)
        return queue

    def register_handler(self, topic: str, handler: Callable):
        """Register an async handler function for a topic."""
        self._handlers[topic].append(handler)

    def get_stats(self) -> dict:
        """Get event bus statistics (like kafka-consumer-groups)."""
        return {
            "topics": {t: self._event_count.get(t, 0) for t in self.TOPICS},
            "total_events": sum(self._event_count.values()),
            "active_subscribers": {
                t: len(subs) for t, subs in self._subscribers.items() if subs
            },
        }

    def get_recent_events(self, topic: str, limit: int = 50) -> List[dict]:
        """Get recent events from a topic (like kafka-console-consumer)."""
        conn = sqlite3.connect(self._db_path)
        cursor = conn.execute(
            "SELECT event_data, timestamp FROM events WHERE topic = ? ORDER BY id DESC LIMIT ?",
            (topic, limit)
        )
        events = []
        for row in cursor.fetchall():
            evt = json.loads(row[0])
            evt["_bus_timestamp"] = row[1]
            events.append(evt)
        conn.close()
        return list(reversed(events))

    def get_all_events(self, topic: Optional[str] = None) -> List[dict]:
        """Get all events, optionally filtered by topic."""
        conn = sqlite3.connect(self._db_path)
        if topic:
            cursor = conn.execute(
                "SELECT event_data FROM events WHERE topic = ? ORDER BY id",
                (topic,)
            )
        else:
            cursor = conn.execute("SELECT event_data FROM events ORDER BY id")
        events = [json.loads(row[0]) for row in cursor.fetchall()]
        conn.close()
        return events


# Global singleton
event_bus = EventBus()
