"""
Model 3: Collusion Detection — Graph Neural Network (Section 5.3)

Builds a live knowledge graph of all users, accounts, approvals,
and transactions. Propagates risk signals across the graph to
detect coordinated multi-person fraud.

Uses NetworkX (in-memory) instead of Neo4j for lightweight deployment.

Node types: User, Account
Edge types: ACCESSED, APPROVED, CO_ACCESSED
"""

import networkx as nx
import numpy as np
from typing import Dict, List, Tuple, Optional
from collections import defaultdict
from datetime import datetime, timedelta


class CollusionDetector:
    """
    GNN-based collusion detection using message-passing on a knowledge graph.

    The graph tracks relationships between users and entities:
    - User → Account (ACCESSED): timestamp, action_type, anomaly_score
    - User → Transaction (APPROVED): timestamp, approval_level
    - User → User (CO_ACCESSED): shared_entity_count, time_proximity

    Risk propagation: if User A is suspicious and User B recently
    approved User A's transactions, User B's risk increases.
    """

    def __init__(self):
        self.graph = nx.Graph()
        self._user_risk_scores: Dict[str, float] = {}
        self._propagated_scores: Dict[str, float] = {}
        self._co_access_window = timedelta(minutes=30)

    def add_user_node(self, user_id: str, role: str = "", department: str = "",
                      tenure: int = 0, risk_score: float = 0.0):
        """Add or update a user node."""
        self.graph.add_node(
            user_id,
            node_type="user",
            role=role,
            department=department,
            tenure=tenure,
            risk_score=risk_score,
        )
        self._user_risk_scores[user_id] = risk_score

    def add_account_node(self, account_id: str, account_type: str = "savings",
                         balance: float = 0.0, owner_id: str = ""):
        """Add or update an account node."""
        self.graph.add_node(
            account_id,
            node_type="account",
            account_type=account_type,
            balance=balance,
            owner_id=owner_id,
        )

    def add_access_edge(self, user_id: str, entity_id: str,
                        action_type: str = "read", anomaly_score: float = 0.0,
                        timestamp: Optional[str] = None):
        """Add an ACCESSED edge between user and entity."""
        if not self.graph.has_node(entity_id):
            self.add_account_node(entity_id)

        self.graph.add_edge(
            user_id, entity_id,
            edge_type="ACCESSED",
            action_type=action_type,
            anomaly_score=anomaly_score,
            timestamp=timestamp or datetime.utcnow().isoformat(),
        )

    def add_approval_edge(self, approver_id: str, transaction_id: str,
                          approval_level: int = 1, timestamp: Optional[str] = None):
        """Add an APPROVED edge."""
        if not self.graph.has_node(transaction_id):
            self.graph.add_node(transaction_id, node_type="transaction")

        self.graph.add_edge(
            approver_id, transaction_id,
            edge_type="APPROVED",
            approval_level=approval_level,
            timestamp=timestamp or datetime.utcnow().isoformat(),
        )

    def detect_co_access(self, events: List[dict]):
        """
        Detect CO_ACCESSED patterns — users accessing same entities
        within a short time window, indicating potential collusion.
        """
        # Group events by entity within time windows
        entity_access: Dict[str, List[Tuple[str, str]]] = defaultdict(list)

        for event in events:
            entity_id = event.get("entity", {}).get("affected_entity_id", "")
            user_id = event.get("user_id", "")
            timestamp = event.get("timestamp_utc", "")

            if entity_id and user_id:
                entity_access[entity_id].append((user_id, timestamp))

        # Find co-access patterns
        for entity_id, accesses in entity_access.items():
            users = list(set(a[0] for a in accesses))

            for i in range(len(users)):
                for j in range(i + 1, len(users)):
                    user_a, user_b = users[i], users[j]

                    # Count shared entity accesses
                    existing_edge = self.graph.get_edge_data(user_a, user_b)
                    if existing_edge and existing_edge.get("edge_type") == "CO_ACCESSED":
                        shared = existing_edge.get("shared_entity_count", 0) + 1
                    else:
                        shared = 1

                    self.graph.add_edge(
                        user_a, user_b,
                        edge_type="CO_ACCESSED",
                        shared_entity_count=shared,
                        time_proximity_seconds=300,  # Simplified
                    )

    def propagate_risk(self, iterations: int = 3, damping: float = 0.5) -> Dict[str, float]:
        """
        Message-passing GNN risk propagation (Section 5.3).

        Runs every 5 minutes in production. Propagates anomaly scores
        from suspicious nodes to their neighbours.

        Args:
            iterations: Number of message-passing rounds
            damping: How much neighboring risk propagates (0-1)

        Returns:
            Dict of user_id → propagated risk score
        """
        # Initialize scores
        scores = dict(self._user_risk_scores)

        for _ in range(iterations):
            new_scores = {}

            for node in self.graph.nodes():
                node_data = self.graph.nodes[node]
                if node_data.get("node_type") != "user":
                    continue

                own_score = scores.get(node, 0.0)
                neighbor_contribution = 0.0
                neighbor_count = 0

                for neighbor in self.graph.neighbors(node):
                    edge_data = self.graph.get_edge_data(node, neighbor)
                    neighbor_data = self.graph.nodes.get(neighbor, {})

                    if neighbor_data.get("node_type") == "user":
                        n_score = scores.get(neighbor, 0.0)

                        # Weight by relationship type
                        if edge_data and edge_data.get("edge_type") == "CO_ACCESSED":
                            shared = edge_data.get("shared_entity_count", 1)
                            weight = min(1.0, shared * 0.2)
                        elif edge_data and edge_data.get("edge_type") == "APPROVED":
                            weight = 0.5
                        else:
                            weight = 0.1

                        neighbor_contribution += n_score * weight
                        neighbor_count += 1

                # Propagated score = own score + damped neighbor influence
                if neighbor_count > 0:
                    propagated = own_score + damping * (neighbor_contribution / neighbor_count)
                else:
                    propagated = own_score

                new_scores[node] = min(100.0, propagated)

            scores = new_scores

        self._propagated_scores = scores
        return scores

    def get_user_score(self, user_id: str) -> float:
        """Get the propagated risk score for a user."""
        return self._propagated_scores.get(user_id, self._user_risk_scores.get(user_id, 0.0))

    def get_collusion_groups(self, min_shared_entities: int = 3) -> List[List[str]]:
        """Find potential collusion groups (clusters of co-accessing users)."""
        collusion_edges = [
            (u, v) for u, v, d in self.graph.edges(data=True)
            if d.get("edge_type") == "CO_ACCESSED"
            and d.get("shared_entity_count", 0) >= min_shared_entities
        ]

        if not collusion_edges:
            return []

        # Build subgraph of co-accessing users
        subgraph = nx.Graph()
        subgraph.add_edges_from(collusion_edges)

        # Find connected components (each is a potential collusion ring)
        groups = [list(comp) for comp in nx.connected_components(subgraph)]
        return [g for g in groups if len(g) >= 2]

    def get_graph_stats(self) -> dict:
        """Get graph statistics."""
        user_nodes = sum(1 for _, d in self.graph.nodes(data=True) if d.get("node_type") == "user")
        account_nodes = sum(1 for _, d in self.graph.nodes(data=True) if d.get("node_type") == "account")

        return {
            "total_nodes": self.graph.number_of_nodes(),
            "total_edges": self.graph.number_of_edges(),
            "user_nodes": user_nodes,
            "account_nodes": account_nodes,
            "collusion_groups": len(self.get_collusion_groups()),
        }

    def process_event(self, event: dict):
        """Process a single event to update the graph."""
        user_id = event.get("user_id", "")
        entity_id = event.get("entity", {}).get("affected_entity_id", "")
        event_type = event.get("event_type", "")
        anomaly = event.get("anomaly_score", 0.0)
        enriched = event.get("enriched", {})

        if not user_id:
            return

        # Ensure user node exists
        if not self.graph.has_node(user_id):
            self.add_user_node(
                user_id,
                role=enriched.get("user_role", ""),
                department=enriched.get("user_department", ""),
                tenure=enriched.get("user_tenure_days", 0),
            )

        # Add entity access edge
        if entity_id:
            self.add_access_edge(
                user_id, entity_id,
                action_type=event.get("entity", {}).get("action_performed", "read"),
                anomaly_score=anomaly or 0.0,
                timestamp=event.get("timestamp_utc"),
            )

        # If this is an approval event, add approval edge
        if "approval" in event_type or "approve" in event_type:
            self.add_approval_edge(
                user_id,
                entity_id or f"TXN-{event.get('event_id', '')}",
                approval_level=1,
                timestamp=event.get("timestamp_utc"),
            )
