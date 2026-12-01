"use client";
// Admin: tao ho kinh doanh moi (tai khoan dang nhap + ho so + thong tin thue).
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import HouseholdForm, { EMPTY_HOUSEHOLD, type HouseholdValues, toPayload } from "@/components/HouseholdForm";
import { PageHead } from "@/components/Shell";
import { Spin } from "@/components/States";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";

export default function NewHouseholdPage() {
  const router = useRouter();
  const toast = useToast();
  const [values, setValues] = useState<HouseholdValues>(EMPTY_HOUSEHOLD);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit() {
    setBusy(true); setError("");
    try {
      const { id } = await api<{ id: string }>("/admin/households", { body: toPayload(values, true) });
      toast.ok(`Đã tạo hộ "${values.ten_ho}".`);
      router.push(`/admin/households/${id}`);
    } catch (e) { setError((e as Error).message); setBusy(false); }
  }

  return (
    <>
      <PageHead title="Thêm hộ kinh doanh" desc="Tạo tài khoản đăng nhập cho chủ hộ và hồ sơ hộ. Chủ hộ có thể bổ sung, chỉnh sửa sau ở trang Hồ sơ hộ."
        actions={<Link className="btn-sm" href="/admin/households"><i className="ph ph-arrow-left" />Danh sách hộ</Link>} />
      <HouseholdForm values={values} onChange={setValues} onSubmit={submit} withAccount footer={(
        <div className="stack">
          {error && <div className="notice bad" role="alert"><i className="ph-duotone ph-warning-circle" />{error}</div>}
          <div className="row">
            <button className="btn-sm dark" type="submit" disabled={busy}>{busy ? <Spin /> : <i className="ph ph-check" />}Tạo hộ</button>
            <Link className="btn-sm" href="/admin/households">Hủy</Link>
          </div>
        </div>
      )} />
    </>
  );
}
