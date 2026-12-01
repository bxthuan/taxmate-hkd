"use client";
// Khung ung dung theo design system Dev Team Agents: sidebar co dinh + topbar sticky (blur) + page-wrapper.
// Man hinh <=991px: sidebar an, nut menu tren topbar mo sidebar (body.nav-open) kem lop phu de bam ra ngoai dong.
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { canVisit, homeFor, type Role, useSession } from "@/components/Session";
import { ErrorNote, Skeleton } from "@/components/States";
import { api, auth } from "@/lib/api";

type NavGroup = { title: string; items: { href: string; label: string; icon: string }[] };

// Menu theo vai tro: chu ho thay cac trang cua ho; admin chi thay khu quan tri (admin khong co ho kinh doanh).
const NAV: Record<Role, NavGroup[]> = {
  user: [
    { title: "Hộ kinh doanh", items: [
      { href: "/documents", label: "Chứng từ", icon: "ph-receipt" },
      { href: "/forms", label: "Tờ khai", icon: "ph-file-text" },
      { href: "/profile", label: "Hồ sơ hộ", icon: "ph-storefront" },
    ] },
  ],
  admin: [
    { title: "Quản trị", items: [
      { href: "/admin/households", label: "Quản lý hộ", icon: "ph-users-three" },
    ] },
    { title: "Tri thức", items: [
      { href: "/legal", label: "Kho văn bản", icon: "ph-books" },
      { href: "/admin/tax-rules", label: "Quy tắc thuế", icon: "ph-calculator" },
    ] },
  ],
};

export type Household = {
  ten_ho: string; mst_masked: string | null; nhom_nganh: string; dia_ban: string | null;
  ky_ke_khai: string; phuong_phap_tncn: string | null; nam_chon_phuong_phap: number | null;
};

const closeNav = () => document.body.classList.remove("nav-open");

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { me, error: sessionError, reload } = useSession();
  const [household, setHousehold] = useState<Household | null>(null);
  const [householdError, setHouseholdError] = useState(false);
  const [menu, setMenu] = useState(false);
  const [dark, setDark] = useState(false);
  const dd = useRef<HTMLDivElement>(null);
  const nav = me ? NAV[me.role] : [];
  const current = nav.flatMap((g) => g.items).find((i) => path.startsWith(i.href));
  const allowed = !!me && canVisit(me.role, path);

  useEffect(() => {
    if (!auth.get()) { router.replace("/login"); return; }
    setDark(document.documentElement.dataset.theme === "dark");
  }, [router]);

  // Chan trang khong dung vai tro: admin vao trang cua ho -> quan ly ho; chu ho vao khu quan tri -> chung tu.
  useEffect(() => {
    if (me && !canVisit(me.role, path)) router.replace(homeFor(me.role));
  }, [me, path, router]);

  // Chi chu ho moi co ho kinh doanh de hien o chan sidebar.
  useEffect(() => {
    if (me?.role === "user") api<Household>("/household").then(setHousehold).catch(() => setHouseholdError(true));
  }, [me?.role]);

  // Doi trang: dong menu mobile, dropdown va cuon len dau.
  useEffect(() => { closeNav(); setMenu(false); window.scrollTo(0, 0); }, [path]);

  // Esc dong menu; bam ra ngoai dong dropdown tai khoan.
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { closeNav(); setMenu(false); } };
    const out = (e: MouseEvent) => { if (dd.current && !dd.current.contains(e.target as Node)) setMenu(false); };
    window.addEventListener("keydown", esc);
    document.addEventListener("mousedown", out);
    return () => { window.removeEventListener("keydown", esc); document.removeEventListener("mousedown", out); };
  }, []);

  function toggleTheme() {
    const next = !dark;
    document.documentElement.dataset.theme = next ? "dark" : "light";
    setDark(next);
    try { localStorage.setItem("theme", next ? "dark" : "light"); } catch {}
  }

  const initials = (me?.role === "admin" ? "Quản trị" : household?.ten_ho ?? "TM").split(" ").map((w) => w[0]).slice(-2).join("").toUpperCase();

  return (
    <>
      <aside className="sidebar" aria-label="Điều hướng">
        <div className="sidebar-logo">
          <div className="logo"><span className="logo-mark"><i className="ph-bold ph-percent" /></span>TaxMate HKD</div>
          <button className="sidebar-close" onClick={closeNav} aria-label="Đóng menu"><i className="ph ph-x" /></button>
        </div>
        <nav className="sidebar-menu">
          {nav.map((g) => (
            <div key={g.title}>
              <p className="menu-title">{g.title}</p>
              <ul>{g.items.map((i) => (
                <li key={i.href}><Link href={i.href} className={path.startsWith(i.href) ? "active" : ""} onClick={closeNav}>
                  <i className={`ph-duotone ${i.icon}`} />{i.label}</Link></li>))}
              </ul>
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          {me?.role === "admin" ? <>
            <span className="title">Quản trị viên</span>
            <span className="muted">{me.email}</span>
          </> : household ? <>
            <span className="title">{household.ten_ho}</span>
            <span className="muted">{household.mst_masked ? `MST ${household.mst_masked}` : "Chưa có MST"}</span>
          </> : householdError ? <span className="muted">Không tải được hồ sơ hộ</span>
            : <><span className="skel" style={{ height: 12, width: "70%" }} /><span className="skel" style={{ height: 10, width: "45%" }} /></>}
        </div>
      </aside>
      {/* Lop phu chi hien khi menu mobile mo (xem .nav-backdrop trong globals.css) */}
      <div className="nav-backdrop" onClick={closeNav} aria-hidden="true" />

      <header className="navbar-header">
        <div className="topbar-left">
          <button className="toggle-btn mobile-btn" onClick={() => document.body.classList.add("nav-open")} aria-label="Mở menu">
            <i className="ph ph-list" />
          </button>
          <p className="crumb">{current?.label ?? "TaxMate"} <span>· Thuế hộ kinh doanh</span></p>
        </div>
        <div className="topbar-right">
          <button className="topbar-link" onClick={toggleTheme} aria-label="Đổi giao diện sáng/tối" title={dark ? "Giao diện sáng" : "Giao diện tối"}>
            <i className={`ph-duotone ${dark ? "ph-sun" : "ph-moon"}`} />
          </button>
          <div className="dd" ref={dd}>
            <button className="avatar" onClick={() => setMenu(!menu)} aria-label="Tài khoản" aria-expanded={menu}>{initials}</button>
            {menu && (
              <div className="dd-menu">
                {me?.role === "user" && <Link href="/profile"><i className="ph ph-storefront" />Hồ sơ hộ</Link>}
                <button className="item" onClick={() => { auth.clear(); router.replace("/login"); }}>
                  <i className="ph ph-sign-out" />Đăng xuất</button>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Chi render trang khi da biet vai tro va duoc phep, tranh trang goi API sai quyen (404/403) truoc khi chuyen huong. */}
      <div className="page-wrapper"><main>
        {sessionError ? <ErrorNote message={sessionError} onRetry={reload} />
          : allowed ? children
          : <div className="card"><Skeleton rows={4} height={18} /></div>}
      </main></div>
    </>
  );
}

export function PageHead({ title, desc, actions }: { title: string; desc?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1>{desc && <p>{desc}</p>}</div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}
