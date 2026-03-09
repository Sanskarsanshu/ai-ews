# AI-Driven Early Warning System (AI-EWS)

An end-to-end, behavioral intelligence platform designed to detect internal and privileged user fraud in banking systems. Built as a 5-layer architecture, this platform monitors user activity across multiple systems, establishes individual behavioral baselines, detects anomalies using advanced AI models, and provides a real-time investigation dashboard.

This project was developed for the **iDEA 2.0 Hackathon**.

## 🏗️ 5-Layer Architecture

This system implements a complete data pipeline from ingestion to visualization, adapted to run on a lightweight environment while maintaining 100% architectural fidelity with enterprise systems.

### 1. Data Ingestion Layer
Simulates Change Data Capture (CDC) streams from banking systems.
* **In-Memory Event Bus:** A native Python `asyncio` implementation replacing Kafka for lightweight deployments.
* **Synthetic Data Generator:** Creates realistic banking events for multiple users, injecting fraudulent scenarios (e.g., off-hours access, bulk exports, privilege escalation).
* **Universal Event Schema:** Standardizes events from Core Banking, AD/LDAP, and Loan Origination systems into a consistent Pydantic schema.

### 2. Stream Processing Layer
Simulates Apache Flink stateful processing.
* **Normalization & Validation:** Ensures all incoming events match the schema.
* **Event Enrichment:** Joins real-time technical events with static HR data (Role, Department, Peer Group).
* **Session Aggregation:** Groups user actions into 30-minute stateful windows for temporal analysis.

### 3. AI Behavioral Engine
The core intelligence layer featuring 4 specialized models:
* **Isolation Forest:** Trains an individual behavioral baseline for *every single user*, tracking login times, access volumes, and peer deviations. Includes peer-group fallback for new users (Cold-Start handling).
* **LSTM Autoencoder:** Analyzes the chronological sequence of user actions per role group to detect anomalous workflows.
* **GNN Collusion Detector:** A `NetworkX`-based knowledge graph that maps relationships between Users, Accounts, and IP Addresses to detect coordinated fraud rings via risk propagation.
* **Psycho-Behavioral Fusion:** Integrates HR signals (e.g., pending resignation, poor performance reviews) to adjust technical risk scores based on insider threat indicators.

### 4. Risk Scoring & Alert Engine
* **Composite Scoring:** Mathematically combines outputs from all 4 AI models, applying fixed weights to generate a final risk score (0-100).
* **SHAP-like Explainability:** Calculates the exact contribution of each model/feature to the final score.
* **Alert Generation:** Triggers alerts for Medium (31+), High (61+), and Critical (81+) risk bands.
* **Investigation Briefs:** Automatically generates LLM-style narrative summaries of the incident.
* **Evidence Vault:** Stamps all trigger events with a cryptographic SHA-256 hash for tamper-evident auditing.

### 5. Investigation Dashboard (React)
A React-based frontend providing a dark-themed, premium banking aesthetic for fraud investigators.
* **Alert Triage Queue:** Prioritized queue of all generated alerts.
* **Entity Timeline:** Chronological view of user activity leading up to an alert.
* **Risk Score Breakdown:** Visual bar chart showing the SHAP feature contributions.
* **Peer Group Comparison:** Compares the flagged user's activity metrics against their role group average.
* **Case Management:** Tools to update alert statuses, escalate, or close as false positives.
* **Real-time Updates:** Connected to the backend via WebSocket for instant UI refreshes.

---

## 🚀 Getting Started

To run the complete AI-EWS platform locally:

### Prerequisites
* Python 3.10+
* Node.js v18+
* npm

### 1. Start the Backend (API + AI Engine)
The backend uses FastAPI and handles data generation, model training, scoring, and the WebSocket server.

```bash
cd backend
pip install -r requirements.txt
python main.py
```
*The backend will automatically generate data, train all AI models, score events, and start the server on `http://localhost:8000`.*

### 2. Start the Frontend (React Dashboard)
The frontend connects to the backend to display the investigation UI.

```bash
cd frontend
npm install
npm run dev
```
*Open your browser and navigate to the URL provided by Vite (e.g., `http://localhost:5173` or `http://localhost:5174`).*

---

## 🛠️ Tech Stack
* **Backend:** Python, FastAPI, Uvicorn, Pydantic, asyncio, SQLite
* **Machine Learning:** scikit-learn (Isolation Forest), PyTorch (simulated LSTM), NetworkX (GNN)
* **Frontend:** React, Vite, CSS (Vanilla, custom design system)
* **Architecture Simulation:** Custom in-memory Kafka & Flink equivalents.

---
*Developed with a focus on comprehensive insider threat detection, combining technical anomaly detection with psycho-behavioral context.*
