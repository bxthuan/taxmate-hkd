// Bieu do cot doanh thu theo thang (don vi trieu dong), ve bang HTML/CSS de chu khong bi co gian nhu SVG.
// Truc tung co vach chia "dep" (1-2-5 x 10^k), moi cot co nhan gia tri dang bong chu nho; re chuot / focus de xem so chinh xac.
import { vnd } from "@/lib/api";
import { Empty } from "./States";

/** Buoc chia dep nhat >= raw: 1, 2, 5, 10, 20, 50... */
function niceStep(raw: number) {
  const p = 10 ** Math.floor(Math.log10(raw));
  const f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
}

/** 45.300.000 -> "45,3" ; 120.000.000 -> "120" (trieu dong). */
const million = (v: number) => {
  const m = v / 1e6;
  return m >= 10 ? String(Math.round(m)) : m.toFixed(1).replace(".", ",");
};

export default function RevenueChart({ monthly }: { monthly: Record<string, number> }) {
  const months = Array.from({ length: 12 }, (_, i) => monthly[String(i + 1)] ?? 0);
  const maxM = Math.max(...months) / 1e6;
  if (maxM <= 0) return <Empty icon="ph-chart-bar" title="Chưa có doanh thu trong năm">Lưu doanh thu ở màn Chứng từ để xem biểu đồ.</Empty>;

  const step = niceStep(maxM / 4);
  const top = Math.ceil(maxM / step) * step;            // dinh truc tung
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);

  return (
    <div className="rchart" role="img" aria-label="Doanh thu theo tháng, đơn vị triệu đồng">
      <div className="rchart-plot">
        {ticks.map((t) => (
          <div key={t} className="rchart-grid" style={{ bottom: `${(t / top) * 100}%` }}>
            <span>{t.toLocaleString("vi-VN")}</span>
          </div>
        ))}
        <div className="rchart-bars">
          {months.map((v, i) => (
            <div key={i} className="rchart-col" tabIndex={0} title={`T${i + 1}: ${vnd(v)}`} aria-label={`Tháng ${i + 1}: ${vnd(v)}`}>
              <div className="rchart-bar" style={{ height: `${(v / 1e6 / top) * 100}%` }}>
                {v > 0 && <span className="rchart-val">{million(v)}</span>}
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="rchart-x">{months.map((_, i) => <span key={i}>T{i + 1}</span>)}</div>
      <p className="rchart-cap">Trục tung: triệu ₫ · Trục hoành: tháng</p>
    </div>
  );
}
