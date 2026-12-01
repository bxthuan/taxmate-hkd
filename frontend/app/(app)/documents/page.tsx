"use client";
// Chung tu: tai mot/nhieu anh, PDF (doc lan luot) -> luu file (rieng cua ho) -> doc bang model vision -> chu ho sua -> luu vao so, anh gan vao dong.
// Chung tu DI THEO DONG: xem / dinh kem / thay / go o khung chi tiet cua dong. Dong chi phi co trang thai "duoc tru"
// tinh o backend theo NĐ 68/2026 Dieu 6. Moi ho chi xem duoc file cua minh (API loc theo ho, ho khac nhan 404).
import { useCallback, useEffect, useRef, useState } from "react";
import { PageHead } from "@/components/Shell";
import { Empty, Skeleton, Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import MoneyInput from "@/components/MoneyInput";
import { api, upload, vnd } from "@/lib/api";
import EntryDrawer, { CHUNG_TU, Loai, Saved, THANH_TOAN, Verdict } from "@/components/EntryDrawer";
import { ReceiptViewer } from "@/components/ReceiptViewer";

type Row = { ngay: string; mo_ta: string; so_tien: number | null; issues: string[]; ocr: boolean; loai_chung_tu: string;
  hinh_thuc_thanh_toan: string; so_hoa_don?: string | null; nguoi_ban?: string | null; mst_nguoi_ban?: string | null;
  fid: string | null };  // fid: file (nhom) ma dong thuoc ve; null = nhap tay khong gan file
type OcrRes = { rows: { ngay: string; mo_ta: string; so_tien: number | null; issues: string[]; so_hoa_don?: string | null;
  nguoi_ban?: string | null; mst_nguoi_ban?: string | null; hinh_thuc_thanh_toan?: string | null }[];
  canh_bao_tong: string | null; receipt_id: string; loi_doc_anh: string | null;
  cach_doc?: "anh" | "chu_pdf" | "anh_pdf_scan"; ghi_chu?: string | null };
/** Moi file tai len la mot nhom: doc lan luot, loi file nao chi file do. */
type Group = { fid: string; name: string; status: "cho" | "doc" | "xong" | "loi"; res?: OcrRes; loi?: string; show: boolean };
const CACH_DOC: Record<string, string> = { anh: "đọc ảnh", chu_pdf: "đọc chữ trong PDF", anh_pdf_scan: "PDF bản scan, đọc ảnh từng trang" };
const MAX_FILES = 10;  // = gioi han tai len moi phut cua backend (rate_limit_uploads_per_minute)
const ACCEPT = ["image/jpeg", "image/png", "image/webp", "application/pdf"];
type Ledger = { so_khoan: number; tong_tien: number; bi_cat_bot: boolean; cac_khoan: Saved[]; nguong_thanh_toan_khong_tien_mat?: number };

const SO: Record<Loai, string> = { doanh_thu: "doanh thu", chi_phi: "chi phí" };
const THIS_YEAR = new Date().getFullYear();
const today = () => new Date().toISOString().slice(0, 10);
const dmy = (d: string) => d.split("-").reverse().join("/");

/** Bao truoc khi luu; ket qua chinh thuc do backend tinh lai sau khi luu. */
function preview(r: Row, nguong: number): { tone: "ok" | "warn" | "bad"; text: string } {
  if (r.loai_chung_tu === "khong_co") return { tone: "bad", text: "Không được trừ: không có chứng từ" };
  if ((r.so_tien ?? 0) >= nguong && r.hinh_thuc_thanh_toan === "tien_mat") return { tone: "bad", text: `Không được trừ: từ ${vnd(nguong)} trả tiền mặt` };
  if ((r.so_tien ?? 0) >= nguong && !r.hinh_thuc_thanh_toan) return { tone: "warn", text: "Chọn cách thanh toán" };
  return { tone: "ok", text: "Được trừ" };
}

export default function DocumentsPage() {
  const toast = useToast();
  const [tab, setTab] = useState<Loai>("doanh_thu");
  const [rows, setRows] = useState<Row[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [saving, setSaving] = useState(false);
  const reading = progress !== null;
  const busy = reading || saving;
  const [nam, setNam] = useState(THIS_YEAR);
  const [ledger, setLedger] = useState<Ledger | null>(null);
  const [ledgerErr, setLedgerErr] = useState<string | null>(null);
  const [open, setOpen] = useState<Saved | null>(null);
  const nguong = ledger?.nguong_thanh_toan_khong_tien_mat ?? 5_000_000;

  const seq = useRef(0);  // chi nhan phan hoi cua lan tai MOI NHAT: phan hoi cu ve muon khong de len du lieu moi
  const loadLedger = useCallback(async () => {
    const my = ++seq.current;
    setLedgerErr(null);
    try {
      const l = await api<Ledger>(`/ledger/entries?loai=${tab}&nam=${nam}`);
      if (my !== seq.current) return;
      setLedger(l);
      setOpen((o) => (o ? l.cac_khoan.find((x) => x.id === o.id) ?? null : null));  // dong dang mo: lay ban moi
    } catch (e) {
      if (my !== seq.current) return;
      setLedger(null); setLedgerErr((e as Error).message);
    }
  }, [tab, nam]);
  useEffect(() => { setLedger(null); loadLedger(); }, [loadLedger]);

  /** Xoa file vua tai (chua gan dong nao) de khong de file thua. */
  async function discardFiles(gs: Group[]) {
    const ids = gs.map((g) => g.res?.receipt_id).filter((x): x is string => !!x);
    const failed = (await Promise.allSettled(ids.map((id) => api(`/receipts/${id}`, { method: "DELETE" }))))
      .filter((r): r is PromiseRejectedResult => r.status === "rejected");
    if (failed.length) toast.err(`Chưa xóa được ${failed.length} file vừa tải: ${(failed[0].reason as Error)?.message ?? ""}`);
  }
  const patchGroup = (fid: string, p: Partial<Group>) => setGroups((gs) => gs.map((g) => (g.fid === fid ? { ...g, ...p } : g)));

  async function onFiles(list: File[]) {
    if (list.length === 0) return;
    const ok = list.filter((f) => ACCEPT.includes(f.type));
    if (ok.length < list.length) toast.err(`Bỏ qua ${list.length - ok.length} file không phải ảnh JPG/PNG/WEBP hoặc PDF.`);
    if (ok.length > MAX_FILES) toast.info(`Mỗi lần đọc tối đa ${MAX_FILES} file: đọc ${MAX_FILES} file đầu, phần còn lại tải ở lượt sau.`);
    const pick = ok.slice(0, MAX_FILES);
    if (pick.length === 0) return;
    const stamp = Date.now();
    const fresh: Group[] = pick.map((f, i) => ({ fid: `${stamp}-${i}`, name: f.name, status: "cho", show: false }));
    setGroups((gs) => [...gs, ...fresh]);
    setProgress({ done: 0, total: pick.length });
    let nRows = 0, nFlag = 0, nErr = 0;
    for (let i = 0; i < pick.length; i++) {  // lan luot: khong cham gioi han tai len; loi file nao chi file do
      const { fid } = fresh[i];
      patchGroup(fid, { status: "doc" });
      const form = new FormData();
      form.append("file", pick[i]);
      form.append("nam", String(nam));
      try {
        const res = await upload<OcrRes>("/documents/ocr", form);
        const loi = res.loi_doc_anh ?? (res.rows.length === 0 ? "Không đọc được dòng nào." : undefined);
        patchGroup(fid, { status: loi ? "loi" : "xong", res, loi });
        if (loi) nErr++;
        nRows += res.rows.length; nFlag += res.rows.filter((r) => r.issues.length).length;
        setRows((rs) => [...rs, ...res.rows.map((r) => ({ ...r, ocr: true, loai_chung_tu: "hoa_don", hinh_thuc_thanh_toan: r.hinh_thuc_thanh_toan ?? "", fid }))]);
      } catch (e) {  // vd PDF hong / co mat khau / vuot gioi han: backend khong luu file
        nErr++;
        patchGroup(fid, { status: "loi", loi: (e as Error).message });
      }
      setProgress({ done: i + 1, total: pick.length });
    }
    setProgress(null);
    const msg = `Đã đọc ${pick.length} file: ${nRows} dòng${nFlag ? `, ${nFlag} dòng cần kiểm tra lại` : ""}`;
    if (nErr) toast.err(`${msg}; ${nErr} file chưa đọc được (xem ghi chú ở từng file).`); else toast.ok(msg + ".");
  }

  const addRow = (fid: string | null = null) => setRows((r) => [...r, { ngay: today(), mo_ta: "", so_tien: null, issues: [], ocr: false, loai_chung_tu: "hoa_don", hinh_thuc_thanh_toan: "", fid }]);
  const removeRow = (i: number) => setRows((rs) => rs.filter((_, j) => j !== i));
  const edit = (i: number, k: keyof Row, v: string) =>
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: k === "so_tien" ? Number(v.replace(/\D/g, "")) || null : v } : r)));
  async function removeGroup(g: Group) {
    setGroups((gs) => gs.filter((x) => x.fid !== g.fid));
    setRows((rs) => rs.filter((r) => r.fid !== g.fid));
    await discardFiles([g]);
  }
  async function cancel() {
    const gs = groups;
    setRows([]); setGroups([]);
    await discardFiles(gs);
  }
  async function switchTab(t: Loai) {
    if (t === tab) return;
    if ((rows.length || groups.length) && !window.confirm("Đổi sổ sẽ bỏ các dòng và file đang nhập. Tiếp tục?")) return;
    await cancel();
    setTab(t);
  }

  async function save() {
    const valid = rows.filter((r) => r.so_tien && r.so_tien > 0);
    if (valid.length === 0) return toast.err("Chưa có dòng nào có số tiền lớn hơn 0.");
    const rid = (r: Row) => groups.find((g) => g.fid === r.fid)?.res?.receipt_id ?? null;  // moi dong gan dung file cua no
    const body = valid.map((r) => tab === "doanh_thu"
      ? { ngay: r.ngay, so_tien: r.so_tien, mo_ta: r.mo_ta, nguon: r.ocr ? "ocr" : "nhap_tay", receipt_id: rid(r) }
      : { ngay: r.ngay, so_tien: r.so_tien, mo_ta: r.mo_ta, loai_chung_tu: r.loai_chung_tu, hinh_thuc_thanh_toan: r.hinh_thuc_thanh_toan || null,
          so_hoa_don: r.so_hoa_don || null, nguoi_ban: r.nguoi_ban || null, mst_nguoi_ban: r.mst_nguoi_ban || null,
          nguon: r.ocr ? "ocr" : "nhap_tay", receipt_id: rid(r) });
    setSaving(true);
    try {
      const res = await api<{ saved: number; khong_duoc_tru?: number }>(tab === "doanh_thu" ? "/ledger/revenues" : "/ledger/expenses", { body });
      const skipped = rows.length - valid.length;
      const nFile = new Set(valid.map(rid).filter(Boolean)).size;
      const unused = groups.filter((g) => g.res && !valid.some((r) => r.fid === g.fid));  // file khong con dong nao: xoa
      toast.ok(`Đã lưu ${res.saved} dòng vào sổ ${SO[tab]}${nFile ? ` (gắn ${nFile} file chứng từ)` : ""}${skipped ? `, bỏ qua ${skipped} dòng không có số tiền` : ""}`
        + `${res.khong_duoc_tru ? `; ${res.khong_duoc_tru} khoản không được trừ khi tính thuế` : ""}.`);
      setRows([]); setGroups([]);
      await discardFiles(unused);
      const years = new Set(valid.map((v) => Number(v.ngay.slice(0, 4))));
      if (years.size === 1 && !years.has(nam)) setNam([...years][0]); else await loadLedger();
    } catch (e) { toast.err(`Lưu thất bại: ${(e as Error).message}`); }   // giu nguyen cac dong de thu lai
    finally { setSaving(false); }
  }

  const total = rows.reduce((s, r) => s + (r.so_tien ?? 0), 0);

  return (
    <>
      <PageHead title="Chứng từ" desc="Tải một hoặc nhiều ảnh / PDF sổ bán hàng, hóa đơn: AI đọc từng file, bạn sửa rồi lưu vào sổ; mỗi dòng gắn với file của nó để xem lại. Khoản chi được kiểm tra điều kiện được trừ theo NĐ 68/2026 Điều 6."
        actions={<div className="seg">
          <button aria-pressed={tab === "doanh_thu"} onClick={() => switchTab("doanh_thu")} disabled={busy}><i className="ph ph-trend-up" />Doanh thu</button>
          <button aria-pressed={tab === "chi_phi"} onClick={() => switchTab("chi_phi")} disabled={busy}><i className="ph ph-receipt" />Chi phí</button>
        </div>} />

      <div className="col">
        <div className="card">
          <div className="card-head">
            <h3><i className={`ph-duotone ${tab === "doanh_thu" ? "ph-trend-up" : "ph-receipt"}`} />Nhập mới vào sổ {SO[tab]}</h3>
            <div className="actions">
              <label className={`btn-sm dark ${busy ? "is-disabled" : ""}`} aria-disabled={busy}>
                {reading ? <Spin /> : <i className="ph ph-files" />}{progress ? `Đang đọc ${Math.min(progress.done + 1, progress.total)}/${progress.total}…` : "Tải ảnh / PDF (chọn được nhiều file)"}
                <input type="file" multiple accept={ACCEPT.join(",")} hidden disabled={busy}
                  onChange={(e) => { const fs = Array.from(e.target.files ?? []); e.target.value = ""; onFiles(fs); }} /></label>
              <button className="btn-sm" onClick={() => addRow()} disabled={busy}><i className="ph ph-plus" />Nhập tay</button>
            </div>
          </div>
          {progress && <div className="progress" role="progressbar" aria-label="Tiến độ đọc file" aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}>
            <span style={{ width: `${(progress.done / progress.total) * 100}%` }} /></div>}

          {rows.length === 0 && groups.length === 0 ? (
              <Empty icon="ph-files" title="Chưa có dòng mới cần nhập">
                Tải một hoặc nhiều ảnh / PDF sổ bán hàng, hóa đơn (tối đa {MAX_FILES} file mỗi lần, đọc lần lượt; PDF hóa đơn điện tử đọc thẳng phần chữ), hoặc bấm “Nhập tay”. Mỗi dòng khi lưu gắn với file của nó. Dòng đã lưu nằm ở khung bên dưới; bấm vào dòng để xem chi tiết và chứng từ.
              </Empty>
            ) : (
              <div className="tbl-wrap"><table className="tbl">
                <thead><tr><th>Ngày</th><th>Nội dung</th><th className="r">Số tiền (₫)</th>
                  {tab === "chi_phi" && <><th>Chứng từ</th><th>Thanh toán</th><th>Dự kiến</th></>}
                  <th title="Kiểm tra việc đọc ảnh: ký tự mờ, số tiền, ngày, mã số thuế. Dòng nhập tay không qua bước này.">Đọc ảnh</th><th /></tr></thead>
                {[...groups, ...(rows.some((r) => r.fid === null) ? [null] : [])].map((g) => {
                  const fid = g ? g.fid : null;
                  const mine = rows.map((r, i) => [r, i] as const).filter(([r]) => r.fid === fid);
                  return (
                  <tbody key={fid ?? "tay"} className="file-group">
                    <tr className="grp-row"><td colSpan={tab === "chi_phi" ? 8 : 5}>
                      {g ? <div className="grp-head">
                        <i className={`ph-duotone ${g.name.toLowerCase().endsWith(".pdf") ? "ph-file-pdf" : "ph-file-image"}`} />
                        <b className="grp-name" title={g.name}>{g.name}</b>
                        {g.status === "cho" && <span className="pill mute">Chờ đọc</span>}
                        {g.status === "doc" && <span className="pill mute"><Spin />Đang đọc…</span>}
                        {g.status === "xong" && <span className="muted small">{mine.length} dòng · {CACH_DOC[g.res?.cach_doc ?? "anh"]}</span>}
                        {g.status === "loi" && <span className="pill warn wrap">{g.loi}{g.res ? " Bấm “Nhập tay cho file này”." : " File không được lưu."}</span>}
                        <span className="spacer" />
                        {g.res && <button className="btn-sm btn-xs" onClick={() => patchGroup(g.fid, { show: !g.show })}><i className="ph ph-eye" />{g.show ? "Ẩn file" : "Xem file"}</button>}
                        {g.res && <button className="btn-sm btn-xs" onClick={() => addRow(g.fid)} disabled={saving}><i className="ph ph-plus" />Nhập tay cho file này</button>}
                        {(g.status === "xong" || g.status === "loi") && <button className="btn-sm btn-xs danger" onClick={() => removeGroup(g)} disabled={saving} aria-label={`Bỏ file ${g.name}`}><i className="ph ph-x" />Bỏ file</button>}
                      </div> : <div className="grp-head"><i className="ph-duotone ph-pencil-simple" /><b>Nhập tay</b><span className="muted small">không gắn file</span></div>}
                      {g?.res?.canh_bao_tong && <div className="notice warn grp-note"><i className="ph-duotone ph-warning" />{g.res.canh_bao_tong}</div>}
                      {g?.res?.ghi_chu && <div className="muted small grp-note">{g.res.ghi_chu}</div>}
                      {g?.show && g.res && <div className="grp-note"><ReceiptViewer id={g.res.receipt_id} height={360} /></div>}
                    </td></tr>
                  {mine.map(([r, i]) => {
                  const p = preview(r, nguong);
                  return (
                    <tr key={i} className={r.issues.length ? "warn-row" : ""}>
                      <td><input className="inline-input" type="date" value={r.ngay} onChange={(e) => edit(i, "ngay", e.target.value)} aria-label="Ngày" /></td>
                      <td><input className="inline-input" value={r.mo_ta} maxLength={255} onChange={(e) => edit(i, "mo_ta", e.target.value)} aria-label="Nội dung" />
                        {(r.so_hoa_don || r.nguoi_ban) && <div className="muted small">{[r.so_hoa_don && `HĐ ${r.so_hoa_don}`, r.nguoi_ban].filter(Boolean).join(" · ")}</div>}</td>
                      <td><MoneyInput className="inline-input num r" value={r.so_tien} onValue={(n) => setRows((rs) => rs.map((x, j) => (j === i ? { ...x, so_tien: n } : x)))} aria-label="Số tiền" /></td>
                      {tab === "chi_phi" && <>
                        <td><select className="inline-input" value={r.loai_chung_tu} onChange={(e) => edit(i, "loai_chung_tu", e.target.value)} aria-label="Loại chứng từ">
                          {Object.entries(CHUNG_TU).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></td>
                        <td><select className="inline-input" value={r.hinh_thuc_thanh_toan} onChange={(e) => edit(i, "hinh_thuc_thanh_toan", e.target.value)} aria-label="Cách thanh toán">
                          <option value="">Chưa ghi</option>{Object.entries(THANH_TOAN).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></td>
                        <td><span className={`pill wrap ${p.tone}`}>{p.text}</span></td>
                      </>}
                      <td>{!r.ocr ? <span className="pill mute">Nhập tay</span>
                        : r.issues.length ? <span className="pill warn wrap">{r.issues.join("; ")}</span>
                        : <span className="pill ok"><i className="ph ph-check" />Đọc rõ</span>}</td>
                      <td><button className="btn-sm btn-xs danger" onClick={() => removeRow(i)} disabled={saving} aria-label="Bỏ dòng"><i className="ph ph-trash" /></button></td>
                    </tr>);
                  })}
                  </tbody>);
                })}
              </table></div>
            )}

          {(rows.length > 0 || groups.length > 0) && (
            <div className="row card-foot">
              <span className="muted">{groups.filter((g) => g.res).length} file · {rows.length} dòng · Tổng <b className="num t">{vnd(total)}</b>
                {tab === "chi_phi" && ` · khoản từ ${vnd(nguong)} phải trả không dùng tiền mặt mới được trừ`}</span><span className="spacer" />
              <button className="btn-sm" onClick={cancel} disabled={busy}><i className="ph ph-x" />Hủy tất cả</button>
              <button className="btn-sm dark" onClick={save} disabled={busy || rows.length === 0}>
                {saving ? <Spin /> : <i className="ph ph-floppy-disk" />}{saving ? "Đang lưu…" : `Lưu vào sổ ${SO[tab]}`}</button>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head">
            <h3><i className="ph-duotone ph-books" />Đã lưu trong sổ {SO[tab]}</h3>
            <div className="actions">
              <select value={nam} onChange={(e) => setNam(Number(e.target.value))} aria-label="Năm">
                {[THIS_YEAR + 1, THIS_YEAR, THIS_YEAR - 1, THIS_YEAR - 2].map((y) => <option key={y} value={y}>Năm {y}</option>)}
              </select>
              <button className="btn-sm" onClick={loadLedger} aria-label="Tải lại"><i className="ph ph-arrow-clockwise" /></button>
            </div>
          </div>
          {ledgerErr ? (
            <div className="notice warn"><i className="ph-duotone ph-warning" />Không tải được sổ: {ledgerErr}
              <button className="btn-sm" onClick={loadLedger}>Thử lại</button></div>
          ) : !ledger ? <Skeleton rows={4} height={28} />
            : ledger.so_khoan === 0 ? (
              <Empty icon="ph-books" title={`Chưa có dòng nào trong năm ${nam}`}>Các dòng bạn lưu ở trên sẽ hiện tại đây.</Empty>
            ) : (
              <>
                <div className="tbl-wrap"><table className="tbl">
                  <thead><tr><th>Ngày</th><th>Nội dung</th><th className="r">Số tiền (₫)</th>
                    {tab === "chi_phi" && <><th>Chứng từ</th><th>Thanh toán</th><th>Được trừ</th></>}
                    <th title="Ảnh / file chứng từ đính kèm">File</th></tr></thead>
                  <tbody>{ledger.cac_khoan.map((r) => (
                    <tr key={r.id} className="clickable" onClick={() => setOpen(r)} tabIndex={0}
                      onKeyDown={(e) => { if (e.key === "Enter") setOpen(r); }} aria-label={`Xem chi tiết ${r.mo_ta}`}>
                      <td className="num">{dmy(r.ngay)}</td>
                      <td>{r.mo_ta || <span className="muted">(không nội dung)</span>}
                        {r.so_hoa_don && <div className="muted small">HĐ {r.so_hoa_don}{r.nguoi_ban ? ` · ${r.nguoi_ban}` : ""}</div>}</td>
                      <td className="num r">{vnd(r.so_tien)}</td>
                      {tab === "chi_phi" && <>
                        <td>{CHUNG_TU[r.loai_chung_tu ?? ""] ?? r.loai_chung_tu}</td>
                        <td>{r.hinh_thuc_thanh_toan ? THANH_TOAN[r.hinh_thuc_thanh_toan] : <span className="muted">Chưa ghi</span>}</td>
                        <td><Verdict r={r} /></td>
                      </>}
                      <td>{r.receipt_id ? <i className="ph ph-paperclip" title="Có chứng từ đính kèm" aria-label="Có file" /> : <span className="muted">-</span>}</td>
                    </tr>))}
                  </tbody></table></div>
                <div className="row card-foot">
                  <span className="muted">{ledger.so_khoan} dòng · Tổng năm {nam} <b className="num t">{vnd(ledger.tong_tien)}</b>
                    {ledger.bi_cat_bot && ` · đang hiện ${ledger.cac_khoan.length} dòng mới nhất`} · bấm vào dòng để xem chi tiết</span>
                </div>
              </>
            )}
        </div>
      </div>

      {open && <EntryDrawer loai={tab} row={open} onClose={() => setOpen(null)} onChanged={loadLedger} />}
    </>
  );
}
