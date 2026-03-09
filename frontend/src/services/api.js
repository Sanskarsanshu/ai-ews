const API_BASE = 'http://localhost:8000';

export async function fetchAlerts(status = null, limit = 50) {
  const params = new URLSearchParams();
  if (status) params.set('status', status);
  params.set('limit', limit.toString());
  const res = await fetch(`${API_BASE}/api/alerts?${params}`);
  return res.json();
}

export async function fetchAlertDetail(alertId) {
  const res = await fetch(`${API_BASE}/api/alerts/${alertId}`);
  return res.json();
}

export async function updateAlertStatus(alertId, status, note = '') {
  const params = new URLSearchParams({ status, note });
  const res = await fetch(`${API_BASE}/api/alerts/${alertId}/status?${params}`, {
    method: 'PUT',
  });
  return res.json();
}

export async function fetchUsers() {
  const res = await fetch(`${API_BASE}/api/users`);
  return res.json();
}

export async function fetchUserTimeline(userId, limit = 100) {
  const res = await fetch(`${API_BASE}/api/users/${userId}/timeline?limit=${limit}`);
  return res.json();
}

export async function fetchUserRisk(userId) {
  const res = await fetch(`${API_BASE}/api/users/${userId}/risk`);
  return res.json();
}

export async function fetchPeerComparison(userId) {
  const res = await fetch(`${API_BASE}/api/users/${userId}/peers`);
  return res.json();
}

export async function fetchStats() {
  const res = await fetch(`${API_BASE}/api/stats`);
  return res.json();
}

export async function fetchRecentEvents(limit = 50) {
  const res = await fetch(`${API_BASE}/api/events/recent?limit=${limit}`);
  return res.json();
}

export async function fetchGraphStats() {
  const res = await fetch(`${API_BASE}/api/graph/stats`);
  return res.json();
}

export async function fetchCollusionGroups() {
  const res = await fetch(`${API_BASE}/api/graph/collusion`);
  return res.json();
}

export function createWebSocket(onMessage) {
  const ws = new WebSocket('ws://localhost:8000/ws');
  ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    onMessage(data);
  };
  ws.onopen = () => {
    console.log('[AI-EWS] WebSocket connected');
  };
  ws.onerror = (err) => {
    console.warn('[AI-EWS] WebSocket error', err);
  };
  return ws;
}
