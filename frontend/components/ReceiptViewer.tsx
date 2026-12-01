"use client";
// Xem file chung tu (anh / PDF) cua mot dong so. File chi tai duoc bang token cua chinh ho (API tra 404 voi ho khac),
// nen khong dung <img src=url> truc tiep ma tai ve blob roi tao object URL (giai phong khi dong).
import { useEffect, useState } from "react";
import { blobUrl } from "@/lib/api";
import { Spin } from "@/components/States";

export function useReceiptUrl(id: string | null) {
  const [file, setFile] = useState<{ url: string; type: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!id) { setFile(null); return; }
    let alive = true, made: string | null = null;
    setFile(null); setErr(null);
    blobUrl(`/receipts/${id}/file`)
      .then((f) => { made = f.url; if (alive) setFile(f); else URL.revokeObjectURL(f.url); })
      .catch((e) => alive && setErr((e as Error).message));
    return () => { alive = false; if (made) URL.revokeObjectURL(made); };
  }, [id]);
  return { url: file?.url ?? null, type: file?.type ?? "", err };
}

export function ReceiptViewer({ id, height }: { id: string; height?: number }) {
  const { url, type, err } = useReceiptUrl(id);
  if (err) return <div className="receipt-view"><span className="muted small"><i className="ph ph-warning" /> Không mở được file: {err}</span></div>;
  if (!url) return <div className="receipt-view"><Spin /></div>;
  return (
    <div className="receipt-view">
      {type === "application/pdf" ? <iframe src={url} title="Chứng từ PDF" style={height ? { height } : undefined} />
        : <img src={url} alt="Ảnh chứng từ" style={height ? { maxHeight: height } : undefined} />}
      <a className="btn-sm" href={url} target="_blank" rel="noopener noreferrer" style={{ margin: 8 }}><i className="ph ph-arrows-out" />Mở lớn</a>
    </div>
  );
}
