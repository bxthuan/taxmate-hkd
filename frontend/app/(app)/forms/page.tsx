"use client";
// To khai: danh sach to khai 01/CNKD da lap; bam dong -> xem truoc theo mau, tai PDF.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { PageHead } from "@/components/Shell";
import { Empty, ErrorNote, Skeleton, Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import { api, download, vnd } from "@/lib/api";

type Form = { id: string; mau: string; nam: number; quy: number; phuong_phap: string; doanh_thu: number; thue_gtgt: number; thue_tncn: number | null };

export default function FormsPage() {
  const toast = useToast();
  const router = useRouter();
  const [forms, setForms] = useState<Form[] | null>(null);   // null = dang tai
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(""); setForms(null);
    try { setForms(await api<Form[]>("/forms")); }
    catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  async function get(f: Form) {
    setDownloading(f.id);
    try { await download(`/forms/${f.id}/pdf`, `to-khai-01CNKD-Q${f.quy}-${f.nam}.pdf`); toast.ok(`Đã tải PDF tờ khai quý ${f.quy}/${f.nam}.`); }
    catch (e) { toast.err(`Tải file thất bại: ${(e as Error).message}`); }
    finally { setDownloading(null); }
  }

  return (
    <>
      <PageHead title="Tờ khai" desc="Tờ khai 01/CNKD đã lập. Hạn nộp: ngày cuối cùng của tháng đầu quý sau (NĐ 68/2026 Điều 8)." />
      <div className="card">
        <div className="card-head"><h3><i className="ph-duotone ph-file-text" />Tờ khai đã lập</h3>{forms && <span className="pill">{forms.length} tờ khai</span>}</div>
        {error ? <ErrorNote message={error} onRetry={load} />
          : forms === null ? <Skeleton rows={4} height={18} />
          : forms.length === 0 ? (
            <Empty icon="ph-file-dashed" title="Chưa có tờ khai">
              Tờ khai đã lập sẽ hiện ở đây.
            </Empty>
          ) : (
            <div className="tbl-wrap"><table className="tbl">
              <thead><tr><th>Kỳ</th><th className="r">Doanh thu</th><th className="r">GTGT</th><th>Cách tính TNCN</th><th className="r">TNCN quý</th><th>Trạng thái</th><th /></tr></thead>
              <tbody>
                {forms.map((f) => (
                  <tr key={f.id} className="clickable" tabIndex={0} onClick={() => router.push(`/forms/${f.id}`)}
                    onKeyDown={(e) => { if (e.key === "Enter") router.push(`/forms/${f.id}`); }} aria-label={`Xem tờ khai quý ${f.quy}/${f.nam}`}>
                    <td className="t">{f.mau} · Quý {f.quy}/{f.nam}</td>
                    <td className="r num">{vnd(f.doanh_thu)}</td>
                    <td className="r num">{vnd(f.thue_gtgt)}</td>
                    <td>{f.phuong_phap === "ty_le" ? "Tỷ lệ trên doanh thu" : "Theo thu nhập"}</td>
                    <td className="r num">{f.phuong_phap === "ty_le" ? vnd(f.thue_tncn) : "quyết toán năm"}</td>
                    <td><span className="pill ok"><i className="ph ph-check" />Đã duyệt</span></td>
                    <td className="r" onClick={(e) => e.stopPropagation()}><div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
                      <Link className="btn-sm btn-xs" href={`/forms/${f.id}`}><i className="ph ph-eye" />Xem</Link>
                      <button className="btn-sm btn-xs" onClick={() => get(f)} disabled={downloading === f.id}>
                        {downloading === f.id ? <Spin /> : <i className="ph ph-file-pdf" />}Tải PDF</button></div></td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}
      </div>
    </>
  );
}
