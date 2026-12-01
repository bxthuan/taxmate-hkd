"use client";
// Xem truoc to khai theo bo cuc Mau 01/CNKD (Thong tu 50/2026/TT-BTC). Noi dung lay tu GET /forms/{id},
// cung nguon voi file PDF (GET /forms/{id}/pdf) -> ban xem truoc va PDF luon khop.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { PageHead } from "@/components/Shell";
import { ErrorNote, Skeleton, Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import { api, download } from "@/lib/api";

type Row = { stt: string; ten: string; kind: "section" | "group" | "data" | "total"; ma: string; values: (number | null)[] | null };
type Doc = {
  mau: string; thong_tu: string; tieu_de: string; ap_dung: string;
  doi_tuong: { text: string; checked: boolean }[]; ky: { ma: string; text: string; checked: boolean }[];
  lan_dau: boolean; bo_sung: number | null; nguoi_nop: { ma: string; ten: string; gia_tri: string }[];
  don_vi_tien: string; cot: { so: string; nhom: string; ten: string }[]; dong: Row[]; phan_khac: string[];
  cam_doan: string; noi_ngay: string; nguoi_ky: string; ghi_chu_mau: string[]; luu_y_taxmate: string[];
  tom_tat: { nam: number; quy: number; han_nop: string | null };
};

const money = (v: number | null) => (v == null ? "" : new Intl.NumberFormat("vi-VN").format(v));
const Box = ({ on }: { on: boolean }) => <span className={`tk-box ${on ? "on" : ""}`} aria-label={on ? "Đã chọn" : "Không chọn"}>{on ? "✓" : ""}</span>;

export default function FormPreviewPage() {
  const { id } = useParams<{ id: string }>();
  const toast = useToast();
  const [doc, setDoc] = useState<Doc | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try { setDoc(await api<Doc>(`/forms/${id}`)); } catch (e) { setError((e as Error).message); }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  async function pdf() {
    if (!doc) return;
    setBusy(true);
    try { await download(`/forms/${id}/pdf`, `to-khai-01CNKD-Q${doc.tom_tat.quy}-${doc.tom_tat.nam}.pdf`); toast.ok("Đã tải PDF."); }
    catch (e) { toast.err(`Tải PDF thất bại: ${(e as Error).message}`); }
    finally { setBusy(false); }
  }

  return (
    <>
      <PageHead title={doc ? `Tờ khai ${doc.mau} · Quý ${doc.tom_tat.quy}/${doc.tom_tat.nam}` : "Tờ khai"}
        desc={doc?.tom_tat.han_nop ? `Bản nháp theo mẫu hiện hành. Hạn nộp: ${doc.tom_tat.han_nop.split("-").reverse().join("/")}.` : "Bản nháp theo mẫu hiện hành."}
        actions={<div className="row" style={{ gap: 8 }}>
          <Link className="btn-sm" href="/forms"><i className="ph ph-arrow-left" />Danh sách</Link>
          <button className="btn-sm dark" onClick={pdf} disabled={!doc || busy}>{busy ? <Spin /> : <i className="ph ph-file-pdf" />}Tải PDF</button>
        </div>} />

      {error ? <ErrorNote message={error} onRetry={load} />
        : !doc ? <div className="card"><Skeleton rows={10} height={18} /></div>
        : (
          <div className="tk-wrap">
            <article className="tk-sheet" aria-label="Xem trước tờ khai">
              <p className="tk-r"><b>Mẫu số: {doc.mau}</b><br /><i className="tk-small">(Kèm theo {doc.thong_tu})</i></p>
              <p className="tk-c tk-nation"><b>CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM</b><br /><b className="tk-u">Độc lập - Tự do - Hạnh phúc</b></p>
              <h2 className="tk-c tk-title">{doc.tieu_de}</h2>
              <p className="tk-c"><i>{doc.ap_dung}</i></p>

              <ul className="tk-checks">{doc.doi_tuong.map((d) => <li key={d.text}><Box on={d.checked} />{d.text}</li>)}</ul>

              <p><b>[01] Kỳ tính thuế:</b></p>
              <ul className="tk-checks">{doc.ky.map((k) => <li key={k.ma}><Box on={k.checked} />{k.ma} {k.text}</li>)}</ul>
              <p className="tk-2col"><span>[02] Lần đầu: <Box on={doc.lan_dau} /></span><span>[03] Bổ sung lần thứ: {doc.bo_sung ?? "……"}</span></p>
              {doc.nguoi_nop.map((f) => (
                <p key={f.ma} className={f.ma.includes(".") ? "tk-indent" : ""}>
                  {f.ma.includes(".") ? <>{f.ma} {f.ten}: </> : <b>{f.ma} {f.ten}: </b>}{f.gia_tri ? <b>{f.gia_tri}</b> : "………………………………"}
                </p>))}

              <p className="tk-h"><b>A. KÊ KHAI THUẾ GIÁ TRỊ GIA TĂNG (GTGT), THUẾ THU NHẬP CÁ NHÂN (TNCN)</b></p>
              <p className="tk-r"><i className="tk-small">Đơn vị tiền: {doc.don_vi_tien}</i></p>
              <div className="tk-tablewrap"><table className="tk-table">
                <thead>
                  <tr><th rowSpan={2}>STT</th><th rowSpan={2}>Nhóm ngành nghề</th><th rowSpan={2}>Mã chỉ tiêu</th>
                    <th colSpan={4}>Thuế GTGT</th><th colSpan={3}>Thuế TNCN</th></tr>
                  <tr>{doc.cot.map((c) => <th key={c.so}>{c.ten}</th>)}</tr>
                  <tr className="tk-colno">{["(1)", "(2)", "(3)", ...doc.cot.map((c) => c.so)].map((n) => <th key={n}>{n}</th>)}</tr>
                </thead>
                <tbody>{doc.dong.map((r) => (
                  <tr key={r.stt + r.ten} className={`tk-${r.kind}`}>
                    <td className="tk-c">{r.stt}</td><td>{r.ten}</td><td className="tk-c">{r.ma}</td>
                    {(r.values ?? Array(7).fill(null)).map((v, i) => <td key={i} className="tk-num">{money(v)}</td>)}
                  </tr>))}
                </tbody>
              </table></div>

              {doc.phan_khac.map((p) => <p key={p} className="tk-h"><b>{p}</b></p>)}
              <p>{doc.cam_doan}</p>

              <div className="tk-sign">
                <div><p className="tk-c"><b>NHÂN VIÊN ĐẠI LÝ THUẾ</b></p><p>Họ và tên: ……………………</p><p>Chứng chỉ hành nghề số: ……………</p></div>
                <div className="tk-c">
                  <p><i>{doc.noi_ngay}</i></p>
                  <p><b>NGƯỜI NỘP THUẾ hoặc<br />ĐẠI DIỆN HỢP PHÁP CỦA NGƯỜI NỘP THUẾ</b></p>
                  <p><i>(Ký, ghi rõ họ tên/ Ký điện tử)</i></p>
                  <p className="tk-signname"><b>{doc.nguoi_ky}</b></p>
                </div>
              </div>

              <div className="tk-notes">
                <p><b>Ghi chú:</b></p>
                <ul>{doc.ghi_chu_mau.map((g) => <li key={g}>{g}</li>)}</ul>
              </div>
            </article>

            <aside className="notice warn tk-taxmate"><i className="ph-duotone ph-info" />
              <div><b>Lưu ý của TaxMate (không thuộc mẫu, cũng in ở cuối file PDF)</b>
                <ul>{doc.luu_y_taxmate.map((g) => <li key={g}>{g}</li>)}</ul></div>
            </aside>
          </div>
        )}
    </>
  );
}
