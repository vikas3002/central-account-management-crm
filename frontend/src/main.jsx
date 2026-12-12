import React, { useCallback, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  BrainCircuit,
  Building2,
  CalendarDays,
  Check,
  ClipboardList,
  Copy,
  Download,
  LayoutDashboard,
  LogOut,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  UserCheck,
  Users,
} from 'lucide-react';
import EntityModal from './components/EntityModal';
import MarkdownReport from './components/MarkdownReport';
import './style.css';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000';

const ENTITY_ENDPOINTS = {
  Properties: '/api/properties',
  Owners: '/api/owners',
  Guests: '/api/guests',
  Bookings: '/api/bookings',
  Tasks: '/api/tasks',
  Agents: '/api/users',
};

const TITLES = {
  properties: 'Property portfolio',
  owners: 'Property owners',
  guests: 'Guest directory',
  bookings: 'Booking overview',
  tasks: 'Tasks & follow-ups',
  agents: 'Team & agents',
};

function formatINR(val) {
  return `₹${Number(val || 0).toLocaleString('en-IN')}`;
}

function StatusPill({ value }) {
  const s = String(value || '').toLowerCase();
  let cls = 'gray';
  if (['active', 'confirmed', 'completed', 'low'].includes(s)) cls = 'green';
  else if (['in progress', 'pending', 'medium'].includes(s)) cls = 'amber';
  else if (['cancelled', 'inactive', 'high'].includes(s)) cls = 'red';
  return <span className={`pill ${cls}`}>{value || '—'}</span>;
}

