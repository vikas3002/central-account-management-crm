import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';

function buildInitial(entity, record, refs, currentUser) {
  const owners = refs.owners || [];
  const props = refs.properties || [];
  const guests = refs.guests || [];
  const r = record || {};

  if (entity === 'Properties') {
    return {
      name: r.name || '',
      property_type: r.property_type || r.type || 'Apartment',
      state: r.state || '',
      region: r.region || (currentUser?.role === 'regional_manager' ? currentUser.region || '' : 'West'),
      city: r.city || '',
      address: r.address || '',
      area_sqft: r.area_sqft ?? '',
      bedrooms: r.bedrooms ?? 1,
      bathrooms: r.bathrooms ?? 1,
      max_guests: r.max_guests ?? 2,
      amenities: r.amenities || '',
      nightly_rate: r.nightly_rate ?? 0,
      owner_name: r.owner || '',
      owner_email: r.owner_email || '',
      owner_phone: r.owner_phone || '',
      agent_id: r.agent_id ?? '',
      active: r.active !== undefined ? Boolean(r.active) : true,
    };
  }
  if (entity === 'Owners') {
    return {
      name: r.name || '',
      email: r.email || '',
      phone: r.phone || '',
      city: r.city || '',
      payout_terms: r.payout_terms || '',
    };
  }
  if (entity === 'Guests') {
    return {
      name: r.name || '',
      email: r.email || '',
      phone: r.phone || '',
    };
  }
  if (entity === 'Bookings') {
    const today = new Date().toISOString().slice(0, 10);
    const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
    return {
      reference: r.reference || '',
      property_id: r.property_id ?? (props[0]?.id || ''),
      guest_id: r.guest_id ?? (guests[0]?.id || ''),
      check_in: r.check_in || today,
      check_out: r.check_out || tomorrow,
      guests: r.guests ?? 1,
      room_revenue: r.room_revenue ?? 0,
      addons: r.addons ?? 0,
      commission_pct: r.commission_pct ?? 20,
      status: (r.status || 'confirmed').toLowerCase(),
    };
  }
  if (entity === 'Agents') {
    return {
      name: r.name || '',
      email: r.email || '',
      phone: r.phone || '',
      password: '',
      role: r.role || 'agent',
      region: currentUser?.role === 'regional_manager' ? (currentUser.region || '') : (r.region || 'West'),
      active: r.active !== undefined ? Boolean(r.active) : true,
    };
  }
  return {
    title: r.title || '',
    category: r.category || 'follow-up',
    status: (r.status || 'open').toLowerCase(),
    priority: (r.priority || 'medium').toLowerCase(),
    property_id: r.property_id ?? '',
    assigned_to: r.assigned_to ?? (currentUser?.role === 'agent' ? currentUser.id : ''),
    due_date: r.due_date || '',
    notes: r.notes || '',
  };
}

