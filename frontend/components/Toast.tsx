"use client";
// He thong thong bao nho (toast): goi useToast().ok("...") / .err("...") tu bat ky trang nao.
// Moi toast tu dong an sau vai giay; loi giu lau hon de nguoi dung kip doc.
import { createContext, type ReactNode, useCallback, useContext, useMemo, useState } from "react";

type Kind = "ok" | "err" | "info";
type Item = { id: number; kind: Kind; text: string };
export type Toaster = { ok: (t: string) => void; err: (t: string) => void; info: (t: string) => void };

const ICON: Record<Kind, string> = { ok: "ph-check-circle", err: "ph-warning-circle", info: "ph-info" };
const noop = () => {};
const Ctx = createContext<Toaster>({ ok: noop, err: noop, info: noop });
let seq = 0;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Item[]>([]);
  const close = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), []);

  const push = useCallback((kind: Kind, text: string) => {
    const id = ++seq;
    setItems((xs) => [...xs.slice(-2), { id, kind, text }]); // toi da 3 toast cung luc
    setTimeout(() => close(id), kind === "err" ? 6000 : 3500);
  }, [close]);

  const api = useMemo<Toaster>(() => ({
    ok: (t) => push("ok", t), err: (t) => push("err", t), info: (t) => push("info", t),
  }), [push]);

  return (
    <Ctx.Provider value={api}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((x) => (
          <div key={x.id} className={`toast-item ${x.kind}`}>
            <i className={`ph-fill ${ICON[x.kind]}`} />
            <span>{x.text}</span>
            <button onClick={() => close(x.id)} aria-label="Đóng thông báo"><i className="ph ph-x" /></button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}

export const useToast = () => useContext(Ctx);
