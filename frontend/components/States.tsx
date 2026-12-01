// Ba trang thai dung chung cho moi man hinh: dang tai (skeleton), rong (empty) va loi (co nut thu lai).
import type { ReactNode } from "react";

/** Khung xam nhap nhay thay cho noi dung dang tai. */
export function Skeleton({ rows = 3, height = 12 }: { rows?: number; height?: number }) {
  return (
    <div className="skel-stack" aria-busy="true" aria-label="Đang tải">
      {Array.from({ length: rows }, (_, i) => (
        <span key={i} className="skel" style={{ height, width: i === rows - 1 ? "60%" : "100%" }} />
      ))}
    </div>
  );
}

/** Trang thai rong: bieu tuong + tieu de + goi y buoc tiep theo. */
export function Empty({ icon, title, children, action }: { icon: string; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty-note">
      <i className={`ph-duotone ${icon}`} />
      <div>
        <b>{title}</b>
        {children && <p>{children}</p>}
        {action && <div className="actions" style={{ marginTop: 10 }}>{action}</div>}
      </div>
    </div>
  );
}

/** Loi tai du lieu, hien ro thong diep tu backend va cho phep thu lai. */
export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="empty-note bad" role="alert">
      <i className="ph-duotone ph-warning-octagon" />
      <div>
        <b>Không tải được dữ liệu</b>
        <p>{message}</p>
        {onRetry && (
          <div className="actions" style={{ marginTop: 10 }}>
            <button className="btn-sm btn-xs" onClick={onRetry}><i className="ph ph-arrow-clockwise" />Thử lại</button>
          </div>
        )}
      </div>
    </div>
  );
}

/** Bieu tuong quay cho nut dang xu ly. */
export const Spin = () => <i className="ph ph-circle-notch spin" />;
