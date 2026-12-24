"use client";
// Live calendar: every resource (columns) against every one-hour slot (rows).
// Picking several cells in ONE row makes a bundle: all of it is booked, or none.
import { useCallback, useEffect, useRef, useState } from "react";
import Shell from "@/components/Shell";
import { api, slotLabel, today } from "@/lib/api";

const HOURS = Array.from({ length: 10 }, (_, i) => 8 + i);
const REFRESH_MS = 10000;
const MAX_BUNDLE = 8; // the core's limit

function Calendar() {
  const [date, setDate] = useState(today());
  const [resources, setResources] = useState([]);
  const [slots, setSlots] = useState({ date: "", byCode: {} });
  const [picked, setPicked] = useState({ hour: null, codes: [] });
  const [message, setMessage] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);

  const load = useCallback(async () => {
    if (!date) return;
    const request = ++latest.current;
    try {
      const { data: list } = await api("/resources");
      const calendars = await Promise.all(
        list.map((r) => api(`/resources/${encodeURIComponent(r.code)}/calendar?date=${date}`)),
      );
      if (request !== latest.current) return; // a newer load has started
      const byCode = {};
      for (const { data } of calendars) byCode[data.resource] = data.slots;
      setResources(list);
      setSlots({ date, byCode });
      setLoadError("");
    } catch (e) {
      if (request === latest.current) setLoadError(e.message);
    }
  }, [date]);

  useEffect(() => {
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  function changeDate(value) {
    setDate(value);
    setPicked({ hour: null, codes: [] });
    setMessage(null);
  }

  function toggle(code, hour) {
    setMessage(null);
    setPicked((p) => {
      if (p.hour !== hour) return { hour, codes: [code] };
      const codes = p.codes.includes(code) ? p.codes.filter((c) => c !== code) : [...p.codes, code];
      return { hour: codes.length ? hour : null, codes: codes.slice(0, MAX_BUNDLE) };
    });
  }

  async function book() {
    setBusy(true);
    try {
      const { data } = await api("/bookings", {
        method: "POST",
        body: { resources: picked.codes, date, hour: picked.hour },
      });
      setMessage(
        data.status === "confirmed"
          ? { kind: "ok", text: `Confirmed: booking #${data.booking.id} (${data.booking.resources.join(" + ")}).` }
          : { kind: "wait", text: `Taken. You are on the waitlist, ticket #${data.ticket.id}. Nothing is held yet.` },
      );
      setPicked({ hour: null, codes: [] });
      await load();
    } catch (e) {
      setMessage({ kind: "bad", text: e.message });
    } finally {
      setBusy(false);
    }
  }

  const now = new Date();
  const isPast = (hour) => date < today() || (date === today() && hour <= now.getHours());
  const ready = slots.date === date;
  const anyTaken = picked.codes.some((c) => slots.byCode[c]?.find((s) => s.hour === picked.hour)?.status === "booked");

  return (
    <>
      <h1>Calendar</h1>
      <label>Date
        <input type="date" value={date} min={today()} onChange={(e) => changeDate(e.target.value)} />
      </label>
      <div className="bar">
        {picked.hour === null ? (
          <span>Pick one or more resources in the same time row. Green is free, red is taken, blue is yours.</span>
        ) : (
          <>
            <span><b>{picked.codes.join(" + ")}</b> at {slotLabel(picked.hour)}</span>
            <button onClick={book} disabled={busy}>{anyTaken ? "Join waitlist" : "Book"}</button>
          </>
        )}
      </div>
      {message && <p className={`msg ${message.kind}`} role="status">{message.text}</p>}
      {loadError && <p className="msg bad">{loadError}</p>}
      {!ready ? <p>Loading…</p> : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Time</th>
                {resources.map((r) => <th key={r.code} title={r.name}>{r.code}</th>)}
              </tr>
            </thead>
            <tbody>
              {HOURS.map((hour) => (
                <tr key={hour}>
                  <th>{slotLabel(hour)}</th>
                  {resources.map((r) => {
                    const slot = slots.byCode[r.code]?.find((s) => s.hour === hour);
                    const booked = slot?.status === "booked";
                    const chosen = picked.hour === hour && picked.codes.includes(r.code);
                    const label = chosen ? "Selected" : slot?.mine ? "Yours" : booked ? "Taken" : "Free";
                    return (
                      <td key={r.code} className="slot">
                        <button
                          className={chosen ? "picked" : slot?.mine ? "mine" : booked ? "booked" : ""}
                          aria-label={`${r.code} ${slotLabel(hour)} ${label}`}
                          aria-pressed={chosen}
                          disabled={isPast(hour) || slot?.mine}
                          onClick={() => toggle(r.code, hour)}
                        >
                          {label}
                        </button>
                      </td>
                    );
                  })}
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
  return <Shell><Calendar /></Shell>;
}
