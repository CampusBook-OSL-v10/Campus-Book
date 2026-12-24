"use client";
// Header plus login guard shared by every signed-in page.
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, clearToken, getToken } from "@/lib/api";

export default function Shell({ children, adminOnly = false }) {
  const router = useRouter();
  const path = usePathname();
  const [user, setUser] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    api("/auth/me").then(({ data }) => setUser(data)).catch((e) => setError(e.message));
  }, [router]);

  if (error) return <main><p className="msg bad">{error}</p></main>;
  if (!user) return <main><p>Loading…</p></main>;

  const link = (href, label) => (
    <Link href={href} className={path === href ? "active" : ""}>{label}</Link>
  );

  return (
    <>
      <header>
        <strong>CampusBook</strong>
        <nav>
          {link("/", "Calendar")}
          {link("/bookings", "My bookings")}
          {user.role === "admin" && link("/admin", "Admin")}
        </nav>
        <span className="who">{user.name} ({user.role})</span>
        <button className="plain" onClick={() => { clearToken(); router.replace("/login"); }}>
          Log out
        </button>
      </header>
      <main>
        {adminOnly && user.role !== "admin" ? <p className="msg bad">Admins only.</p> : children}
      </main>
    </>
  );
}
