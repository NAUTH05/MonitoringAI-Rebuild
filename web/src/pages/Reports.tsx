import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Download, FileSpreadsheet } from "lucide-react";
import { useApp } from "../App";
import { moduleLabels, objectLabels, time, write } from "../api";
import { useResource } from "../hooks";
import { Badge, Empty, ErrorBox } from "../components";
import type { Camera } from "../types";

interface Summary {
  total: number;
  unread: number;
  by_module: Record<string, number>;
  by_label: Record<string, number>;
  by_review: Record<string, number>;
  by_day: Record<string, number>;
  reviewed: number;
  false_positive_rate: number | null;
  coverage_note: string;
}
interface Job {
  id: string;
  status: string;
  created: number;
  error: string;
  is_test: boolean;
}
export default function Reports() {
  const { user } = useApp();
  const [test, setTest] = useState(false),
    [camera, setCamera] = useState(""),
    [message, setMessage] = useState("");
  const query = "is_test=" + test + (camera ? "&camera_id=" + camera : "");
  const { data, error } = useResource<Summary | null>(
    "/reports/summary?" + query,
    null,
    4000,
  );
  const { data: cameras } = useResource<Camera[]>("/cameras", []);
  const { data: jobs, refresh } = useResource<Job[]>(
    "/reports/exports",
    [],
    3000,
  );
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">DỮ LIỆU & ĐỐI SOÁT</span>
          <h1>Báo cáo vận hành</h1>
          <p>Hiểu số liệu trong phạm vi dữ liệu đã thu nhận và xác minh.</p>
        </div>
        {user.role !== "viewer" && (
          <button
            className="primary"
            onClick={async () => {
              try {
                await write("/reports/exports", {
                  is_test: test,
                  camera_id: camera || null,
                });
                setMessage("Đã đưa vào hàng đợi xuất.");
                await refresh();
              } catch (e) {
                setMessage((e as Error).message);
              }
            }}
          >
            <Download size={16} />
            Tạo báo cáo CSV
          </button>
        )}
      </div>
      <ErrorBox message={error} />
      <div className="report-controls">
        <select
          aria-label="Camera báo cáo"
          value={camera}
          onChange={(e) => setCamera(e.target.value)}
        >
          <option value="">Tất cả camera được cấp</option>
          {cameras.map((c) => (
            <option value={c.id} key={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <label className="check">
          <input
            type="checkbox"
            checked={test}
            onChange={(e) => setTest(e.target.checked)}
          />
          Dữ liệu thử nghiệm
        </label>
        <Badge tone={test ? "warning" : "success"}>
          {test ? "Tách riêng dữ liệu thật" : "Dữ liệu vận hành"}
        </Badge>
      </div>
      {data && (
        <>
          <div className="stats">
            <div>
              <span>Tổng sự kiện</span>
              <strong>{data.total}</strong>
              <small>Trong bộ lọc hiện tại</small>
            </div>
            <div>
              <span>Chưa đọc</span>
              <strong>{data.unread}</strong>
              <small>Theo tài khoản hiện tại</small>
            </div>
            <div>
              <span>Đã xác nhận đúng</span>
              <strong>{data.by_review.confirmed || 0}</strong>
              <small>Do người vận hành xác minh</small>
            </div>
            <div>
              <span>Tỷ lệ báo nhầm</span>
              <strong>
                {data.false_positive_rate === null
                  ? "—"
                  : (data.false_positive_rate * 100).toFixed(1) + "%"}
              </strong>
              <small>Trên {data.reviewed} sự kiện đã kết luận</small>
            </div>
          </div>
          <div className="report-grid">
            <section className="panel">
              <div className="section-title">
                <h2>Sự kiện theo module</h2>
                <span>Bấm để xem dữ liệu tương ứng</span>
              </div>
              {Object.keys(data.by_module).length ? (
                <div className="module-summary">
                  {Object.entries(data.by_module).map(([key, n]) => (
                    <Link key={key} to={"/events?" + query + "&module=" + key}>
                      <span>{moduleLabels[key] || key}</span>
                      <strong>{n}</strong>
                      <ArrowUpRight size={17} />
                    </Link>
                  ))}
                </div>
              ) : (
                <Empty title="Chưa có dữ liệu" />
              )}
            </section>
            <section className="panel">
              <div className="section-title">
                <h2>Chất lượng số liệu</h2>
              </div>
              <div className="report-notes">
                {Object.keys(data.by_label).length > 0 && (
                  <>
                    <p>
                      <b>Lượt ghi nhận người/xe</b>
                    </p>
                    {Object.entries(data.by_label).map(([label, count]) => (
                      <p key={label}>
                        {objectLabels[label] || label}: <b>{count}</b>
                      </p>
                    ))}
                    <p>
                      Mỗi lượt theo track/vùng; không phải số đối tượng duy nhất
                      hoặc số vi phạm.
                    </p>
                  </>
                )}
                <p>
                  Chỉ số báo nhầm = số báo nhầm / (xác nhận đúng + báo nhầm).
                </p>
                <p>
                  Chưa xác minh và không đủ bằng chứng không nằm trong mẫu số.
                  Không dùng chỉ số này làm độ chính xác tổng thể của AI.
                </p>
                <p>{data.coverage_note}</p>
                <Link className="button" to="/system">
                  Kiểm tra camera & AI
                  <ArrowUpRight size={15} />
                </Link>
              </div>
            </section>
          </div>
        </>
      )}
      <section className="panel">
        <div className="section-title">
          <h2>
            <FileSpreadsheet size={18} />
            Tệp xuất của bạn
          </h2>
          <span>CSV · UTF-8 · Xử lý ở máy chủ</span>
        </div>
        {message && (
          <p role="status" className="inline-message">
            {message}
          </p>
        )}
        {jobs.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Tác vụ</th>
                  <th>Thời điểm</th>
                  <th>Bộ dữ liệu</th>
                  <th>Trạng thái</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {jobs.map((j) => (
                  <tr key={j.id}>
                    <td>{j.id.slice(0, 8)}</td>
                    <td>{time(j.created)}</td>
                    <td>{j.is_test ? "Thử nghiệm" : "Vận hành"}</td>
                    <td>
                      <Badge
                        tone={
                          j.status === "error"
                            ? "danger"
                            : j.status === "done"
                              ? "success"
                              : "warning"
                        }
                      >
                        {
                          (
                            {
                              pending: "Đang chờ",
                              running: "Đang xử lý",
                              done: "Sẵn sàng",
                              error: "Lỗi",
                            } as Record<string, string>
                          )[j.status]
                        }
                      </Badge>
                      {j.error && <small>{j.error}</small>}
                    </td>
                    <td>
                      {j.status === "done" && (
                        <a
                          className="button"
                          href={"/api/reports/exports/" + j.id + "/download"}
                        >
                          <Download size={15} />
                          Tải CSV
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty
            title="Chưa có tệp xuất"
            description="Tạo CSV theo bộ lọc tại đây hoặc từ danh sách sự kiện."
          />
        )}
      </section>
    </>
  );
}
