"use client";
// Phien dang nhap: goi /auth/me mot lan cho ca khu vuc ung dung, de Shell va cac trang biet vai tro (admin | user).
// Provider nam trong layout (app) nen khi dang xuat sang /login no bi go bo, lan dang nhap sau se tai lai tu dau.
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, auth } from "@/lib/api";

export type Role = "admin" | "user";
export type Me = { email: string; role: Role; has_household: boolean };
type Session = { me: Me | null; error: string; reload: () => void };

const Ctx = createContext<Session>({ me: null, error: "", reload: () => {} });

/** Trang chu theo vai tro: admin vao quan ly ho, chu ho vao chung tu. */
export const homeFor = (role: Role) => (role === "admin" ? "/admin/households" : "/documents");

const under = (path: string, prefix: string) => path === prefix || path.startsWith(`${prefix}/`);

/** Admin chi dung khu quan tri + Kho van ban; chu ho dung moi trang con lai. */
export function canVisit(role: Role, path: string): boolean {
  const adminArea = under(path, "/admin") || under(path, "/legal");
  return role === "admin" ? adminArea : !adminArea;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");

  const reload = useCallback(() => {
    if (!auth.get()) return; // Shell tu chuyen ve /login
    setError("");
    api<Me>("/auth/me").then(setMe).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(() => { reload(); }, [reload]);

  return <Ctx.Provider value={{ me, error, reload }}>{children}</Ctx.Provider>;
}

export const useSession = () => useContext(Ctx);
