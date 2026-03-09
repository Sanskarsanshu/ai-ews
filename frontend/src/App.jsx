import { useState, useEffect, useCallback } from 'react'
import {
  fetchAlerts, fetchAlertDetail, fetchUserTimeline, fetchUserRisk,
  fetchPeerComparison, fetchStats, updateAlertStatus, createWebSocket
} from './services/api'

/* ═══════════════════════════════════════════════════════════════════
   AI-EWS Investigation Dashboard — Section 9 of Implementation Guide

   6 Modules:
     1. Alert Triage Queue — sorted by risk score, color-coded
     2. Entity Timeline — chronological events with anomaly colors
     3. Risk Score Breakdown — SHAP horizontal bar chart
     4. Peer Group Comparison
     5. Case Management — status updates, notes
     6. Evidence Vault — SHA-256 hash chain
   ═══════════════════════════════════════════════════════════════════ */

function App() {
  const [alerts, setAlerts] = useState([])
  const [selectedAlert, setSelectedAlert] = useState(null)
  const [timeline, setTimeline] = useState([])
  const [riskData, setRiskData] = useState(null)
  const [peerData, setPeerData] = useState(null)
  const [stats, setStats] = useState(null)
  const [activeTab, setActiveTab] = useState('alerts')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [wsConnected, setWsConnected] = useState(false)

  // ─── Data Loading ─────────────────────────────────────────────
  const loadAlerts = useCallback(async () => {
    try {
      const data = await fetchAlerts(null, 50)
      setAlerts(data)
      setError(null)
    } catch (err) {
      setError('Cannot connect to AI-EWS backend. Start: python main.py')
    }
  }, [])

  const loadStats = useCallback(async () => {
    try {
      const data = await fetchStats()
      setStats(data)
    } catch {}
  }, [])

  useEffect(() => {
    const init = async () => {
      setLoading(true)
      await loadAlerts()
      await loadStats()
      setLoading(false)
    }
    init()

    // WebSocket for real-time updates
    try {
      const ws = createWebSocket((data) => {
        if (data.type === 'initial_alerts') {
          setAlerts(data.data)
        } else if (data.type === 'alert_updated') {
          loadAlerts()
        }
        setWsConnected(true)
      })
      return () => ws.close()
    } catch {}
  }, [loadAlerts, loadStats])

  // ─── Select Alert and Load Details ────────────────────────────
  const selectAlert = async (alert) => {
    setSelectedAlert(alert)
    setActiveTab('detail')
    try {
      const [tl, risk, peers] = await Promise.all([
        fetchUserTimeline(alert.user_id, 60),
        fetchUserRisk(alert.user_id),
        fetchPeerComparison(alert.user_id),
      ])
      setTimeline(tl)
      setRiskData(risk)
      setPeerData(peers)
    } catch (err) {
      console.error('Failed to load details:', err)
    }
  }

  const handleStatusUpdate = async (alertId, status) => {
    await updateAlertStatus(alertId, status, `Status changed to ${status}`)
    await loadAlerts()
    if (selectedAlert && selectedAlert.alert_id === alertId) {
      setSelectedAlert(prev => ({ ...prev, status }))
    }
  }

  // ─── Stats Derived ────────────────────────────────────────────
  const criticalCount = alerts.filter(a => a.severity === 'critical').length
  const highCount = alerts.filter(a => a.severity === 'high').length
  const mediumCount = alerts.filter(a => a.severity === 'medium').length

  // ─── Render ───────────────────────────────────────────────────
  return (
    <div className="app-container">
      {/* ─── Header ─── */}
      <header className="header">
        <div className="header-brand">
          <div className="header-logo">⚡</div>
          <div>
            <div className="header-title">AI-EWS</div>
            <div className="header-subtitle">Early Warning System • Fraud Detection</div>
          </div>
        </div>

        <div className="header-stats">
          <div className="stat-item">
            <div className="stat-value critical">{criticalCount}</div>
            <div className="stat-label">Critical</div>
          </div>
          <div className="stat-item">
            <div className="stat-value high">{highCount}</div>
            <div className="stat-label">High</div>
          </div>
          <div className="stat-item">
            <div className="stat-value medium">{mediumCount}</div>
            <div className="stat-label">Medium</div>
          </div>
          <div className="stat-item">
            <div className="stat-value total">{alerts.length}</div>
            <div className="stat-label">Total</div>
          </div>
        </div>

        <div className="header-live">
          <div className="live-dot"></div>
          <span className="live-text">{wsConnected ? 'LIVE' : 'CONNECTING'}</span>
        </div>
      </header>

      {/* ─── Navigation ─── */}
      <nav className="nav-tabs">
        {[
          { id: 'alerts', label: '🔔 Alert Triage Queue' },
          { id: 'detail', label: '🔍 Investigation Detail' },
          { id: 'overview', label: '📊 System Overview' },
        ].map(tab => (
          <button
            key={tab.id}
            className={`nav-tab ${activeTab === tab.id ? 'active' : ''}`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      {/* ─── Main Content ─── */}
      <main className="main-content">
        {loading ? (
          <LoadingState />
        ) : error ? (
          <ErrorState message={error} />
        ) : (
          <>
            {activeTab === 'alerts' && (
              <AlertTriageQueue alerts={alerts} onSelect={selectAlert} />
            )}
            {activeTab === 'detail' && selectedAlert && (
              <InvestigationDetail
                alert={selectedAlert}
                timeline={timeline}
                riskData={riskData}
                peerData={peerData}
                onStatusUpdate={handleStatusUpdate}
              />
            )}
            {activeTab === 'detail' && !selectedAlert && (
              <div className="card" style={{ textAlign: 'center', padding: '60px' }}>
                <div style={{ fontSize: 48, marginBottom: 16 }}>🔍</div>
                <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 8 }}>
                  Select an alert to investigate
                </div>
                <div style={{ color: 'var(--text-muted)' }}>
                  Go to the Alert Triage Queue and click on any alert
                </div>
              </div>
            )}
            {activeTab === 'overview' && (
              <SystemOverview stats={stats} alerts={alerts} />
            )}
          </>
        )}
      </main>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   Module 1: Alert Triage Queue (Section 9.1)
   ═══════════════════════════════════════════════════════════════════ */
function AlertTriageQueue({ alerts, onSelect }) {
  const [filter, setFilter] = useState('all')

  const filtered = filter === 'all'
    ? alerts
    : alerts.filter(a => a.severity === filter)

  return (
    <div>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-header">
          <h2 className="card-title">🔔 Alert Triage Queue</h2>
          <div style={{ display: 'flex', gap: 8 }}>
            {['all', 'critical', 'high', 'medium'].map(f => (
              <button
                key={f}
                className={`nav-tab ${filter === f ? 'active' : ''}`}
                style={{ padding: '4px 12px', fontSize: 12 }}
                onClick={() => setFilter(f)}
              >
                {f.charAt(0).toUpperCase() + f.slice(1)}
                {f !== 'all' && ` (${alerts.filter(a => a.severity === f).length})`}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="alert-list">
        {filtered.length === 0 ? (
          <div className="card" style={{ textAlign: 'center', padding: 40 }}>
            <div style={{ fontSize: 32 }}>✅</div>
            <p style={{ color: 'var(--text-muted)', marginTop: 8 }}>No alerts in this category</p>
          </div>
        ) : (
          filtered.map((alert, idx) => (
            <div
              key={alert.alert_id}
              className={`alert-row ${alert.severity}`}
              onClick={() => onSelect(alert)}
              style={{ animationDelay: `${idx * 0.05}s` }}
            >
              <div className={`risk-badge ${alert.risk_band}`}>
                {Math.round(alert.composite_risk_score)}
              </div>

              <div>
                <div className="alert-user-name">{alert.user_name || alert.user_id}</div>
                <div className="alert-user-role">{alert.user_role} • {alert.user_department}</div>
                <div className="alert-tags">
                  {(alert.regulatory_tags || []).slice(0, 3).map((tag, i) => (
                    <span key={i} className="reg-tag">{tag}</span>
                  ))}
                </div>
              </div>

              <div>
                <span className={`alert-severity severity-${alert.severity}`}>
                  {alert.severity}
                </span>
              </div>

              <div>
                <span className="alert-status">{(alert.status || '').replace(/_/g, ' ')}</span>
              </div>

              <div className="alert-time">
                {new Date(alert.timestamp).toLocaleString('en-IN', {
                  day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit'
                })}
              </div>

              <div style={{ textAlign: 'right' }}>
                <div style={{
                  fontSize: 11, color: 'var(--text-muted)'
                }}>
                  {(alert.top_features || []).slice(0, 2).join(', ')}
                </div>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   Investigation Detail — Modules 2-6 combined
   ═══════════════════════════════════════════════════════════════════ */
function InvestigationDetail({ alert, timeline, riskData, peerData, onStatusUpdate }) {
  const [showBrief, setShowBrief] = useState(false)

  return (
    <div>
      {/* Alert Header */}
      <div className="card" style={{ marginBottom: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
            <div className={`risk-badge ${alert.risk_band}`} style={{ width: 64, height: 64, fontSize: 24 }}>
              {Math.round(alert.composite_risk_score)}
            </div>
            <div>
              <h2 style={{ fontSize: 20, fontWeight: 700 }}>{alert.user_name}</h2>
              <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>
                {alert.user_role} • {alert.user_department} • {alert.user_id}
              </div>
              <div className="alert-tags" style={{ marginTop: 8 }}>
                {(alert.regulatory_tags || []).map((tag, i) => (
                  <span key={i} className="reg-tag">{tag}</span>
                ))}
              </div>
            </div>
          </div>

          {/* Module 5: Case Management Actions */}
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              className="nav-tab active"
              style={{ padding: '6px 14px', fontSize: 12 }}
              onClick={() => setShowBrief(!showBrief)}
            >
              📋 {showBrief ? 'Hide Brief' : 'View Brief'}
            </button>
            <button
              className="nav-tab"
              style={{ padding: '6px 14px', fontSize: 12 }}
              onClick={() => onStatusUpdate(alert.alert_id, 'in_review')}
            >
              🔍 Mark In Review
            </button>
            <button
              className="nav-tab"
              style={{ padding: '6px 14px', fontSize: 12 }}
              onClick={() => onStatusUpdate(alert.alert_id, 'escalated')}
            >
              ⬆️ Escalate
            </button>
            <button
              className="nav-tab"
              style={{ padding: '6px 14px', fontSize: 12, color: 'var(--accent-green)' }}
              onClick={() => onStatusUpdate(alert.alert_id, 'closed_false_positive')}
            >
              ✅ Close (FP)
            </button>
          </div>
        </div>
      </div>

      {/* LLM Investigation Brief */}
      {showBrief && (
        <div className="card" style={{ marginBottom: 16 }}>
          <div className="card-header">
            <h3 className="card-title">📋 AI-Generated Investigation Brief</h3>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              Powered by LLM Narrative Engine (Section 8.2)
            </span>
          </div>
          <div className="brief-content">{alert.investigation_brief}</div>
        </div>
      )}

      {/* Detail Grid */}
      <div className="detail-panel">
        {/* Module 3: Risk Score Breakdown (SHAP) */}
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">📊 Risk Score Breakdown (SHAP)</h3>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              Score: {Math.round(alert.composite_risk_score)}/100
            </span>
          </div>
          <ShapChart shapValues={alert.shap_breakdown || riskData?.shap_values || {}} />
        </div>

        {/* Module 2: Entity Timeline */}
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">📅 Entity Timeline</h3>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              {timeline.length} events
            </span>
          </div>
          <Timeline events={timeline} />
        </div>

        {/* Module 4: Peer Group Comparison */}
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">👥 Peer Group Comparison</h3>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              {peerData?.peer_group_id || ''}
            </span>
          </div>
          <PeerComparison data={peerData} currentUserId={alert.user_id} />
        </div>

        {/* Module 6: Evidence Vault */}
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">🔐 Evidence Vault</h3>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              SHA-256 Hash Chain
            </span>
          </div>
          <EvidenceVault hashes={alert.evidence_hashes || []} />
        </div>
      </div>

      {/* HR Risk Signals */}
      {riskData?.hr_signals && Object.keys(riskData.hr_signals).length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="card-header">
            <h3 className="card-title">🧩 Psycho-Behavioral Risk Signals</h3>
          </div>
          <HrSignals signals={riskData.hr_signals} />
        </div>
      )}
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   Module 3: SHAP Chart — Feature contribution bar chart
   ═══════════════════════════════════════════════════════════════════ */
function ShapChart({ shapValues }) {
  const entries = Object.entries(shapValues)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))

  const maxVal = Math.max(...entries.map(e => Math.abs(e[1])), 1)

  const labelMap = {
    isolation_forest: 'Behavioral Baseline (IF)',
    lstm_sequence: 'Sequence Anomaly (LSTM)',
    gnn_collusion: 'Collusion Graph (GNN)',
    peer_deviation: 'Peer Group Deviation',
    access_pattern: 'Access Patterns',
    hr_risk_signals: 'HR Risk Signals',
  }

  return (
    <div className="shap-chart">
      {entries.map(([key, value]) => (
        <div key={key} className="shap-row">
          <div className="shap-label">{labelMap[key] || key}</div>
          <div className="shap-bar-container">
            <div
              className={`shap-bar ${value >= 0 ? 'positive' : 'negative'}`}
              style={{ width: `${(Math.abs(value) / maxVal) * 100}%` }}
            />
          </div>
          <div className="shap-value" style={{
            color: value >= 0 ? 'var(--risk-critical)' : 'var(--accent-green)'
          }}>
            {value >= 0 ? '+' : ''}{value.toFixed(1)}
          </div>
        </div>
      ))}
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   Module 2: Entity Timeline
   ═══════════════════════════════════════════════════════════════════ */
function Timeline({ events }) {
  if (!events.length) {
    return <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: 20 }}>No events</div>
  }

  const getBand = (score) => {
    if (!score) return 'low'
    if (score >= 81) return 'critical'
    if (score >= 61) return 'high'
    if (score >= 31) return 'medium'
    return 'low'
  }

  return (
    <div className="timeline">
      {events.slice(0, 40).map((evt, i) => {
        const ts = new Date(evt.timestamp_utc)
        const band = getBand(evt.composite_risk_score)
        return (
          <div key={i} className="timeline-event">
            <div className={`timeline-dot ${band}`}></div>
            <div className="timeline-time">
              {ts.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
            </div>
            <div className="timeline-type">
              {(evt.event_type || '').replace(/_/g, ' ')}
            </div>
            <div className="timeline-system">
              {(evt.source_system || '').replace(/_/g, ' ')}
            </div>
            <div className="timeline-score" style={{ color: `var(--risk-${band})` }}>
              {evt.composite_risk_score ? Math.round(evt.composite_risk_score) : '–'}
            </div>
          </div>
        )
      })}
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   Module 4: Peer Group Comparison
   ═══════════════════════════════════════════════════════════════════ */
function PeerComparison({ data, currentUserId }) {
  if (!data) return <div style={{ color: 'var(--text-muted)', padding: 20 }}>Loading...</div>

  return (
    <div>
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        padding: '8px 14px', backgroundColor: 'var(--bg-primary)',
        borderRadius: 8, marginBottom: 12, fontSize: 13
      }}>
        <span>This user's events: <strong style={{ color: 'var(--accent-blue)' }}>{data.user_event_count}</strong></span>
        <span>Peer average: <strong>{Math.round(data.avg_peer_event_count)}</strong></span>
        <span>Deviation: <strong style={{
          color: data.user_event_count > data.avg_peer_event_count * 1.5
            ? 'var(--risk-critical)' : 'var(--accent-green)'
        }}>
          {data.avg_peer_event_count > 0
            ? `${((data.user_event_count / data.avg_peer_event_count - 1) * 100).toFixed(0)}%`
            : 'N/A'
          }
        </strong></span>
      </div>

      <div className="peer-grid">
        {(data.peers || []).slice(0, 8).map((peer, i) => (
          <div key={i} className={`peer-card ${peer.user_id === currentUserId ? 'highlighted' : ''}`}>
            <div className="peer-name">{peer.name}</div>
            <div className="peer-role">{peer.role}</div>
            <div className="peer-stat">
              <span style={{ color: 'var(--text-muted)' }}>Events</span>
              <span style={{ fontWeight: 600 }}>{peer.event_count}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   Module 6: Evidence Vault — SHA-256 Hash Chain
   ═══════════════════════════════════════════════════════════════════ */
function EvidenceVault({ hashes }) {
  if (!hashes || hashes.length === 0) {
    return <div style={{ color: 'var(--text-muted)', padding: 20 }}>No evidence collected</div>
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <div style={{
        fontSize: 11, color: 'var(--text-muted)', padding: '4px 0',
        borderBottom: '1px solid var(--border-subtle)', marginBottom: 4
      }}>
        🔗 Cryptographically signed, tamper-evident evidence chain
      </div>
      {hashes.map((hash, i) => (
        <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: 10, color: 'var(--text-muted)', width: 24 }}>#{i + 1}</span>
          <span className="evidence-hash">{hash}</span>
        </div>
      ))}
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   HR Signals Display (Section 5.4)
   ═══════════════════════════════════════════════════════════════════ */
function HrSignals({ signals }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {Object.entries(signals).map(([key, data]) => (
        <div key={key} style={{
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          padding: '10px 14px', borderRadius: 8,
          background: 'rgba(239, 68, 68, 0.05)',
          border: '1px solid rgba(239, 68, 68, 0.1)',
        }}>
          <div>
            <div style={{ fontSize: 13, fontWeight: 600 }}>
              ⚠️ {key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())}
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{data.description}</div>
          </div>
          <div style={{
            fontSize: 14, fontWeight: 700,
            color: 'var(--risk-critical)',
            padding: '4px 10px',
            borderRadius: 8,
            background: 'rgba(239, 68, 68, 0.1)',
          }}>
            {data.contribution_pct}
          </div>
        </div>
      ))}
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   System Overview — Dashboard Stats
   ═══════════════════════════════════════════════════════════════════ */
function SystemOverview({ stats, alerts }) {
  return (
    <div>
      <div className="stats-grid">
        <StatCard
          value={stats?.total_events || 0}
          label="Total Events Processed"
          sub="Through 5-layer architecture"
          color="var(--accent-blue)"
        />
        <StatCard
          value={stats?.total_users || 0}
          label="Users Monitored"
          sub="With individual behavioral baselines"
          color="var(--accent-cyan)"
        />
        <StatCard
          value={stats?.alerts?.total_alerts || 0}
          label="Alerts Generated"
          sub={`Critical: ${alerts.filter(a => a.severity === 'critical').length}`}
          color="var(--risk-critical)"
        />
        <StatCard
          value={stats?.ai_engine?.isolation_forest?.individual_models || 0}
          label="AI Models Active"
          sub="Isolation Forest per-user models"
          color="var(--accent-purple)"
        />
        <StatCard
          value={stats?.ai_engine?.gnn?.total_nodes || 0}
          label="Graph Nodes"
          sub={`${stats?.ai_engine?.gnn?.total_edges || 0} edges analyzed`}
          color="var(--accent-green)"
        />
        <StatCard
          value={stats?.stream_processor?.active_sessions || 0}
          label="Active Sessions"
          sub="Real-time monitoring"
          color="var(--accent-amber)"
        />
      </div>

      {/* Architecture Layers Status */}
      <div className="card">
        <div className="card-header">
          <h3 className="card-title">🏗️ 5-Layer Architecture Status</h3>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {[
            { layer: 'Layer 1', name: 'Data Ingestion', desc: 'Debezium CDC → Kafka Topics', status: '✅ Active', color: 'var(--accent-green)' },
            { layer: 'Layer 2', name: 'Stream Processing', desc: `3 Flink Jobs • ${stats?.stream_processor?.normalised || 0} normalised`, status: '✅ Active', color: 'var(--accent-green)' },
            { layer: 'Layer 3', name: 'AI Behavioral Engine', desc: `IF + LSTM + GNN + Psycho-behavioral`, status: '✅ Active', color: 'var(--accent-green)' },
            { layer: 'Layer 4', name: 'Alert & Case Engine', desc: `${stats?.alerts?.total_alerts || 0} alerts generated`, status: '✅ Active', color: 'var(--accent-green)' },
            { layer: 'Layer 5', name: 'Investigation Dashboard', desc: 'React + WebSocket • Real-time', status: '✅ Active', color: 'var(--accent-green)' },
          ].map((l, i) => (
            <div key={i} style={{
              display: 'flex', alignItems: 'center', gap: 16,
              padding: '12px 16px', borderRadius: 8,
              background: 'var(--bg-secondary)',
              border: '1px solid var(--border-subtle)',
            }}>
              <div style={{
                width: 36, height: 36, borderRadius: 8,
                background: 'rgba(59, 130, 246, 0.1)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontSize: 12, fontWeight: 800, color: 'var(--accent-blue)',
              }}>
                L{i + 1}
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{l.name}</div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{l.desc}</div>
              </div>
              <div style={{ fontSize: 12, fontWeight: 600, color: l.color }}>{l.status}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

function StatCard({ value, label, sub, color }) {
  return (
    <div className="stat-card">
      <div className="stat-card-label">{label}</div>
      <div className="stat-card-value" style={{ color }}>{typeof value === 'number' ? value.toLocaleString() : value}</div>
      <div className="stat-card-sub">{sub}</div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════
   Loading & Error States
   ═══════════════════════════════════════════════════════════════════ */
function LoadingState() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '60vh', gap: 16 }}>
      <div style={{ fontSize: 48, animation: 'pulse 2s infinite' }}>⚡</div>
      <div style={{ fontSize: 18, fontWeight: 600 }}>Loading AI-EWS Dashboard...</div>
      <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>
        Connecting to backend at localhost:8000
      </div>
    </div>
  )
}

function ErrorState({ message }) {
  return (
    <div style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', height: '60vh', gap: 16
    }}>
      <div style={{ fontSize: 48 }}>⚠️</div>
      <div style={{ fontSize: 18, fontWeight: 600, color: 'var(--risk-critical)' }}>
        Connection Error
      </div>
      <div style={{ color: 'var(--text-muted)', fontSize: 13, textAlign: 'center', maxWidth: 400 }}>
        {message}
      </div>
      <div className="card" style={{ padding: 16, marginTop: 8 }}>
        <div style={{ fontSize: 12, fontFamily: 'monospace' }}>
          <div style={{ color: 'var(--text-muted)', marginBottom: 4 }}>Start the backend:</div>
          <div style={{ color: 'var(--accent-cyan)' }}>cd backend && python main.py</div>
        </div>
      </div>
    </div>
  )
}

export default App
