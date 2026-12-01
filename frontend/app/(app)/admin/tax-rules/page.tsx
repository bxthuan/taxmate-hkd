"use client";
// Admin: quy tac tinh thue (nguong, thue suat, ty le theo nganh). Sua bo dang co hoac them bo moi co ngay hieu luc;
// moi lan luu phai ghi ly do, he thong kiem tra hop le, sao luu ban cu va ap dung ngay cho tool tinh thue.
import { useCallback, useEffect, useState } from "react";
import { PageHead } from "@/components/Shell";
import { ErrorNote, Skeleton, Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import MoneyInput from "@/components/MoneyInput";
import { api, vnd } from "@/lib/api";

type Tier = { den: number | null; ty_le: number };
type RuleSet = { id: string; ten: string; hieu_luc_tu: string; hieu_luc_den: string | null; nguong_mien_thue: number;
  nguong_bat_buoc_thu_nhap: number; nguong_thanh_toan_khong_tien_mat?: number; bac_thue_suat_thu_nhap: Tier[]; nhom_nganh: Record<string, { ten: string; gtgt: number; tncn: number }>;
  can_cu: Record<string, { van_ban: string; do_tin_cay: string }> };
type Log = { luc: string; boi: string; hanh_dong: string; bo_quy_tac: string; ly_do: string };
type View = { bo_quy_tac: RuleSet[]; lich_su: Log[]; file: string };
type Suggestion = { van_ban: string; quy_tac: string; gia_tri_hien_tai: string; gia_tri_trong_van_ban: string; can_cu: string };

const pct = (x: number) => +(x * 100).toFixed(4);
const clone = (r: RuleSet): RuleSet => JSON.parse(JSON.stringify(r));

export default function TaxRulesPage() {
  const toast = useToast();
  const [data, setData] = useState<View | null>(null);
  const [error, setError] = useState("");
  const [sel, setSel] = useState<string>("");
  const [draft, setDraft] = useState<RuleSet | null>(null);
  const [isNew, setIsNew] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [sugg, setSugg] = useState<Suggestion[]>([]);

  const load = useCallback(() => {
    setError("");
    api<View>("/admin/tax-rules").then((v) => {
      setData(v);
      const last = v.bo_quy_tac[v.bo_quy_tac.length - 1];
      setSel((s) => s || last?.id || "");
    }).catch((e: Error) => setError(e.message));
    // De xuat tu buoc "Phan tich anh huong" cua cac van ban upload
    api<{ upload: { so_hieu: string; report: { steps?: { name: string; metrics?: { thay_doi_quy_tac?: Omit<Suggestion, "van_ban">[] } }[] } }[] }>("/legal-docs")
      .then((r) => setSugg(r.upload.flatMap((u) => (u.report.steps ?? []).find((s) => s.name === "impact")?.metrics?.thay_doi_quy_tac
        ?.map((x) => ({ ...x, van_ban: u.so_hieu })) ?? []))).catch(() => setSugg([]));
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const r = data?.bo_quy_tac.find((x) => x.id === sel);
    if (r) { setDraft(clone(r)); setIsNew(false); setReason(""); }
  }, [sel, data]);

  function startNew() {
    if (!draft) return;
    const d = clone(draft);
    d.id = `hkd-${new Date().toISOString().slice(0, 10)}`; d.ten = `${draft.ten} (bản mới)`; d.hieu_luc_tu = ""; d.hieu_luc_den = null;
    setDraft(d); setIsNew(true); setReason("");
  }

  async function save() {
    if (!draft) return;
    setBusy(true);
    try {
      const body = { bo_quy_tac: draft, ly_do: reason };
      const v = isNew ? await api<View>("/admin/tax-rules", { body }) : await api<View>(`/admin/tax-rules/${encodeURIComponent(draft.id)}`, { method: "PUT", body });
      setData(v); setSel(draft.id); setIsNew(false); setReason("");
      toast.ok("Đã lưu quy tắc thuế. Tool tính thuế áp dụng ngay.");
    } catch (e) { toast.err(`Lưu thất bại: ${(e as Error).message}`); } finally { setBusy(false); }
  }

  if (error) return <ErrorNote message={error} onRetry={load} />;
  if (!data || !draft) return <div className="card"><Skeleton rows={8} height={20} /></div>;
  const upd = (f: (d: RuleSet) => void) => setDraft((d) => { if (!d) return d; const n = clone(d); f(n); return n; });

  return (
    <>
      <PageHead title="Quy tắc tính thuế"
        desc={<>Ngưỡng, thuế suất và tỷ lệ theo ngành mà tool tính thuế dùng. Upload PDF <b>không</b> tự đổi phần này: đối chiếu văn bản rồi sửa ở đây. Mỗi lần lưu được kiểm tra hợp lệ và sao lưu bản cũ.</>} />

      {sugg.length > 0 && (
        <div className="card">
          <div className="card-head"><h3><i className="ph-duotone ph-lightbulb" />Văn bản mới quy định khác quy tắc hiện hành</h3><span className="pill warn">{sugg.length}</span></div>
          <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Văn bản</th><th>Quy tắc</th><th>Đang dùng</th><th>Văn bản mới</th><th>Căn cứ</th></tr></thead>
            <tbody>{sugg.map((s, i) => <tr key={i}><td className="t">{s.van_ban}</td><td>{s.quy_tac}</td><td className="num">{s.gia_tri_hien_tai}</td>
              <td className="num"><b>{s.gia_tri_trong_van_ban}</b></td><td className="small">{s.can_cu}</td></tr>)}</tbody></table></div>
          <p className="muted small">Thay đổi có hiệu lực từ một ngày mới: bấm "Tạo bộ mới từ bộ này", nhập ngày hiệu lực và giá trị mới. Kỳ tính thuế trước ngày đó vẫn dùng bộ cũ.</p>
        </div>)}

      <div className="card">
        <div className="card-head"><h3><i className="ph-duotone ph-calculator" />Bộ quy tắc</h3>
          <div className="row">
            <select value={isNew ? "" : sel} onChange={(e) => setSel(e.target.value)} aria-label="Chọn bộ quy tắc" disabled={isNew}>
              {isNew && <option value="">(bộ mới chưa lưu)</option>}
              {data.bo_quy_tac.map((r) => <option key={r.id} value={r.id}>{r.id} · hiệu lực từ {r.hieu_luc_tu}</option>)}
            </select>
            {!isNew ? <button className="btn-sm" onClick={startNew}><i className="ph ph-copy" />Tạo bộ mới từ bộ này</button>
              : <button className="btn-sm" onClick={() => { const r = data.bo_quy_tac.find((x) => x.id === sel); if (r) { setDraft(clone(r)); setIsNew(false); } }}>Hủy bộ mới</button>}
          </div>
        </div>
        <form className="form" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <div className="row2">
            <div><label htmlFor="rid">Mã bộ quy tắc</label><input id="rid" type="text" value={draft.id} disabled={!isNew} onChange={(e) => upd((d) => { d.id = e.target.value; })} /></div>
            <div><label htmlFor="rten">Tên</label><input id="rten" type="text" value={draft.ten} onChange={(e) => upd((d) => { d.ten = e.target.value; })} /></div>
          </div>
          <div className="row2">
            <div><label htmlFor="rtu">Hiệu lực từ</label><input id="rtu" type="date" required value={draft.hieu_luc_tu} onChange={(e) => upd((d) => { d.hieu_luc_tu = e.target.value; })} /></div>
            <div><label htmlFor="rden">Hiệu lực đến <span className="hint">· để trống nếu chưa có ngày hết</span></label>
              <input id="rden" type="date" value={draft.hieu_luc_den ?? ""} onChange={(e) => upd((d) => { d.hieu_luc_den = e.target.value || null; })} /></div>
          </div>
          <div className="row2">
            <div><label htmlFor="ng1">Ngưỡng doanh thu không phải nộp thuế (đ/năm)</label>
              <MoneyInput id="ng1" value={draft.nguong_mien_thue} onValue={(n) => upd((d) => { d.nguong_mien_thue = n ?? 0; })} /></div>
            <div><label htmlFor="ng2">Ngưỡng bắt buộc tính theo thu nhập (đ/năm)</label>
              <MoneyInput id="ng2" value={draft.nguong_bat_buoc_thu_nhap} onValue={(n) => upd((d) => { d.nguong_bat_buoc_thu_nhap = n ?? 0; })} /></div>
          </div>
          <div className="row2">
            <div><label htmlFor="ng3">Chi phí từ mức này phải trả không dùng tiền mặt mới được trừ (đ/lần)</label>
              <MoneyInput id="ng3" value={draft.nguong_thanh_toan_khong_tien_mat ?? 5000000} onValue={(n) => upd((d) => { d.nguong_thanh_toan_khong_tien_mat = n ?? 0; })} />
              <span className="muted small">NĐ 68/2026 Điều 6 khoản 1</span></div>
          </div>

          <b className="title">Thuế suất TNCN theo phương pháp thu nhập</b>
          <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Doanh thu đến (đ) · trống = trở lên</th><th>Thuế suất (%)</th><th /></tr></thead>
            <tbody>{draft.bac_thue_suat_thu_nhap.map((t, i) => (
              <tr key={i}>
                <td><MoneyInput value={t.den} placeholder="không giới hạn" aria-label={`Bậc ${i + 1}: doanh thu đến`}
                  onValue={(n) => upd((d) => { d.bac_thue_suat_thu_nhap[i].den = n; })} /></td>
                <td><input type="number" step="0.01" value={pct(t.ty_le)} aria-label={`Bậc ${i + 1}: thuế suất`}
                  onChange={(e) => upd((d) => { d.bac_thue_suat_thu_nhap[i].ty_le = Number(e.target.value) / 100; })} /></td>
                <td className="r"><button type="button" className="btn-sm btn-xs" disabled={draft.bac_thue_suat_thu_nhap.length < 2}
                  onClick={() => upd((d) => { d.bac_thue_suat_thu_nhap.splice(i, 1); })}><i className="ph ph-trash" /></button></td>
              </tr>))}</tbody></table></div>
          <div><button type="button" className="btn-sm btn-xs" onClick={() => upd((d) => { d.bac_thue_suat_thu_nhap.splice(d.bac_thue_suat_thu_nhap.length - 1, 0, { den: 0, ty_le: 0.15 }); })}>
            <i className="ph ph-plus" />Thêm bậc</button></div>

          <b className="title">Tỷ lệ theo nhóm ngành (phương pháp tỷ lệ trên doanh thu)</b>
          <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Nhóm ngành</th><th>GTGT (%)</th><th>TNCN (%)</th></tr></thead>
            <tbody>{Object.entries(draft.nhom_nganh).map(([k, v]) => (
              <tr key={k}><td className="t">{v.ten}<p className="muted small mono">{k}</p></td>
                <td><input type="number" step="0.01" value={pct(v.gtgt)} aria-label={`${v.ten}: GTGT`} onChange={(e) => upd((d) => { d.nhom_nganh[k].gtgt = Number(e.target.value) / 100; })} /></td>
                <td><input type="number" step="0.01" value={pct(v.tncn)} aria-label={`${v.ten}: TNCN`} onChange={(e) => upd((d) => { d.nhom_nganh[k].tncn = Number(e.target.value) / 100; })} /></td></tr>))}
            </tbody></table></div>

          <details><summary className="title">Căn cứ pháp lý của từng quy tắc ({Object.keys(draft.can_cu).length})</summary>
            <p className="muted small">Tin cậy <b>A</b>: điều khoản đã có toàn văn trong kho văn bản, trích dẫn và đối chiếu được.
              Tin cậy <b>B</b>: chưa có toàn văn trong kho, căn cứ chỉ ghi theo tham chiếu; nên tải văn bản lên ở màn Văn bản pháp luật.</p>
            <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Quy tắc</th><th>Văn bản, điều khoản</th><th title="A: có toàn văn trong kho. B: chưa có toàn văn.">Tin cậy</th></tr></thead>
              <tbody>{Object.entries(draft.can_cu).map(([k, v]) => (
                <tr key={k}><td className="mono small">{k}</td>
                  <td><input type="text" value={v.van_ban} aria-label={`Căn cứ ${k}`} onChange={(e) => upd((d) => { d.can_cu[k].van_ban = e.target.value; })} /></td>
                  <td><select value={v.do_tin_cay} aria-label={`Độ tin cậy ${k}`} onChange={(e) => upd((d) => { d.can_cu[k].do_tin_cay = e.target.value; })}>
                    <option value="A">A · có toàn văn</option><option value="B">B · chưa có toàn văn</option></select></td></tr>))}
              </tbody></table></div></details>

          <div><label htmlFor="reason">Lý do thay đổi <span className="hint">· bắt buộc, ví dụ "Theo NĐ 200/2026 Điều 1"</span></label>
            <input id="reason" type="text" required maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></div>
          <div className="row"><button className="btn-sm dark" type="submit" disabled={busy || !reason.trim()}>{busy ? <Spin /> : <i className="ph ph-floppy-disk" />}
            {isNew ? "Tạo bộ quy tắc" : "Lưu thay đổi"}</button>
            <span className="muted small">File: <code>{data.file}</code></span></div>
        </form>
      </div>

      <div className="card">
        <div className="card-head"><h3><i className="ph-duotone ph-clock-counter-clockwise" />Lịch sử thay đổi</h3></div>
        {data.lich_su.length === 0 ? <p className="muted">Chưa có thay đổi nào qua màn hình này.</p> : (
          <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Thời điểm</th><th>Người sửa</th><th>Thao tác</th><th>Bộ quy tắc</th><th>Lý do</th></tr></thead>
            <tbody>{data.lich_su.map((l, i) => <tr key={i}><td className="num small">{l.luc.replace("T", " ")}</td><td className="small">{l.boi}</td>
              <td>{l.hanh_dong === "them" ? "Thêm" : "Sửa"}</td><td className="mono small">{l.bo_quy_tac}</td><td className="small">{l.ly_do}</td></tr>)}</tbody></table></div>)}
      </div>
    </>
  );
}
