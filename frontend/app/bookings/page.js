"use client";
// The user's confirmed bookings and waitlist tickets, with cancel / leave.
import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, slotLabel } from "@/lib/api";

function MyBookings() {
  const [bookings, setBookings] = useState(null);
  const [tickets, setTickets] = useState([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [b, t] = await Promise.all([api("/bookings"), api("/waitlist")]);
      setBookings(b.data);
      setTickets(t.data);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 10000);
    return () => clearInterval(timer);
  }, [load]);

  async function remove(path) {
    setError("");
    try {
      await api(path, { method: "DELETE" });
    } catch (e) {
      setError(e.message);
    }
    await load();
  }

  if (!bookings) return error ? <p className="msg bad">{error}</p> : <p>Loading…</p>;

  return (
    <>
      <h1>My bookings</h1>
      {error && <p className="msg bad">{error}</p>}
      {bookings.length === 0 ? <p>No active bookings.</p> : (
        <div className="scroll">
          <table data-testid="bookings">
            <thead><tr><th>#</th><th>Date</th><th>Time</th><th>Resources</th><th></th></tr></thead>
            <tbody>
              {bookings.map((b) => (
                <tr key={b.id}>
                  <td>{b.id}</td><td>{b.date}</td><td>{slotLabel(b.hour)}</td>
                  <td>{b.resources.join(" + ")}</td>
                  <td><button className="link" onClick={() => remove(`/bookings/${b.id}`)}>Cancel</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h2>Waitlist</h2>
      {tickets.length === 0 ? <p>No waitlist tickets.</p> : (
        <div className="scroll">
          <table data-testid="tickets">
            <thead><tr><th>Ticket</th><th>Date</th><th>Time</th><th>Resources</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {tickets.map((t) => (
                <tr key={t.id}>
                  <td>{t.id}</td><td>{t.date}</td><td>{slotLabel(t.hour)}</td>
                  <td>{t.resources.join(" + ")}</td>
                  <td>{t.status === "granted" ? `granted (booking #${t.booking_id})` : t.status}</td>
                  <td>
                    {t.status === "waiting" && (
                      <button className="link" onClick={() => remove(`/waitlist/${t.id}`)}>Leave</button>
                    )}
                  </td>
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
  return <Shell><MyBookings /></Shell>;
}
