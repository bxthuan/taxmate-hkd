"use client";
// Dang nhap / dang ky. Loi hien ngay trong form (gan o nhap) vi day la loi nhap lieu, khong dung toast.
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { homeFor, type Me } from "@/components/Session";
import { Spin } from "@/components/States";
import { api, auth } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("minhanh@example.com");
  const [password, setPassword] = useState("Demo@12345");
  const [tenHo, setTenHo] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(""); setBusy(true);
    try {
      const body = mode === "login" ? { email, password } : { email, password, ten_ho: tenHo };
      const { access_token } = await api<{ access_token: string }>(`/auth/${mode}`, { body });
      auth.set(access_token);
      const me = await api<Me>("/auth/me"); // chuyen huong theo vai tro
      router.replace(homeFor(me.role));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  const login = mode === "login";
  return (
    <div className="auth-wrap">
      <form className="card auth-card form" onSubmit={submit}>
        <div>
          <div className="logo"><span className="logo-mark"><i className="ph-bold ph-percent" /></span>TaxMate HKD</div>
          <h1 className="auth-title">{login ? "Đăng nhập" : "Tạo tài khoản hộ kinh doanh"}</h1>
          <p className="muted">Sổ sách và kê khai thuế cho hộ kinh doanh. Dữ liệu của hộ chỉ mình bạn xem được.</p>
        </div>
        <div><label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
        <div><label htmlFor="pw">Mật khẩu <span className="hint">· ít nhất 8 ký tự</span></label>
          <input id="pw" type="password" autoComplete={login ? "current-password" : "new-password"} value={password}
            onChange={(e) => setPassword(e.target.value)} required minLength={8} /></div>
        {!login && (
          <div><label htmlFor="ten">Tên hộ kinh doanh</label>
            <input id="ten" type="text" value={tenHo} onChange={(e) => setTenHo(e.target.value)} required /></div>
        )}
        {error && <div className="notice bad" role="alert"><i className="ph-duotone ph-warning-circle" />{error}</div>}
        <div className="auth-actions">
          <button className="btn-sm dark" type="submit" disabled={busy}>
            {busy ? <Spin /> : <i className={`ph ${login ? "ph-sign-in" : "ph-user-plus"}`} />}{login ? "Đăng nhập" : "Tạo tài khoản"}</button>
          <button className="btn-sm" type="button" disabled={busy} onClick={() => { setMode(login ? "register" : "login"); setError(""); }}>
            {login ? "Tạo tài khoản mới" : "Đã có tài khoản"}
          </button>
        </div>
      </form>
    </div>
  );
}
