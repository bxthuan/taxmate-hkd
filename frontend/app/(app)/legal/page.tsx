"use client";
// Kho van ban: chi can upload PDF. He thong tu nhan dien thong tin, OCR neu can, cat doan, embedding,
// tu danh gia truy xuat va tu nap vao kho neu dat nguong. Man hinh chi hien tien trinh.
import { type DragEvent, useCallback, useEffect, useRef, useState } from "react";
import { PageHead } from "@/components/Shell";
import { Empty, ErrorNote, Skeleton, Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import { API, api, auth, download, upload } from "@/lib/api";

type Step = { name: string; label: string; status: string; metrics?: Record<string, any>; progress?: { tong: number; da_embed?: number; da_hoi?: number }; error?: string; duration_s?: number };
type Upload = { id: string; so_hieu: string; ten: string; loai: string; ngay_ban_hanh: string | null; hieu_luc_tu: string | null;
  hieu_luc_den: string | null; file_name: string; trang_thai: string; report: { steps?: Step[]; warnings?: string[] } };
type Action = "publish" | "reprocess" | "delete";
type SysDoc = { id: string; so_hieu: string; ten: string; hieu_luc_tu: string; url: string; do_tin_cay: string; so_doan: number; sua_doi: string[] };

const STATUS: Record<string, [string, string]> = {
  dang_xu_ly: ["new", "Đang xử lý"], da_nap: ["ok", "Đã nạp vào kho"], can_xem_lai: ["warn", "Cần xem lại"], loi: ["bad", "Lỗi"],
};
const DONE: Record<Action, string> = { publish: "Đã nạp văn bản vào kho.", reprocess: "Đã bắt đầu xử lý lại văn bản.", delete: "Đã xóa văn bản." };

function stepPercent(s: Step): number {
  if (s.status === "done") return 100;
  if (s.status !== "running") return 0;
  const p = s.progress;
  if (!p?.tong) return 15;
  return Math.max(15, Math.round(((p.da_embed ?? p.da_hoi ?? 0) / p.tong) * 100));
}

function stepText(s: Step): string {
  if (s.status === "running" && s.progress?.tong) {
    if (s.progress.da_embed != null) return `${s.progress.da_embed}/${s.progress.tong} đoạn`;
    if (s.progress.da_hoi != null) return `${s.progress.da_hoi}/${s.progress.tong} câu`;
  }
  return s.status === "failed" ? "lỗi" : s.duration_s != null ? `${s.duration_s}s` : "";
}

/** Lay thong diep loi tu body problem+json (neu co). */
async function errorText(res: Response) {
  try { return (await res.json()).detail ?? `Lỗi ${res.status}`; } catch { return `Lỗi ${res.status}`; }
}

export default function LegalPage() {
  const toast = useToast();
  const [sys, setSys] = useState<SysDoc[]>([]);
  const [ups, setUps] = useState<Upload[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [text, setText] = useState<{ id: string; body: string } | null>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);                     // dang upload
  const [acting, setActing] = useState<string | null>(null);  // id van ban dang chay thao tac
  const input = useRef<HTMLInputElement>(null);

  // Tai danh sach; duoc goi lai moi 1,5 s khi con van ban dang xu ly.
  const load = useCallback(async () => {
    try {
      const r = await api<{ he_thong: SysDoc[]; upload: Upload[] }>("/legal-docs");
      setSys(r.he_thong); setUps(r.upload); setError("");
    } catch (e) { setError((e as Error).message); }
    finally { setLoaded(true); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const processing = ups.some((u) => u.trang_thai === "dang_xu_ly");
  useEffect(() => {
    if (!processing) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [processing, load]);

  async function send(files: File[]) {
    if (busy) return;
    setBusy(true);
    for (const f of files) {
      const form = new FormData();
      form.append("file", f);
      try { const d = await upload<Upload>("/legal-docs/uploads", form); setOpen(d.id); toast.ok(`Đã tải lên ${f.name}, đang xử lý.`); }
      catch (e) { toast.err(`${f.name}: ${(e as Error).message}`); }
    }
    setBusy(false);
    await load();
  }

  function onDrop(e: DragEvent) {
    e.preventDefault(); setOver(false);
    if (e.dataTransfer.files.length) send(Array.from(e.dataTransfer.files));
  }

  async function act(u: Upload, action: Action) {
    if (action === "delete" && !window.confirm(`Xóa văn bản ${u.so_hieu || u.file_name}? Các đoạn đã nạp vào kho cũng bị gỡ.`)) return;
    setActing(u.id);
    try {
      if (action === "delete") {
        // DELETE tra 204 (khong co JSON) nen goi fetch truc tiep, nhung van kiem tra ma loi thay vi bo qua.
        const res = await fetch(`${API}/legal-docs/uploads/${u.id}`, { method: "DELETE", headers: { Authorization: `Bearer ${auth.get()}` } });
        if (!res.ok) throw new Error(await errorText(res));
        if (open === u.id) setOpen(null);
      } else await api(`/legal-docs/uploads/${u.id}/${action}`, { method: "POST" });
      toast.ok(DONE[action]);
      await load();
    } catch (e) { toast.err(`Thao tác thất bại: ${(e as Error).message}`); }
    finally { setActing(null); }
  }

  async function showText(id: string) {
    try {
      const res = await fetch(`${API}/legal-docs/uploads/${id}/text`, { headers: { Authorization: `Bearer ${auth.get()}` } });
      if (res.status === 404) return setText({ id, body: "Chưa có văn bản trích xuất." });
      if (!res.ok) throw new Error(await errorText(res));
      setText({ id, body: await res.text() });
    } catch (e) { toast.err(`Không xem được văn bản: ${(e as Error).message}`); }
  }

  async function getPdf(u: Upload) {
    try { await download(`/legal-docs/uploads/${u.id}/file`, u.file_name); }
    catch (e) { toast.err(`Tải PDF thất bại: ${(e as Error).message}`); }
  }

  return (
    <>
      <PageHead title="Kho văn bản pháp luật"
        desc="Kéo thả file PDF vào đây. Hệ thống tự kiểm tra có cần OCR, nhận diện số hiệu và ngày hiệu lực, cắt theo Điều, embedding, tự đánh giá truy xuất và nạp vào kho nếu đạt." />

      <div className={`dropzone gap-b ${over ? "over" : ""} ${busy ? "busy" : ""}`} aria-disabled={busy}
        onClick={() => !busy && input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={onDrop}
        role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && !busy && input.current?.click()}>
        {busy ? <i className="ph ph-circle-notch spin" /> : <i className="ph-duotone ph-file-arrow-up" />}
        <b>{busy ? "Đang tải lên…" : "Kéo thả PDF hoặc bấm để chọn file"}</b>
        <span className="muted">PDF ≤ 30 MB · bản scan cũng được (tự OCR) · chọn được nhiều file</span>
        <input ref={input} type="file" accept="application/pdf" multiple hidden
          onChange={(e) => { const fs = e.target.files ? Array.from(e.target.files) : []; e.target.value = ""; if (fs.length) send(fs); }} />
      </div>
      {error && loaded && <div className="gap-b"><ErrorNote message={error} onRetry={load} /></div>}

      <div className="card gap-b">
        <div className="card-head"><h3><i className="ph-duotone ph-upload-simple" />Văn bản đã upload</h3>
          <div className="row">{processing && <span className="live">Đang xử lý</span>}{loaded && <span className="pill">{ups.length} văn bản</span>}</div></div>
        {!loaded && <Skeleton rows={3} height={18} />}
        {loaded && !error && ups.length === 0 && (
          <Empty icon="ph-file-pdf" title="Chưa có văn bản upload">Kéo thả PDF văn bản pháp luật vào ô phía trên.</Empty>)}
        {ups.map((u) => {
          const steps = u.report.steps ?? [];
          const ev = steps.find((s) => s.name === "evaluate")?.metrics;
          const [pill, label] = STATUS[u.trang_thai] ?? ["", u.trang_thai];
          return (
            <div className="doc-row" key={u.id}>
              <div className="doc-title">
                <div style={{ minWidth: 0 }}>
                  <p className="t">{u.so_hieu}</p>
                  <p className="muted small">{u.ten || u.file_name}
                    {u.hieu_luc_tu && <> · hiệu lực từ <span className="num">{u.hieu_luc_tu}</span></>}{u.loai && <> · {u.loai}</>}</p>
                </div>
                <div className="row">
                  <span className={`pill ${pill}`}>{label}</span>
                  {ev && <span className="pill">hit@5 {ev.hit_at_5} · MRR {ev.mrr}</span>}
                  <button className="btn-sm btn-xs" onClick={() => setOpen(open === u.id ? null : u.id)} aria-expanded={open === u.id}>
                    <i className={`ph ${open === u.id ? "ph-caret-up" : "ph-caret-down"}`} />Chi tiết</button>
                </div>
              </div>
              <div className="stepper">{steps.map((s) => (
                <div key={s.name} className={`st ${s.status}`} title={s.error ?? s.label}>
                  <div className="line"><i style={{ width: `${stepPercent(s)}%` }} /></div>
                  <span>{s.label}</span><span className="num">{stepText(s)}</span>
                </div>))}
              </div>
              {(u.report.warnings ?? []).map((w, i) => <div key={i} className="notice warn"><i className="ph-duotone ph-warning" />{w}</div>)}
              {open === u.id && <Detail u={u} busy={acting === u.id} onText={() => showText(u.id)} onPdf={() => getPdf(u)} onAct={(a) => act(u, a)} />}
              {text?.id === u.id && (
                <div className="stack"><div className="row"><b className="title">Văn bản trích xuất</b><span className="spacer" />
                  <button className="btn-sm btn-xs" onClick={() => setText(null)}><i className="ph ph-x" />Đóng</button></div>
                  <pre className="text-view">{text.body}</pre></div>
              )}
            </div>
          );
        })}
      </div>

      <div className="card">
        <div className="card-head"><h3><i className="ph-duotone ph-books" />Văn bản hệ thống</h3>{loaded && <span className="pill">{sys.length} văn bản</span>}</div>
        {!loaded ? <Skeleton rows={4} height={18} /> : sys.length === 0 ? (
          <Empty icon="ph-books" title="Chưa có văn bản hệ thống">Chạy script nạp dữ liệu ở backend để có bộ văn bản gốc.</Empty>
        ) : (
          <div className="tbl-wrap"><table className="tbl">
            <thead><tr><th>Văn bản</th><th>Hiệu lực từ</th><th>Sửa đổi bởi</th><th title="A: toàn văn gốc từ nguồn chính thức. B: toàn văn từ nguồn thứ ba, chưa đối chiếu bản chính thức.">Tin cậy <i className="ph ph-info" /></th><th className="r">Đoạn</th><th>Bản gốc</th></tr></thead>
            <tbody>{sys.map((d) => (
              <tr key={d.id}>
                <td><p className="t">{d.so_hieu}</p><p className="muted small">{d.ten}</p></td>
                <td className="num">{d.hieu_luc_tu}</td>
                <td>{d.sua_doi.join(", ") || "—"}</td>
                <td><span className={`pill ${d.do_tin_cay === "A" ? "ok" : "warn"}`} title={d.do_tin_cay === "A" ? "Toàn văn gốc từ nguồn chính thức" : "Toàn văn từ nguồn thứ ba, chưa đối chiếu bản chính thức"}>{d.do_tin_cay}</span></td>
                <td className="r num">{d.so_doan}</td>
                <td><a className="btn-sm btn-xs" href={d.url} target="_blank" rel="noreferrer"><i className="ph ph-arrow-square-out" />PDF</a></td>
              </tr>))}
            </tbody></table></div>
        )}
        <p className="muted small" style={{ marginTop: 8 }}><b>Tin cậy A</b>: có toàn văn gốc lấy từ nguồn chính thức (Công báo, cổng Chính phủ), trích dẫn nguyên văn được.
          {" "}<b>Tin cậy B</b>: toàn văn lấy từ nguồn thứ ba, chưa đối chiếu với bản chính thức; vẫn dùng được nhưng nên kiểm tra lại khi cần chính xác tuyệt đối.</p>
      </div>
      <AmendmentGraph version={ups.map((u) => u.trang_thai).join()} />
    </>
  );
}

function Detail({ u, busy, onText, onPdf, onAct }: { u: Upload; busy: boolean; onText: () => void; onPdf: () => void; onAct: (a: Action) => void }) {
  const steps = u.report.steps ?? [];
  const get = (n: string) => steps.find((s) => s.name === n)?.metrics ?? {};
  const det = get("detect"), ext = get("extract"), q = get("quality"), ch = get("chunk"), idx = get("index"), ev = get("evaluate");
  const failed = steps.find((s) => s.status === "failed");
  const metric = (lab: string, val: any) => <div className="metric" key={lab}><div className="lab">{lab}</div><div className="val">{val ?? "—"}</div></div>;
  return (
    <div className="stack">
      {failed && <div className="blocked"><b>Lỗi ở bước {failed.label}:</b> {failed.error}</div>}
      <div className="metrics">
        {metric("Số trang", det.so_trang)}
        {metric("Cách trích xuất", det.can_ocr == null ? null : det.can_ocr ? "OCR" : "Lớp chữ")}
        {metric("Số ký tự", ext.so_ky_tu?.toLocaleString("vi-VN"))}
        {metric("Chữ có dấu", q.ty_le_chu_co_dau)}
        {metric("Số Điều", q.so_dieu)}
        {metric("Số đoạn", ch.so_doan)}
        {metric("Đã embedding", idx.da_embed != null ? `${idx.da_embed}/${idx.tong}` : null)}
        {metric("hit@1 · hit@5 · MRR", ev.hit_at_1 != null ? `${ev.hit_at_1} · ${ev.hit_at_5} · ${ev.mrr}` : null)}
      </div>
      <Impact u={u} />
      {ev.cases?.length > 0 && (
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th>Câu hỏi tự sinh</th><th>Đoạn gốc</th><th className="r">Hạng tìm thấy</th></tr></thead>
          <tbody>{ev.cases.map((c: any, i: number) => (
            <tr key={i} className={c.hang === 1 ? "" : "warn-row"}><td>{c.cau_hoi}</td><td>{c.doan_goc}</td>
              <td className="r num">{c.hang ?? "không thấy"}</td></tr>))}
          </tbody></table></div>
      )}
      <div className="row">
        <button className="btn-sm btn-xs" onClick={onText}><i className="ph ph-text-aa" />Xem văn bản trích xuất</button>
        <button className="btn-sm btn-xs" onClick={onPdf}><i className="ph ph-download-simple" />PDF gốc</button>
        {u.trang_thai !== "dang_xu_ly" && <button className="btn-sm btn-xs" disabled={busy} onClick={() => onAct("reprocess")}><i className="ph ph-arrow-clockwise" />Chạy lại</button>}
        {u.trang_thai === "can_xem_lai" && <button className="btn-sm btn-xs dark" disabled={busy} onClick={() => onAct("publish")}><i className="ph ph-check" />Vẫn nạp vào kho</button>}
        <button className="btn-sm btn-xs danger" disabled={busy} onClick={() => onAct("delete")}>{busy ? <Spin /> : <i className="ph ph-trash" />}Xóa</button>
      </div>
    </div>
  );
}

/** Anh huong cua van ban moi: van ban bi sua, quy tac tinh thue khac hien hanh. */
function Impact({ u }: { u: Upload }) {
  const im = (u.report.steps ?? []).find((s) => s.name === "impact")?.metrics;
  if (!im || im.loi) return null;
  const rules: any[] = im.thay_doi_quy_tac ?? [];
  return (
    <div className="stack">
      <b className="title">Ảnh hưởng của văn bản</b>
      <p className="small">Sửa đổi, thay thế: {im.van_ban_bi_sua?.length
        ? im.van_ban_bi_sua.map((v: string) => <span key={v} className="chip">{v}</span>) : <span className="muted">không thấy văn bản nào</span>}</p>
      {rules.length > 0 && (<>
        <div className="notice warn"><i className="ph-duotone ph-calculator" />Phần tính thuế không tự đổi theo PDF. Đối chiếu bảng dưới và cập nhật <code>{im.file_quy_tac}</code> nếu đúng.</div>
        <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Quy tắc</th><th>Hệ thống đang dùng</th><th>Văn bản mới</th><th>Căn cứ</th></tr></thead>
          <tbody>{rules.map((r, i) => <tr key={i}><td className="t">{r.quy_tac}</td><td className="num">{r.gia_tri_hien_tai}</td>
            <td className="num"><b>{r.gia_tri_trong_van_ban}</b></td><td className="small">{r.can_cu}</td></tr>)}</tbody></table></div>
      </>)}
    </div>
  );
}

type Edge = { van_ban_bi_sua: string; dieu: number | null; van_ban_sua: string; dieu_sua: number | null; hieu_luc_tu: string; noi_dung: string; nguon: string };

/** Graph sua doi: Dieu nao cua van ban nao bi sua boi van ban nao, tu ngay nao. Dung luc truy xuat. */
function AmendmentGraph({ version }: { version: string }) {
  const [edges, setEdges] = useState<Edge[] | null>(null);
  useEffect(() => { api<Edge[]>("/legal-docs/amendments").then(setEdges).catch(() => setEdges([])); }, [version]);
  if (!edges) return null;
  const today = new Date().toISOString().slice(0, 10);
  const groups = new Map<string, Edge[]>();
  for (const e of edges) { const k = `${e.van_ban_bi_sua} → ${e.van_ban_sua}`; groups.set(k, [...(groups.get(k) ?? []), e]); }
  return (
    <div className="card">
      <div className="card-head"><h3><i className="ph-duotone ph-graph" />Quan hệ sửa đổi giữa các văn bản</h3>
        <span className="pill">{groups.size} quan hệ · {edges.length} Điều bị sửa</span></div>
      <p className="muted small">Mỗi dòng: văn bản nào sửa những Điều nào của văn bản nào, từ ngày nào. Khi trợ lý trích một Điều đã bị sửa
        (ví dụ NĐ 68 Điều 3, mức 500 triệu), hệ thống tự lấy kèm nội dung sửa đổi (NĐ 141: 01 tỷ) theo ngày được hỏi, nên không trích nhầm bản cũ.
        Danh sách tự cập nhật: lấy từ văn bản hệ thống và từ bước phân tích khi upload; xóa văn bản upload thì quan hệ của nó tự gỡ.</p>
      {edges.length === 0 ? <p className="muted">Chưa có quan hệ sửa đổi nào.</p> : (
        <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Văn bản bị sửa</th><th>Điều bị sửa</th><th>Sửa bởi</th><th>Hiệu lực từ</th><th>Nguồn</th></tr></thead>
          <tbody>{[...groups.entries()].map(([k, es]) => (
            <tr key={k} title={es[0].noi_dung}><td className="t">{es[0].van_ban_bi_sua}</td>
              <td className="num small">{es.some((e) => e.dieu == null) ? "cả văn bản" : es.map((e) => e.dieu).join(", ")}</td>
              <td>{es[0].van_ban_sua}{es[0].dieu_sua ? `, Điều ${es[0].dieu_sua}` : ""}</td>
              <td className="num">{es[0].hieu_luc_tu}{es[0].hieu_luc_tu > today && <span className="pill warn">sắp hiệu lực</span>}</td>
              <td><span className={`pill ${es[0].nguon === "upload" ? "new" : "mute"}`}>{es[0].nguon === "upload" ? "Tự nhận diện khi upload" : "Văn bản hệ thống"}</span></td>
            </tr>))}</tbody></table></div>)}
    </div>
  );
}
