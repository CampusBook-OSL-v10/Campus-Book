"use client";
// Admin: counters, add a resource, see and cancel everyone's bookings.
import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, slotLabel } from "@/lib/api";

const EMPTY = { code: "", name: "", kind: "lab" };

function Admin() {
  const [stats, setStats] = useState(null);
  const [bookings, setBookings] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [message, setMessage] = useState(null);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  const load = useCallback(async () => {
    try {
      const [b, s] = await Promise.all([api("/bookings?all=true"), api("/admin/stats")]);
      setBookings(b.data);
      setStats(s.data);
    } catch (e) {
      setMessage({ kind: "bad", text: e.message });
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function add(e) {
    e.preventDefault();
    try {
      await api("/resources", { method: "POST", body: form });
      setMessage({ kind: "ok", text: `Added ${form.code}.` });
      setForm(EMPTY);
      await load();
    } catch (err) {
      setMessage({ kind: "bad", text: err.message });
    }
  }

  async function cancel(id) {
    try {
      await api(`/bookings/${id}`, { method: "DELETE" });
      setMessage({ kind: "ok", text: `Cancelled booking #${id}.` });
    } catch (err) {
      setMessage({ kind: "bad", text: err.message });
    }
    await load();
  }

  return (
    <>
      <h1>Admin</h1>
      {message && <p className={`msg ${message.kind}`} role="status">{message.text}</p>}
      {stats && (
        <div className="stats">
          {Object.entries(stats.database).map(([k, v]) => (
            <div key={k}>{k.replaceAll("_", " ")}<b>{v}</b></div>
          ))}
          <div>core double bookings<b>{stats.core.double_bookings}</b></div>
          <div>core locks<b>{stats.core.locks}</b></div>
        </div>
      )}
      <h2>Add resource</h2>
      <form className="row" onSubmit={add}>
        <label>Code<input name="code" value={form.code} onChange={set("code")} required maxLength={32}
          pattern="[A-Za-z0-9_\-]{1,32}" placeholder="LAB3" /></label>
        <label>Name<input name="name" value={form.name} onChange={set("name")} required maxLength={100} /></label>
        <label>Kind
          <select name="kind" value={form.kind} onChange={set("kind")}>
            <option value="lab">Lab</option>
            <option value="projector">Projector</option>
            <option value="laptop">Laptop</option>
            <option value="other">Other</option>
          </select>
        </label>
        <button type="submit">Add</button>
      </form>
      <h2>All active bookings</h2>
      {bookings.length === 0 ? <p>None.</p> : (
        <div className="scroll">
          <table data-testid="all-bookings">
            <thead><tr><th>#</th><th>User id</th><th>Date</th><th>Time</th><th>Resources</th><th></th></tr></thead>
            <tbody>
              {bookings.map((b) => (
                <tr key={b.id}>
                  <td>{b.id}</td><td>{b.user_id}</td><td>{b.date}</td><td>{slotLabel(b.hour)}</td>
                  <td>{b.resources.join(" + ")}</td>
                  <td><button className="link" onClick={() => cancel(b.id)}>Cancel</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export default function Page() {
  return <Shell adminOnly><Admin /></Shell>;
}
