"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, setToken } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [registering, setRegistering] = useState(false);
  const [form, setForm] = useState({ name: "", email: "", password: "", role: "student" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (registering) await api("/auth/register", { method: "POST", body: form });
      const { data } = await api("/auth/login", {
        method: "POST",
        body: { email: form.email, password: form.password },
      });
      setToken(data.access_token);
      router.replace("/");
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <main>
      <div className="card narrow">
        <h1>{registering ? "Create account" : "CampusBook log in"}</h1>
        <form className="stack" onSubmit={submit}>
          {registering && (
            <>
              <label>Name<input name="name" value={form.name} onChange={set("name")} required maxLength={100} /></label>
              <label>I am
                <select name="role" value={form.role} onChange={set("role")}>
                  <option value="student">Student</option>
                  <option value="staff">Staff</option>
                </select>
              </label>
            </>
          )}
          <label>Email<input name="email" type="email" value={form.email} onChange={set("email")} required /></label>
          <label>Password
            <input name="password" type="password" value={form.password} onChange={set("password")} required
              minLength={registering ? 8 : undefined} maxLength={128} />
          </label>
          {error && <p className="msg bad">{error}</p>}
          <button type="submit" disabled={busy}>{registering ? "Register" : "Log in"}</button>
        </form>
        <p>
          <button className="link" onClick={() => { setRegistering(!registering); setError(""); }}>
            {registering ? "I already have an account" : "Create an account"}
          </button>
        </p>
      </div>
    </main>
  );
}
