// Lop truy cap API: gom token, xu ly loi problem+json, doc luong SSE.
export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const auth = {
  get: () => (typeof window === "undefined" ? null : localStorage.getItem("token")),
  set: (t: string) => localStorage.setItem("token", t),
  clear: () => localStorage.removeItem("token"),
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function headers(json = true): HeadersInit {
  const h: Record<string, string> = {};
  if (json) h["Content-Type"] = "application/json";
  const t = auth.get();
  if (t) h.Authorization = `Bearer ${t}`;
  return h;
}

async function check(res: Response): Promise<Response> {
  if (res.ok) return res;
  if (res.status === 401 && typeof window !== "undefined") {
    auth.clear();
    window.location.href = "/login";
  }
  let detail = `Lỗi ${res.status}`;
  try {
    detail = (await res.json()).detail ?? detail;
  } catch {}
  throw new ApiError(res.status, detail);
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    method: init.method ?? (init.body ? "POST" : "GET"),
    headers: headers(),
    body: init.body ? JSON.stringify(init.body) : undefined,
  });
  await check(res);
  return res.status === 204 ? (undefined as T) : res.json(); // 204 No Content (vd. DELETE) khong co body

}

export async function upload<T>(path: string, form: FormData): Promise<T> {
  const res = await fetch(`${API}${path}`, { method: "POST", headers: headers(false), body: form });
  return (await check(res)).json();
}

/** Tai file can dang nhap (the img/iframe khong tu gui token) -> object URL; nho URL.revokeObjectURL khi bo. */
export async function blobUrl(path: string): Promise<{ url: string; type: string }> {
  const res = await check(await fetch(`${API}${path}`, { headers: headers(false) }));
  const blob = await res.blob();
  return { url: URL.createObjectURL(blob), type: blob.type };
}

export async function download(path: string, filename: string) {
  const res = await check(await fetch(`${API}${path}`, { headers: headers(false) }));
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

export type SseEvent = { event: string; data: any };

// Dung fetch + ReadableStream (khong dung EventSource) de gui duoc POST va header JWT.
/** SSE: `signal` de nguoi dung bam Dung (huy fetch -> server thay client ngat ket noi, huy luot chay). */
export async function stream(path: string, body: unknown, onEvent: (e: SseEvent) => void, signal?: AbortSignal) {
  const res = await check(await fetch(`${API}${path}`, { method: "POST", headers: headers(), body: JSON.stringify(body), signal }));
  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const raw = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const event = raw.match(/^event: (.*)$/m)?.[1] ?? "message";
      const data = raw.match(/^data: (.*)$/m)?.[1];
      if (data) onEvent({ event, data: JSON.parse(data) });
    }
  }
}

export const vnd = (n: number | null | undefined) =>
  n == null ? "—" : new Intl.NumberFormat("vi-VN").format(n) + " ₫";
