// Every call to the backend goes through here.
const KEY = "campusbook.token";

export const getToken = () => (typeof window === "undefined" ? null : localStorage.getItem(KEY));
export const setToken = (t) => localStorage.setItem(KEY, t);
export const clearToken = () => localStorage.removeItem(KEY);

export async function api(path, { method = "GET", body } = {}) {
  const token = getToken();
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body) headers["Content-Type"] = "application/json";

  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  const data = await res.json().catch(() => null);
  if (res.ok) return { status: res.status, data };

  // An expired token sends the user back to the login page.
  if (res.status === 401 && token && path !== "/auth/login") {
    clearToken();
    window.location.assign("/login");
  }
  const detail = data?.detail;
  const message = Array.isArray(detail) // FastAPI validation errors
    ? detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join("; ")
    : detail || `request failed (${res.status})`;
  throw new Error(message);
}

// yyyy-mm-dd in the viewer's own time zone (toISOString would give the UTC day).
export function today() {
  const d = new Date();
  const two = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

export const slotLabel = (hour) => `${String(hour).padStart(2, "0")}:00`;