function App() {
  const [token, setToken] = useState(localStorage.getItem('crm_token') || '');
  const [user, setUser] = useState(null);
  const [page, setPage] = useState('Dashboard');
  const [data, setData] = useState({});
  const [filter, setFilter] = useState('');
  const [error, setError] = useState('');
  const [toast, setToast] = useState(null);

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  const [editMode, setEditMode] = useState(false);
  const [initialLoading, setInitialLoading] = useState(Boolean(localStorage.getItem('crm_token')));
  const [refreshing, setRefreshing] = useState(false);
  const [lastSynced, setLastSynced] = useState('');

  const [modalState, setModalState] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const [reportType, setReportType] = useState('executive');
  const [reportFocus, setReportFocus] = useState('');
  const [aiLoading, setAiLoading] = useState(false);
  const [aiReport, setAiReport] = useState(null);
  const [copied, setCopied] = useState(false);

  const request = useCallback(
    async (path, opts = {}) => {
      const r = await fetch(API + path, {
        ...opts,
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
          ...opts.headers,
        },
      });
      let j = {};
      try {
        j = await r.json();
      } catch {
        j = {};
      }
      if (r.status === 401) {
        localStorage.removeItem('crm_token');
        setToken('');
        setUser(null);
        throw new Error(j.detail || 'Session expired. Please sign in again.');
      }
      if (!r.ok) {
        throw new Error(j.detail || 'Request failed');
      }
      return j;
    },
    [token]
  );

  const applyBootstrap = useCallback((b) => {
    if (!b) return;
    if (b.user) setUser(b.user);
    setData({
      dashboard: b.dashboard || {},
      properties: b.properties || [],
      owners: b.owners || [],
      guests: b.guests || [],
      bookings: b.bookings || [],
      tasks: b.tasks || [],
      users: b.users || [],
      agents: b.users || [],
    });
  }, []);

  const load = useCallback(async () => {
    if (!token) {
      setInitialLoading(false);
      return;
    }
    setError('');
    try {
      const b = await request('/api/bootstrap');
      applyBootstrap(b);
    } catch (e) {
      setError(e.message || 'Failed to load data');
    } finally {
      setInitialLoading(false);
    }
  }, [token, request, applyBootstrap]);

  useEffect(() => {
    if (token) load();
    else setInitialLoading(false);
  }, [token, load]);

  async function handleRefresh() {
    setRefreshing(true);
    setError('');
    try {
      if (user?.role === 'agent') {
        await load();
        const nowStr = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
        setLastSynced(nowStr);
        setToast({ type: 'success', text: 'Assigned records refreshed.' });
        return;
      }
      const res = await request('/api/refresh', { method: 'POST' });
      if (res.bootstrap) {
        applyBootstrap(res.bootstrap);
      } else {
        await load();
      }
      const nowStr = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
      setLastSynced(nowStr);
      if (res.synced && res.counts) {
        const c = res.counts;
        const delTotal = Object.values(c.deleted || {}).reduce((a, b) => a + b, 0);
        setToast({
          type: 'success',
          text: `Synced with Google Sheets (${c.Properties} properties, ${c.Bookings} bookings, ${c.Tasks} tasks${delTotal ? `, ${delTotal} removed` : ''}).`,
        });
      } else {
        setToast({ type: 'success', text: res.message || 'Dashboard refreshed.' });
      }
    } catch (e) {
      setError(e.message || 'Refresh failed');
    } finally {
      setRefreshing(false);
    }
  }

  async function login(e) {
    e.preventDefault();
    setError('');
    try {
      const body = new URLSearchParams({ username: email, password });
      const r = await fetch(API + '/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body,
      });
      const j = await r.json();
      if (!r.ok) {
        setError(j.detail || 'Login failed');
        return;
      }
      localStorage.setItem('crm_token', j.access_token);
      setToken(j.access_token);
      setUser(j.user);
    } catch (err) {
      setError(err.message || 'Unable to connect to backend API');
    }
  }

  function logout() {
    localStorage.removeItem('crm_token');
    setToken('');
    setUser(null);
    setPage('Dashboard');
    setEditMode(false);
    setAiReport(null);
  }

  const isAdmin = user?.role === 'admin';
  const isManager = user?.role === 'regional_manager';
  const isAgent = user?.role === 'agent';
  const canToggleEdit = isAdmin || isManager;

  function canAddEntity(entity) {
    if (isAdmin) return true;
    if (isManager) return entity === 'Agents';
    return false;
  }

  function canEditEntity(entity) {
    if (isAdmin) return true;
    if (isManager) return entity === 'Properties' || entity === 'Agents';
    return false;
  }

  function canEditRow(entity, record) {
    if (isAdmin) return true;
    if (isManager) {
      if (entity === 'Properties') return !user?.region || record.region === user.region;
      return entity === 'Agents';
    }
    return false;
  }

  function canDeleteEntity(entity, record) {
    if (entity === 'Agents' && record && record.id === user?.id) return false;
    if (isAdmin) return true;
    if (isManager) return entity === 'Agents';
    return false;
  }

  async function handleSaveEntity(payload) {
    const { entity, record } = modalState;
    const base = ENTITY_ENDPOINTS[entity];
    let url = record ? `${base}/${record.id}` : base;
    let method = record ? 'PUT' : 'POST';
    if (entity === 'Properties' && isManager && record) {
      url = `${base}/${record.id}/agent`;
      method = 'PATCH';
    }
    const res = await request(url, { method, body: JSON.stringify(payload) });
    setModalState(null);
    await load();
    if (res.sheet_error) {
      setToast({ type: 'warning', text: `Saved in CRM, but Google Sheet sync failed: ${res.sheet_error}` });
    } else if (res.sheet_synced) {
      setToast({ type: 'success', text: `${record ? 'Updated' : 'Created'} & synced to Google Sheets.` });
    } else {
      setToast({ type: 'success', text: `${record ? 'Updated' : 'Created'} successfully.` });
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    setDeleting(true);
    setError('');
    try {
      const { entity, record } = deleteTarget;
      const res = await request(`${ENTITY_ENDPOINTS[entity]}/${record.id}`, { method: 'DELETE' });
      setDeleteTarget(null);
      await load();
      if (res.sheet_error) {
        setToast({ type: 'warning', text: `Deleted in CRM, but Google Sheet removal failed: ${res.sheet_error}` });
      } else if (res.sheet_synced) {
        setToast({ type: 'success', text: 'Deleted from CRM & Google Sheets.' });
      } else {
        setToast({ type: 'success', text: 'Record deleted.' });
      }
    } catch (e) {
      setError(e.message || 'Delete failed');
      setDeleteTarget(null);
    } finally {
      setDeleting(false);
    }
  }

  async function generateReport() {
    setAiLoading(true);
    setError('');
    try {
      const res = await request('/api/ai/summary', {
        method: 'POST',
        body: JSON.stringify({ report_type: reportType, focus: reportFocus.trim() || null }),
      });
      setAiReport(res);
    } catch (e) {
      setError(e.message || 'AI report failed');
    } finally {
      setAiLoading(false);
    }
  }

  function copyReport() {
    if (!aiReport?.summary) return;
    navigator.clipboard.writeText(aiReport.summary);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  function downloadReport() {
    if (!aiReport?.summary) return;
    const blob = new Blob([aiReport.summary], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `crm-${aiReport.report_type || 'report'}-${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  if (token && !user && initialLoading) {
    return (
      <div className="login">
        <div className="login-card" style={{ textAlign: 'center' }}>
          <div className="brand-mark" style={{ margin: '0 auto 18px' }}>C</div>
          <h1 style={{ fontSize: 20 }}>Loading CRM workspace...</h1>
          <p className="muted" style={{ marginBottom: 0 }}>Fetching your portfolio, bookings, and tasks.</p>
        </div>
      </div>
    );
  }

  if (!token || !user) {
    return (
      <div className="login">
        <div className="login-card">
          <div className="brand-mark">C</div>
          <p className="eyebrow">WORKSPACE ACCESS</p>
          <h1>Welcome to CRM</h1>
          <p className="muted">Sign in to manage properties, bookings, Google Sheets sync, and AI reports.</p>
          <form onSubmit={login}>
            <label>Email address</label>
            <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" placeholder="you@example.com" required />
            <label>Password</label>
            <input value={password} onChange={(e) => setPassword(e.target.value)} type="password" placeholder="Enter password" required />
            <button className="primary">Sign in</button>
          </form>
          {error && <p className="error">{error}</p>}
          <small>Local admin credentials are configured in backend/.env.</small>
        </div>
      </div>
    );
  }

  const nav = [
    ['Dashboard', LayoutDashboard],
    ['Properties', Building2],
    ['Owners', UserCheck],
    ['Guests', Users],
    ['Bookings', CalendarDays],
    ['Tasks', ClipboardList],
    ...(isAdmin || isManager ? [['Agents', ShieldCheck]] : []),
  ];

  const pageKey = page.toLowerCase();
  const rawRows = Array.isArray(data[pageKey]) ? data[pageKey] : [];
  const rows = rawRows.filter((r) =>
    !filter || JSON.stringify(r).toLowerCase().includes(filter)
  );

  const columnsByPage = {
    properties: [
      { key: 'external_id', label: 'ID', render: (r) => r.external_id || `PR${String(r.id).padStart(4, '0')}` },
      { key: 'name', label: 'Property' },
      { key: 'property_type', label: 'Type' },
      { key: 'city', label: 'Location', render: (r) => `${r.city}, ${r.region}` },
      { key: 'max_guests', label: 'Capacity', render: (r) => `${r.bedrooms} BHK · ${r.max_guests} guests` },
      { key: 'nightly_rate', label: 'Nightly Rate', render: (r) => formatINR(r.nightly_rate) },
      { key: 'owner', label: 'Owner' },
      { key: 'agent', label: 'Agent' },
      { key: 'active', label: 'Status', render: (r) => <StatusPill value={r.active ? 'Active' : 'Inactive'} /> },
    ],
    owners: [
      { key: 'name', label: 'Name' },
      { key: 'email', label: 'Email' },
      { key: 'phone', label: 'Phone' },
      { key: 'city', label: 'City' },
      { key: 'properties_count', label: 'Properties', render: (r) => r.properties_count ?? 0 },
    ],
    guests: [
      { key: 'name', label: 'Name' },
      { key: 'email', label: 'Email' },
      { key: 'phone', label: 'Phone' },
    ],
    bookings: [
      { key: 'reference', label: 'Booking ID' },
      { key: 'property', label: 'Property' },
      { key: 'guest', label: 'Guest' },
      { key: 'check_in', label: 'Dates', render: (r) => `${r.check_in} → ${r.check_out}` },
      { key: 'guests', label: 'Guests' },
      { key: 'room_revenue', label: 'Gross', render: (r) => formatINR((r.room_revenue || 0) + (r.addons || 0)) },
      { key: 'owner_payout', label: 'Owner Payout', render: (r) => formatINR(r.owner_payout) },
      { key: 'status', label: 'Status', render: (r) => <StatusPill value={r.status} /> },
    ],
    tasks: [
      { key: 'external_id', label: 'Task ID', render: (r) => r.external_id || `TS${String(r.id).padStart(4, '0')}` },
      { key: 'title', label: 'Title' },
      { key: 'category', label: 'Type' },
      { key: 'property', label: 'Property' },
      { key: 'assignee', label: 'Assignee' },
      { key: 'priority', label: 'Priority', render: (r) => <StatusPill value={r.priority} /> },
      { key: 'status', label: 'Status', render: (r) => <StatusPill value={r.status} /> },
      { key: 'due_date', label: 'Due Date' },
    ],
    agents: [
      { key: 'external_id', label: 'ID', render: (r) => r.external_id || (r.role === 'admin' ? 'ADMIN' : `AG${String(r.id).padStart(3, '0')}`) },
      { key: 'name', label: 'Name' },
      { key: 'email', label: 'Email' },
      { key: 'phone', label: 'Phone' },
      { key: 'role', label: 'Role', render: (r) => <StatusPill value={r.role.replace('_', ' ')} /> },
      { key: 'region', label: 'Region', render: (r) => r.region || 'All India' },
      { key: 'assigned_properties_count', label: 'Properties', render: (r) => r.assigned_properties_count ?? 0 },
      { key: 'active', label: 'Status', render: (r) => <StatusPill value={r.active ? 'Active' : 'Inactive'} /> },
    ],
  };

  const cols = columnsByPage[pageKey] || [];
  const allowActions = canToggleEdit && editMode && canEditEntity(page);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="logo"><span>C</span><b>CRM</b></div>
        <div className="workspace">CENTRAL OPERATIONS</div>
        {nav.map(([n, Icon]) => (
          <button
            key={n}
            onClick={() => { setPage(n); setFilter(''); }}
            className={page === n ? 'nav active' : 'nav'}
          >
            <Icon size={18} />{n}
          </button>
        ))}
        <div className="side-bottom">
          <div className="user-mini">
            <div className="avatar">{user.name?.[0]}</div>
            <div><b>{user.name}</b><small>{user.role.replace('_', ' ')}</small></div>
          </div>
          <button className="nav" onClick={logout}><LogOut size={18} />Sign out</button>
        </div>
      </aside>

      <main className="main">
        <header>
          <div>
            <p className="eyebrow">CENTRAL ACCOUNT MANAGEMENT</p>
            <h1>{page}</h1>
          </div>
          <div className="header-right">
            <span className="role-pill">{user.region || 'All India'} · {user.role.replace('_', ' ')}</span>
            {canToggleEdit ? (
              <button
                type="button"
                className={`edit-toggle ${editMode ? 'on' : ''}`}
                onClick={() => setEditMode((v) => !v)}
                title={isAdmin ? 'Toggle Edit Mode across CRM' : 'Toggle Edit Mode to assign property agents and manage regional agents'}
              >
                <Pencil size={15} />
                {editMode ? 'Edit Mode: ON' : 'Edit Mode: OFF'}
              </button>
            ) : (
              <span className="role-pill">Read-only access</span>
            )}
            <button
              type="button"
              className="refresh-btn"
              onClick={handleRefresh}
              disabled={refreshing}
              title={isAgent ? 'Refresh assigned records' : 'Sync changes from Google Sheets and refresh dashboard'}
            >
              <RefreshCw size={15} className={refreshing ? 'spin' : ''} />
              {refreshing ? 'Syncing...' : lastSynced ? `Refresh (${lastSynced})` : isAgent ? 'Refresh' : 'Refresh & Sync'}
            </button>
          </div>
        </header>

        {canToggleEdit && editMode && (
          <div className="banner edit-banner">
            <span>
              <strong>Edit Mode enabled</strong> —{' '}
              {isAdmin
                ? 'Full CRM editing active across all records.'
                : 'Regional Manager mode: you can change the assigned agent on regional properties and manage agents in your region.'}
              {data.dashboard?.google_sheets_configured ? ' Changes sync automatically to Google Sheets.' : ''}
            </span>
            <button type="button" onClick={() => setEditMode(false)}>Exit Edit Mode</button>
          </div>
        )}

        {toast && (
          <div className={`banner ${toast.type}`}>
            <span>{toast.text}</span>
            <button type="button" onClick={() => setToast(null)}>✕</button>
          </div>
        )}

        {error && (
          <div className="banner error-banner">
            <span>{error}</span>
            <button type="button" onClick={() => setError('')}>✕</button>
          </div>
        )}

        {page === 'Dashboard' ? (
          <>
            <section className="welcome">
              <div>
                <p className="eyebrow">OVERVIEW</p>
                <h2>Good to see you, {user.name.split(' ')[0]}.</h2>
                <p>Live portfolio metrics with two-way Google Sheets sync and AI-powered GPT reporting.</p>
              </div>
              <div className="welcome-icon"><Building2 size={34} /></div>
            </section>

            <section className="stats">
              {[
                ['Properties', data.dashboard?.properties ?? 0, 'in your portfolio'],
                ['Active bookings', data.dashboard?.bookings ?? 0, 'non-cancelled'],
                ['Gross revenue', formatINR(data.dashboard?.gross_revenue), 'recorded revenue'],
                ['Owner payout', formatINR(data.dashboard?.owner_payout), 'estimated settlements'],
                ['Open tasks', data.dashboard?.open_tasks ?? 0, 'pending follow-ups'],
              ].map(([t, v, s]) => (
                <div className="stat" key={t}><span>{t}</span><strong>{v}</strong><small>{s}</small></div>
              ))}
            </section>

            <section className="panel">
              <div className="panel-head">
                <div>
                  <h3>Portfolio snapshot</h3>
                  <p>Jump to any section{editMode ? ' or create a new record directly' : ''}</p>
                </div>
                <button className="secondary" onClick={handleRefresh} disabled={refreshing}>
                  <RefreshCw size={14} className={refreshing ? 'spin' : ''} />
                  {refreshing ? 'Syncing Sheet...' : 'Refresh from Google Sheet'}
                </button>
              </div>
              <div className="quick-grid">
                {nav.slice(1).map(([n, Icon]) => (
                  <div className="quick-card" key={n}>
                    <button onClick={() => setPage(n)} className="quick">
                      <Icon size={20} />
                      <b>{n} ({(data[n.toLowerCase()] || []).length})</b>
                      <span>View records →</span>
                    </button>
                    {canToggleEdit && editMode && canAddEntity(n) && (
                      <button
                        type="button"
                        className="quick-add"
                        onClick={() => setModalState({ entity: n, record: null })}
                      >
                        <Plus size={13} /> Add {n === 'Properties' ? 'Property' : n.slice(0, -1)}
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </section>

            <section className="ai-card">
              <div className="ai-header">
                <div className="ai-icon"><BrainCircuit size={21} /></div>
                <div className="ai-title-wrap">
                  <h3>
                    AI GPT Business Report
                    {user.openai_model && <span className="model-pill">{user.openai_model}</span>}
                  </h3>
                  <p>Generate structured executive, financial, operations, or regional reports from live CRM metrics.</p>
                </div>
              </div>

              <div className="ai-controls">
                <select value={reportType} onChange={(e) => setReportType(e.target.value)}>
                  <option value="executive">Executive Summary</option>
                  <option value="revenue">Revenue &amp; Payouts Report</option>
                  <option value="operations">Operations &amp; Tasks Report</option>
                  <option value="regional">Regional Performance Report</option>
                </select>
                <input
                  value={reportFocus}
                  onChange={(e) => setReportFocus(e.target.value)}
                  placeholder="Optional focus (e.g. Top properties in West region, overdue tasks...)"
                />
                <button type="button" className="primary-inline" onClick={generateReport} disabled={aiLoading}>
                  <BrainCircuit size={15} />
                  {aiLoading ? 'Generating Report...' : 'Generate AI Report'}
                </button>
              </div>

              {aiReport && (
                <div className="ai-report-box">
                  <div className="ai-report-toolbar">
                    <span>
                      Report Type: <strong>{aiReport.report_type}</strong> · Model: <strong>{aiReport.model}</strong> ·{' '}
                      {new Date(aiReport.generated_at).toLocaleString()}
                    </span>
                    <div className="ai-report-actions">
                      <button type="button" className="secondary" onClick={copyReport}>
                        {copied ? <Check size={14} /> : <Copy size={14} />}
                        {copied ? 'Copied' : 'Copy'}
                      </button>
                      <button type="button" className="secondary" onClick={downloadReport}>
                        <Download size={14} />
                        Download .md
                      </button>
                    </div>
                  </div>
                  <MarkdownReport content={aiReport.summary} />
                </div>
              )}
            </section>
          </>
        ) : (
          <section className="panel">
            <div className="panel-head">
              <div>
                <h3>{TITLES[pageKey] || page}</h3>
                <p>{rows.length} records available in your access scope</p>
              </div>
              <div className="table-actions">
                <div className="search">
                  <Search size={15} />
                  <input
                    value={filter}
                    placeholder="Search records..."
                    onChange={(e) => setFilter(e.target.value.toLowerCase())}
                  />
                </div>
                {canToggleEdit && editMode && canAddEntity(page) && (
                  <button
                    type="button"
                    className="primary-inline"
                    onClick={() => setModalState({ entity: page, record: null })}
                  >
                    <Plus size={15} />
                    Add {page === 'Properties' ? 'Property' : page.slice(0, -1)}
                  </button>
                )}
                <button className="secondary" onClick={handleRefresh} disabled={refreshing}>
                  <RefreshCw size={14} className={refreshing ? 'spin' : ''} />
                  Refresh
                </button>
              </div>
            </div>

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    {cols.map((c) => <th key={c.key}>{c.label}</th>)}
                    {allowActions && <th>Actions</th>}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={r.id || i}>
                      {cols.map((c) => (
                        <td key={c.key}>
                          {c.render ? c.render(r) : (r[c.key] ?? '—')}
                        </td>
                      ))}
                      {allowActions && (
                        <td>
                          <div className="row-actions">
                            {canEditRow(page, r) && (
                              <button
                                type="button"
                                className="icon-btn"
                                title={isManager && page === 'Properties' ? 'Change Assigned Agent' : 'Edit'}
                                onClick={() => setModalState({ entity: page, record: r })}
                              >
                                <Pencil size={14} />
                              </button>
                            )}
                            {canDeleteEntity(page, r) && (
                              <button
                                type="button"
                                className="icon-btn danger"
                                title="Delete"
                                onClick={() => setDeleteTarget({ entity: page, record: r })}
                              >
                                <Trash2 size={14} />
                              </button>
                            )}
                          </div>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
              {rows.length === 0 && (
                <div className="empty">
                  No records found.{' '}
                  {canToggleEdit && editMode && canAddEntity(page)
                    ? 'Click Add above to create one.'
                    : isAgent
                      ? 'You have read-only access to CRM records.'
                      : 'Turn on Edit Mode to manage records, or sync from Google Sheets.'}
                </div>
              )}
            </div>
          </section>
        )}
      </main>

      {modalState && (
        <EntityModal
          entity={modalState.entity}
          record={modalState.record}
          refs={data}
          currentUser={user}
          onClose={() => setModalState(null)}
          onSave={handleSaveEntity}
        />
      )}

      {deleteTarget && (
        <div className="modal-backdrop" onClick={() => setDeleteTarget(null)}>
          <div className="modal-card small-modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <p className="eyebrow">CONFIRM DELETE</p>
                <h3>Delete {deleteTarget.record.name || deleteTarget.record.title || deleteTarget.record.reference}?</h3>
              </div>
            </div>
            <p className="muted" style={{ marginBottom: 18 }}>
              This will delete the record from the CRM database
              {data.dashboard?.google_sheets_configured ? ' and remove it from your Google Sheet' : ''}.
              {deleteTarget.entity === 'Properties' ? ' Any bookings linked to this property will also be deleted.' : ''}
            </p>
            <div className="modal-actions">
              <button type="button" className="secondary" onClick={() => setDeleteTarget(null)} disabled={deleting}>
                Cancel
              </button>
              <button type="button" className="primary-inline danger-btn" onClick={confirmDelete} disabled={deleting}>
                {deleting ? 'Deleting...' : 'Yes, Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
