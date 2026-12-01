"use client";
// Form thong tin ho kinh doanh dung chung cho trang tao (co tai khoan dang nhap) va trang chi tiet (sua).
import type { FormEvent, ReactNode } from "react";

export type HouseholdValues = {
  email?: string; password?: string;
  ten_ho: string; chu_ho: string; mst: string; so_dkkd: string; so_dien_thoai: string; dia_chi: string;
  dia_ban: string; ngay_bat_dau: string; nhom_nganh: string; ky_ke_khai: string; phuong_phap_tncn: string;
};

export const EMPTY_HOUSEHOLD: HouseholdValues = {
  email: "", password: "", ten_ho: "", chu_ho: "", mst: "", so_dkkd: "", so_dien_thoai: "", dia_chi: "",
  dia_ban: "", ngay_bat_dau: "", nhom_nganh: "hang_hoa", ky_ke_khai: "quy", phuong_phap_tncn: "",
};

export const NGANH: Record<string, string> = {
  hang_hoa: "Phân phối, cung cấp hàng hóa", dich_vu: "Dịch vụ, xây dựng không bao thầu NVL",
  san_xuat_van_tai: "Sản xuất, vận tải, dịch vụ gắn với hàng hóa", khac: "Hoạt động kinh doanh khác",
};

/** Bo truong rong (API nhan null / khong gui = giu nguyen), bo tai khoan khi chi sua ho so. */
export function toPayload(v: HouseholdValues, withAccount: boolean): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const [k, val] of Object.entries(v)) {
    if (!withAccount && (k === "email" || k === "password")) continue;
    out[k] = val === "" ? null : (val as string);
  }
  return out;
}

function Field({ id, label, hint, children }: { id: string; label: string; hint?: string; children: ReactNode }) {
  return <div><label htmlFor={id}>{label}{hint && <span className="hint"> · {hint}</span>}</label>{children}</div>;
}

export default function HouseholdForm({ values, onChange, onSubmit, withAccount, footer }: {
  values: HouseholdValues; onChange: (v: HouseholdValues) => void; onSubmit: () => void;
  withAccount: boolean; footer: ReactNode;
}) {
  const set = (k: keyof HouseholdValues) => (e: { target: { value: string } }) => onChange({ ...values, [k]: e.target.value });
  const submit = (e: FormEvent) => { e.preventDefault(); onSubmit(); };
  return (
    <form className="form" onSubmit={submit}>
      {withAccount && (
        <section className="card form">
          <div className="card-head" style={{ marginBottom: 0 }}><h3><i className="ph-duotone ph-user-circle" />Tài khoản đăng nhập của chủ hộ</h3></div>
          <div className="row2">
            <Field id="email" label="Email"><input id="email" type="email" required value={values.email} onChange={set("email")} /></Field>
            <Field id="password" label="Mật khẩu ban đầu" hint="ít nhất 8 ký tự">
              <input id="password" type="password" required minLength={8} value={values.password} onChange={set("password")} /></Field>
          </div>
        </section>
      )}
      <section className="card form">
        <div className="card-head" style={{ marginBottom: 0 }}><h3><i className="ph-duotone ph-storefront" />Thông tin hộ kinh doanh</h3></div>
        <div className="row2">
          <Field id="ten_ho" label="Tên hộ kinh doanh"><input id="ten_ho" type="text" required minLength={2} value={values.ten_ho} onChange={set("ten_ho")} /></Field>
          <Field id="chu_ho" label="Họ tên chủ hộ"><input id="chu_ho" type="text" value={values.chu_ho} onChange={set("chu_ho")} /></Field>
          <Field id="mst" label="Mã số thuế" hint="10 số, chi nhánh thêm -xxx">
            <input id="mst" type="text" pattern="\d{10}(-\d{3})?" value={values.mst} onChange={set("mst")} /></Field>
          <Field id="so_dkkd" label="Số giấy chứng nhận ĐKKD"><input id="so_dkkd" type="text" value={values.so_dkkd} onChange={set("so_dkkd")} /></Field>
          <Field id="sdt" label="Số điện thoại"><input id="sdt" type="text" pattern="(\+84|0)\d{9,10}" value={values.so_dien_thoai} onChange={set("so_dien_thoai")} /></Field>
          <Field id="ngay" label="Ngày bắt đầu kinh doanh"><input id="ngay" type="date" value={values.ngay_bat_dau} onChange={set("ngay_bat_dau")} /></Field>
          <Field id="dia_chi" label="Địa chỉ kinh doanh"><input id="dia_chi" type="text" value={values.dia_chi} onChange={set("dia_chi")} /></Field>
          <Field id="dia_ban" label="Tỉnh / thành phố"><input id="dia_ban" type="text" value={values.dia_ban} onChange={set("dia_ban")} /></Field>
        </div>
      </section>
      <section className="card form">
        <div className="card-head" style={{ marginBottom: 0 }}><h3><i className="ph-duotone ph-receipt" />Thông tin thuế</h3></div>
        <div className="row2">
          <Field id="nganh" label="Nhóm ngành" hint="quyết định tỷ lệ GTGT, TNCN">
            <select id="nganh" value={values.nhom_nganh} onChange={set("nhom_nganh")}>
              {Object.entries(NGANH).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
          <Field id="ky" label="Kỳ kê khai">
            <select id="ky" value={values.ky_ke_khai} onChange={set("ky_ke_khai")}>
              <option value="quy">Theo quý</option><option value="thang">Theo tháng</option></select></Field>
          <Field id="pp" label="Phương pháp tính thuế TNCN" hint="có thể để chủ hộ chọn sau">
            <select id="pp" value={values.phuong_phap_tncn} onChange={set("phuong_phap_tncn")}>
              <option value="">Chưa chọn</option><option value="ty_le">(a) Tỷ lệ trên doanh thu</option>
              <option value="thu_nhap">(b) Theo thu nhập: doanh thu − chi phí</option></select></Field>
        </div>
      </section>
      {footer}
    </form>
  );
}