export default function EntityModal({ entity, record, refs, currentUser, onClose, onSave }) {
  const [form, setForm] = useState(() => buildInitial(entity, record, refs, currentUser));
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState('');

  useEffect(() => {
    setForm(buildInitial(entity, record, refs, currentUser));
    setErr('');
  }, [entity, record, refs, currentUser]);

  const setField = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  async function handleSubmit(e) {
    e.preventDefault();
    setErr('');
    setSaving(true);
    try {
      let payload = { ...form };
      if (entity === 'Properties' && currentUser?.role === 'regional_manager' && record) {
        payload = {
          agent_id: payload.agent_id === '' ? null : Number(payload.agent_id),
        };
      } else if (entity === 'Properties') {
        payload = {
          ...payload,
          area_sqft: payload.area_sqft === '' ? null : Number(payload.area_sqft),
          bedrooms: Number(payload.bedrooms),
          bathrooms: Number(payload.bathrooms),
          max_guests: Number(payload.max_guests),
          nightly_rate: Number(payload.nightly_rate),
          owner_id: null,
          owner_name: payload.owner_name.trim(),
          owner_email: payload.owner_email.trim() || null,
          owner_phone: payload.owner_phone.trim() || null,
          agent_id: payload.agent_id === '' ? null : Number(payload.agent_id),
          active: Boolean(payload.active),
        };
      } else if (entity === 'Agents') {
        payload = {
          name: payload.name.trim(),
          email: payload.email.trim(),
          phone: payload.phone.trim() || null,
          password: payload.password ? payload.password : null,
          role: currentUser?.role === 'regional_manager' ? 'agent' : payload.role,
          region: currentUser?.role === 'regional_manager' ? (currentUser.region || null) : (payload.region.trim() || null),
          active: Boolean(payload.active),
        };
      } else if (entity === 'Bookings') {
        payload = {
          ...payload,
          reference: payload.reference.trim() || null,
          property_id: Number(payload.property_id),
          guest_id: Number(payload.guest_id),
          guests: Number(payload.guests),
          room_revenue: Number(payload.room_revenue),
          addons: Number(payload.addons),
          commission_pct: Number(payload.commission_pct),
        };
      } else if (entity === 'Tasks') {
        payload = {
          ...payload,
          property_id: payload.property_id === '' ? null : Number(payload.property_id),
          assigned_to: payload.assigned_to === '' ? null : Number(payload.assigned_to),
          due_date: payload.due_date || null,
        };
      }
      await onSave(payload);
    } catch (error) {
      setErr(error.message || 'Save failed');
    } finally {
      setSaving(false);
    }
  }

  const owners = refs.owners || [];
  const properties = refs.properties || [];
  const guests = refs.guests || [];
  const isManagerAgentAssign = entity === 'Properties' && currentUser?.role === 'regional_manager' && Boolean(record);
  const users = (refs.users || []).filter((u) => u.role !== 'admin');
  const singular = { Properties: 'Property', Owners: 'Owner', Guests: 'Guest', Bookings: 'Booking', Tasks: 'Task', Agents: 'Agent' }[entity];

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <p className="eyebrow">{isManagerAgentAssign ? 'ASSIGN AGENT' : record ? 'EDIT RECORD' : 'NEW RECORD'}</p>
            <h3>{isManagerAgentAssign ? `Assign Agent · ${record.name}` : record ? `Edit ${singular}` : `Add ${singular}`}</h3>
          </div>
          <button type="button" className="icon-btn" onClick={onClose}><X size={16} /></button>
        </div>

        <form onSubmit={handleSubmit} className="modal-form">
          {isManagerAgentAssign && (
            <div className="form-grid">
              <label className="span-2">Property
                <input disabled value={`${record.name} (${record.city}, ${record.region})`} />
              </label>
              <label className="span-2">Assigned Agent
                <select value={form.agent_id} onChange={(e) => setField('agent_id', e.target.value)}>
                  <option value="">Unassigned</option>
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.external_id || u.email})
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {entity === 'Properties' && !isManagerAgentAssign && (
            <div className="form-grid">
              <label className="span-2">Property Name *
                <input required value={form.name} onChange={(e) => setField('name', e.target.value)} />
              </label>
              <label>Property Type *
                <select value={form.property_type} onChange={(e) => setField('property_type', e.target.value)}>
                  {['Apartment', 'Villa', 'Independent House', 'Bungalow', 'Cottage', 'Penthouse', 'Studio', 'Other'].map((t) => (
                    <option key={t} value={t}>{t}</option>
                  ))}
                </select>
              </label>
              <label>Owner Name *
                <input
                  required
                  list="owner-suggestions"
                  value={form.owner_name}
                  placeholder="Type owner name..."
                  onChange={(e) => {
                    const val = e.target.value;
                    const match = owners.find((o) => o.name.toLowerCase() === val.trim().toLowerCase());
                    setForm((f) => {
                      const prevMatch = owners.find((o) => o.name.toLowerCase() === (f.owner_name || '').trim().toLowerCase());
                      return {
                        ...f,
                        owner_name: val,
                        owner_email: match ? (match.email || '') : (prevMatch ? '' : f.owner_email),
                        owner_phone: match ? (match.phone || '') : (prevMatch ? '' : f.owner_phone),
                      };
                    });
                  }}
                />
                <datalist id="owner-suggestions">
                  {owners.map((o) => <option key={o.id} value={o.name} />)}
                </datalist>
              </label>
              <label>Owner Email
                <input
                  type="email"
                  value={form.owner_email}
                  placeholder="owner@example.com"
                  onChange={(e) => setField('owner_email', e.target.value)}
                />
              </label>
              <label>Owner Phone
                <input
                  value={form.owner_phone}
                  placeholder="+91 ..."
                  onChange={(e) => setField('owner_phone', e.target.value)}
                />
              </label>
              <label>State *
                <input required value={form.state} onChange={(e) => setField('state', e.target.value)} />
              </label>
              <label>Region *
                <input required value={form.region} onChange={(e) => setField('region', e.target.value)} />
              </label>
              <label>City *
                <input required value={form.city} onChange={(e) => setField('city', e.target.value)} />
              </label>
              <label>Assigned Agent
                <select value={form.agent_id} onChange={(e) => setField('agent_id', e.target.value)}>
                  <option value="">Unassigned</option>
                  {users.map((u) => <option key={u.id} value={u.id}>{u.name} ({u.external_id || u.role})</option>)}
                </select>
              </label>
              <label>Bedrooms
                <input type="number" min="0" value={form.bedrooms} onChange={(e) => setField('bedrooms', e.target.value)} />
              </label>
              <label>Bathrooms
                <input type="number" min="0" value={form.bathrooms} onChange={(e) => setField('bathrooms', e.target.value)} />
              </label>
              <label>Max Guests
                <input type="number" min="1" value={form.max_guests} onChange={(e) => setField('max_guests', e.target.value)} />
              </label>
              <label>Nightly Rate (₹)
                <input type="number" min="0" step="any" value={form.nightly_rate} onChange={(e) => setField('nightly_rate', e.target.value)} />
              </label>
              <label>Area (sqft)
                <input type="number" min="0" value={form.area_sqft} onChange={(e) => setField('area_sqft', e.target.value)} />
              </label>
              <label>Status
                <select value={form.active ? 'active' : 'inactive'} onChange={(e) => setField('active', e.target.value === 'active')}>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              </label>
              <label className="span-2">Address
                <input value={form.address} onChange={(e) => setField('address', e.target.value)} />
              </label>
              <label className="span-2">Amenities
                <input value={form.amenities} onChange={(e) => setField('amenities', e.target.value)} placeholder="Pool; AC; WiFi; Kitchen" />
              </label>
            </div>
          )}

          {entity === 'Owners' && (
            <div className="form-grid">
              <label className="span-2">Owner Name *
                <input required value={form.name} onChange={(e) => setField('name', e.target.value)} />
              </label>
              <label>Email
                <input type="email" value={form.email} onChange={(e) => setField('email', e.target.value)} />
              </label>
              <label>Phone
                <input value={form.phone} onChange={(e) => setField('phone', e.target.value)} />
              </label>
              <label className="span-2">City
                <input value={form.city} onChange={(e) => setField('city', e.target.value)} />
              </label>
              <label className="span-2">Payout Terms
                <textarea rows="2" value={form.payout_terms} onChange={(e) => setField('payout_terms', e.target.value)} />
              </label>
            </div>
          )}

          {entity === 'Guests' && (
            <div className="form-grid">
              <label className="span-2">Guest Name *
                <input required value={form.name} onChange={(e) => setField('name', e.target.value)} />
              </label>
              <label>Email
                <input type="email" value={form.email} onChange={(e) => setField('email', e.target.value)} />
              </label>
              <label>Phone
                <input value={form.phone} onChange={(e) => setField('phone', e.target.value)} />
              </label>
            </div>
          )}

          {entity === 'Bookings' && (
            <div className="form-grid">
              <label>Reference (optional, auto-generated)
                <input value={form.reference} onChange={(e) => setField('reference', e.target.value)} placeholder="Auto (e.g. BK00101)" />
              </label>
              <label>Status
                <select value={form.status} onChange={(e) => setField('status', e.target.value)}>
                  {['confirmed', 'completed', 'pending', 'cancelled'].map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              </label>
              <label className="span-2">Property *
                <select required value={form.property_id} onChange={(e) => setField('property_id', e.target.value)}>
                  <option value="">Select property...</option>
                  {properties.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.city})</option>)}
                </select>
              </label>
              <label className="span-2">Guest *
                <select required value={form.guest_id} onChange={(e) => setField('guest_id', e.target.value)}>
                  <option value="">Select guest...</option>
                  {guests.map((g) => <option key={g.id} value={g.id}>{g.name}{g.phone ? ` · ${g.phone}` : ''}</option>)}
                </select>
              </label>
              <label>Check-in *
                <input type="date" required value={form.check_in} onChange={(e) => setField('check_in', e.target.value)} />
              </label>
              <label>Check-out *
                <input type="date" required value={form.check_out} onChange={(e) => setField('check_out', e.target.value)} />
              </label>
              <label>Guests
                <input type="number" min="1" value={form.guests} onChange={(e) => setField('guests', e.target.value)} />
              </label>
              <label>Commission %
                <input type="number" min="0" max="100" step="0.01" value={form.commission_pct} onChange={(e) => setField('commission_pct', e.target.value)} />
              </label>
              <label>Room Revenue (₹)
                <input type="number" min="0" step="any" value={form.room_revenue} onChange={(e) => setField('room_revenue', e.target.value)} />
              </label>
              <label>Add-ons (₹)
                <input type="number" min="0" step="any" value={form.addons} onChange={(e) => setField('addons', e.target.value)} />
              </label>
            </div>
          )}

          {entity === 'Agents' && (
            <div className="form-grid">
              <label className="span-2">Full Name *
                <input required value={form.name} onChange={(e) => setField('name', e.target.value)} />
              </label>
              <label>Email *
                <input type="email" required value={form.email} onChange={(e) => setField('email', e.target.value)} />
              </label>
              <label>Phone
                <input value={form.phone} onChange={(e) => setField('phone', e.target.value)} placeholder="+91 ..." />
              </label>
              <label>Password {record ? '(optional)' : '*'}
                <input
                  type="password"
                  required={!record}
                  minLength={6}
                  value={form.password}
                  placeholder={record ? 'Leave blank to keep existing' : 'Min 6 characters'}
                  onChange={(e) => setField('password', e.target.value)}
                />
              </label>
              <label>Status
                <select value={form.active ? 'active' : 'inactive'} onChange={(e) => setField('active', e.target.value === 'active')}>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              </label>
              <label>Role
                <select
                  value={form.role}
                  disabled={currentUser?.role === 'regional_manager'}
                  onChange={(e) => setField('role', e.target.value)}
                >
                  <option value="agent">Agent</option>
                  {currentUser?.role === 'admin' && <option value="regional_manager">Regional Manager</option>}
                  {currentUser?.role === 'admin' && <option value="admin">Admin</option>}
                </select>
              </label>
              <label>Region
                <input
                  value={form.region}
                  disabled={currentUser?.role === 'regional_manager'}
                  placeholder="West / North / South / East"
                  onChange={(e) => setField('region', e.target.value)}
                />
              </label>
            </div>
          )}

          {entity === 'Tasks' && (
            <div className="form-grid">
              <label className="span-2">Title *
                <input required value={form.title} onChange={(e) => setField('title', e.target.value)} />
              </label>
              <label>Category
                <input value={form.category} onChange={(e) => setField('category', e.target.value)} />
              </label>
              <label>Due Date
                <input type="date" value={form.due_date} onChange={(e) => setField('due_date', e.target.value)} />
              </label>
              <label>Status
                <select value={form.status} onChange={(e) => setField('status', e.target.value)}>
                  {['open', 'in progress', 'completed'].map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              </label>
              <label>Priority
                <select value={form.priority} onChange={(e) => setField('priority', e.target.value)}>
                  {['low', 'medium', 'high'].map((p) => (
                    <option key={p} value={p}>{p}</option>
                  ))}
                </select>
              </label>
              <label>Property
                <select value={form.property_id} onChange={(e) => setField('property_id', e.target.value)}>
                  <option value="">None</option>
                  {properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label>Assigned To
                <select
                  value={form.assigned_to}
                  onChange={(e) => setField('assigned_to', e.target.value)}
                  disabled={currentUser?.role === 'agent'}
                >
                  <option value="">Unassigned</option>
                  {currentUser?.role === 'agent'
                    ? <option value={currentUser.id}>{currentUser.name}</option>
                    : users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)
                  }
                </select>
              </label>
              <label className="span-2">Notes
                <textarea rows="3" value={form.notes} onChange={(e) => setField('notes', e.target.value)} />
              </label>
            </div>
          )}

          {err && <p className="error">{err}</p>}

          <div className="modal-actions">
            <button type="button" className="secondary" onClick={onClose} disabled={saving}>Cancel</button>
            <button type="submit" className="primary-inline" disabled={saving}>
              {saving ? 'Saving & Syncing...' : record ? 'Save Changes' : `Create ${singular}`}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
