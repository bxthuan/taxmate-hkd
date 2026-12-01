"use client";
// Chi tiet mot dong da luu: chung tu (anh / PDF) di theo dong, sua thong tin, trang thai duoc tru (NĐ 68/2026 Dieu 6).
import { useEffect, useState } from "react";
import { api, upload, vnd } from "@/lib/api";
import { Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import MoneyInput from "@/components/MoneyInput";
import { ReceiptViewer } from "@/components/ReceiptViewer";

export type Loai = "doanh_thu" | "chi_phi";
export type Saved = {
  id: string; ngay: string; mo_ta: string; so_tien: number; nguon?: string; receipt_id: string | null;
  loai_chung_tu?: string; hinh_thuc_thanh_toan?: string | null; so_hoa_don?: string | null; nguoi_ban?: string | null;
  mst_nguoi_ban?: string | null; hop_le?: boolean; ly_do_khong_tru?: string | null; canh_bao?: string | null; can_cu?: string | null;
};
export const CHUNG_TU: Record<string, string> = { hoa_don: "Hóa đơn", hop_dong: "Hợp đồng", khong_co: "Không có" };
export const THANH_TOAN: Record<string, string> = { tien_mat: "Tiền mặt", chuyen_khoan: "Chuyển khoản", the: "Thẻ", vi_dien_tu: "Ví điện tử" };

export function Verdict({ r }: { r: Saved }) {
  if (r.hop_le === false) return <span className="pill bad wrap" title={r.ly_do_khong_tru ?? ""}><i className="ph ph-x-circle" />Không được trừ</span>;
  if (r.canh_bao) return <span className="pill warn wrap" title={r.canh_bao}><i className="ph ph-warning" />Cần bổ sung</span>;
  return <span className="pill ok"><i className="ph ph-check" />Được trừ</span>;
}

type Props = { loai: Loai; row: Saved; onClose: () => void; onChanged: () => Promise<void> | void };

export default function EntryDrawer({ loai, row, onClose, onChanged }: Props) {
  const toast = useToast();
  const [f, setF] = useState<Saved>(row);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => { setF(row); }, [row]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const set = (k: keyof Saved, v: string | number | null) => setF((p) => ({ ...p, [k]: v }));
  const dirty = JSON.stringify(f) !== JSON.stringify(row);

  async function run(what: string, fn: () => Promise<unknown>, done: string, fail: string) {
    setBusy(what);
    try { await fn(); toast.ok(done); await onChanged(); }
    catch (e) { toast.err(`${fail}: ${(e as Error).message}`); }
    finally { setBusy(null); }
  }

  function save() {
    if (!f.so_tien || f.so_tien <= 0) return toast.err("Số tiền phải lớn hơn 0.");
    const mst = (f.mst_nguoi_ban ?? "").trim();
    if (mst && !/^\d{10}(-\d{3})?$/.test(mst)) return toast.err("Mã số thuế người bán gồm 10 chữ số, hoặc 10 số + '-' + 3 số.");
    const body: Record<string, unknown> = { ngay: f.ngay, so_tien: f.so_tien, mo_ta: f.mo_ta };
    if (loai === "chi_phi") Object.assign(body, {
      loai_chung_tu: f.loai_chung_tu, hinh_thuc_thanh_toan: f.hinh_thuc_thanh_toan || null,
      so_hoa_don: (f.so_hoa_don ?? "").trim() || null, nguoi_ban: (f.nguoi_ban ?? "").trim() || null, mst_nguoi_ban: mst || null,
    });
    run("save", () => api(`/ledger/${loai}/${row.id}`, { method: "PATCH", body }), "Đã lưu thay đổi.", "Chưa lưu được");
  }

  function attach(file: File) {
    const form = new FormData(); form.append("file", file);
    run("attach", () => upload(`/ledger/${loai}/${row.id}/receipt`, form),
      row.receipt_id ? "Đã thay file chứng từ." : "Đã đính kèm chứng từ.", "Đính kèm thất bại");
  }

  function unlink() {
    if (!window.confirm("Gỡ file chứng từ khỏi dòng này? Nếu không còn dòng nào dùng file, file sẽ bị xóa.")) return;
    run("unlink", () => api(`/ledger/${loai}/${row.id}`, { method: "PATCH", body: { receipt_id: null } }), "Đã gỡ file chứng từ.", "Gỡ file thất bại");
  }

  async function remove() {
    if (!window.confirm("Xóa dòng này khỏi sổ? File chứng từ của dòng cũng bị xóa nếu không dòng nào khác dùng chung.")) return;
    setBusy("delete");
    try { await api(`/ledger/${loai}/${row.id}`, { method: "DELETE" }); toast.ok("Đã xóa dòng khỏi sổ."); await onChanged(); onClose(); }
    catch (e) { toast.err(`Xóa thất bại: ${(e as Error).message}`); setBusy(null); }
  }

  return (
    <>
      <div className="drawer-back" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Chi tiết dòng sổ">
        <div className="drawer-head">
          <h3>{loai === "doanh_thu" ? "Doanh thu" : "Chi phí"} · {row.ngay.split("-").reverse().join("/")} · {vnd(row.so_tien)}</h3>
          <button className="btn-sm" onClick={onClose} aria-label="Đóng"><i className="ph ph-x" /></button>
        </div>
        <div className="drawer-body">
          {loai === "chi_phi" && (
            <div className={`verdict ${row.hop_le === false ? "bad" : row.canh_bao ? "warn" : "ok"}`}>
              <b>{row.hop_le === false ? "Không được trừ khi tính thuế theo thu nhập" : row.canh_bao ? "Được trừ, nhưng cần bổ sung thông tin" : "Được trừ khi tính thuế theo thu nhập"}</b>
              {row.ly_do_khong_tru && <span>{row.ly_do_khong_tru}.</span>}
              {row.canh_bao && <span>{row.canh_bao}.</span>}
              {!row.ly_do_khong_tru && !row.canh_bao && <span className="muted">Có {CHUNG_TU[row.loai_chung_tu ?? ""]?.toLowerCase()}{row.hinh_thuc_thanh_toan ? `, trả bằng ${THANH_TOAN[row.hinh_thuc_thanh_toan].toLowerCase()}` : ""}.</span>}
              <span className="muted small">Căn cứ: {row.can_cu ?? "NĐ 68/2026 Điều 6"}. Điều kiện &quot;liên quan đến hoạt động kinh doanh&quot; do chủ hộ tự chịu trách nhiệm.</span>
            </div>
          )}

          <div>
            <b className="title" style={{ display: "block", marginBottom: 8 }}>Chứng từ của dòng này</b>
            {row.receipt_id ? <ReceiptViewer id={row.receipt_id} />
              : <div className="receipt-view"><span className="muted small"><i className="ph ph-paperclip" /> Chưa đính kèm ảnh / file chứng từ.</span></div>}
            <div className="actions" style={{ marginTop: 8 }}>
              <label className={`btn-sm ${busy ? "is-disabled" : ""}`} aria-disabled={!!busy}>
                {busy === "attach" ? <Spin /> : <i className="ph ph-upload-simple" />}{row.receipt_id ? "Thay file" : "Đính kèm ảnh / PDF"}
                <input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" hidden disabled={!!busy}
                  onChange={(e) => { const x = e.target.files?.[0]; e.target.value = ""; if (x) attach(x); }} /></label>
              {row.receipt_id && <button className="btn-sm" disabled={!!busy} onClick={unlink}>{busy === "unlink" ? <Spin /> : <i className="ph ph-link-break" />}Gỡ file</button>}
              <span className="muted small">Ảnh JPG/PNG/WEBP hoặc PDF hóa đơn điện tử, tối đa 10 MB. Chỉ tài khoản của hộ xem được.</span>
            </div>
          </div>

          <div className="form">
            <div className="row2">
              <div><label htmlFor="d-ngay">Ngày</label><input id="d-ngay" type="date" value={f.ngay} onChange={(e) => set("ngay", e.target.value)} /></div>
              <div><label htmlFor="d-tien">Số tiền (₫)</label><MoneyInput id="d-tien" value={f.so_tien || null} onValue={(n) => set("so_tien", n ?? 0)} /></div>
            </div>
            <div><label htmlFor="d-mota">Nội dung</label><input id="d-mota" type="text" maxLength={255} value={f.mo_ta} onChange={(e) => set("mo_ta", e.target.value)} /></div>
            {loai === "chi_phi" && <>
              <div className="row2">
                <div><label htmlFor="d-ct">Loại chứng từ</label>
                  <select id="d-ct" value={f.loai_chung_tu} onChange={(e) => set("loai_chung_tu", e.target.value)}>
                    {Object.entries(CHUNG_TU).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
                <div><label htmlFor="d-tt">Cách thanh toán</label>
                  <select id="d-tt" value={f.hinh_thuc_thanh_toan ?? ""} onChange={(e) => set("hinh_thuc_thanh_toan", e.target.value || null)}>
                    <option value="">Chưa ghi</option>
                    {Object.entries(THANH_TOAN).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
              </div>
              <div className="row2">
                <div><label htmlFor="d-shd">Số hóa đơn <span className="hint">(kèm ký hiệu nếu có)</span></label>
                  <input id="d-shd" type="text" maxLength={50} value={f.so_hoa_don ?? ""} onChange={(e) => set("so_hoa_don", e.target.value)} /></div>
                <div><label htmlFor="d-mst">MST người bán</label>
                  <input id="d-mst" type="text" maxLength={14} placeholder="10 hoặc 13 số" value={f.mst_nguoi_ban ?? ""} onChange={(e) => set("mst_nguoi_ban", e.target.value)} /></div>
              </div>
              <div><label htmlFor="d-nb">Người bán</label><input id="d-nb" type="text" maxLength={255} value={f.nguoi_ban ?? ""} onChange={(e) => set("nguoi_ban", e.target.value)} /></div>
            </>}
            <span className="muted small">Nguồn: {row.nguon === "ocr" ? "đọc từ ảnh" : "nhập tay"}.</span>
          </div>
        </div>
        <div className="drawer-foot">
          <button className="btn-sm danger" onClick={remove} disabled={!!busy}>{busy === "delete" ? <Spin /> : <i className="ph ph-trash" />}Xóa dòng</button>
          <span className="spacer" />
          <button className="btn-sm" onClick={onClose} disabled={!!busy}>Đóng</button>
          <button className="btn-sm dark" onClick={save} disabled={!!busy || !dirty}>{busy === "save" ? <Spin /> : <i className="ph ph-floppy-disk" />}Lưu thay đổi</button>
        </div>
      </aside>
    </>
  );
}
