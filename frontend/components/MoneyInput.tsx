"use client";
// O nhap tien VND: hien dau cham ngan cach hang nghin ngay khi go (50.000), gia tri tra ra la so nguyen.
// Giu vi tri con tro: dem so chu so dung truoc con tro roi dat lai sau khi dinh dang.
import { InputHTMLAttributes, useLayoutEffect, useRef } from "react";

const group = (digits: string) => digits.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
export const formatMoney = (n: number | null | undefined) => (n == null || Number.isNaN(n) ? "" : group(String(Math.trunc(n))));

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & {
  value: number | null | undefined;
  onValue: (n: number | null) => void;   // null khi o trong
};

export default function MoneyInput({ value, onValue, ...rest }: Props) {
  const ref = useRef<HTMLInputElement>(null);
  const caretDigits = useRef<number | null>(null);
  const text = formatMoney(value);

  useLayoutEffect(() => {
    const el = ref.current, want = caretDigits.current;
    if (!el || want == null || document.activeElement !== el) return;
    let pos = 0, seen = 0;
    while (pos < text.length && seen < want) { if (/\d/.test(text[pos])) seen++; pos++; }
    el.setSelectionRange(pos, pos);
    caretDigits.current = null;
  }, [text]);

  return (
    <input {...rest} ref={ref} type="text" inputMode="numeric" autoComplete="off" value={text}
      onChange={(e) => {
        const raw = e.target.value, caret = e.target.selectionStart ?? raw.length;
        caretDigits.current = raw.slice(0, caret).replace(/\D/g, "").length;
        const digits = raw.replace(/\D/g, "").replace(/^0+(?=\d)/, "").slice(0, 15);
        onValue(digits ? Number(digits) : null);
      }} />
  );
}
