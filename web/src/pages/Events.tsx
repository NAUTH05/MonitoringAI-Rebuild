import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { useApp } from "../App";
import { api, moduleLabels, reviewLabels, time, write } from "../api";
import { useResource } from "../hooks";
import { Badge, Empty, ErrorBox, EventDetail } from "../components";
import type { Camera, CameraEvent } from "../types";

export default function Events({ plates = false }: { plates?: boolean }) {
  const { user } = useApp();
  const [sp, setSp] = useSearchParams();
  const [message, setMessage] = useState("");
  const { data: cameras } = useResource<Camera[]>("/cameras", []);
  const query = new URLSearchParams(sp);
  query.delete("id");
  if (plates) query.set("module", "lpr");
  query.set("size", "20");
  const id = sp.get("id"),
    page = Math.max(1, Number(sp.get("page")) || 1),
    isTest = sp.get("is_test") === "true";
  const { data, error, refresh } = useResource<{
    items: CameraEvent[];
    total: number;
  }>("/events?" + query.toString(), { items: [], total: 0 }, id ? 0 : 3000);
  function change(key: string, value: string) {
    const next = new URLSearchParams(sp);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page" && key !== "id") next.set("page", "1");
    setSp(next, { replace: key === "plate" });
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">
            {plates ? "PHƯƠNG TIỆN / LƯỢT GHI NHẬN" : "TRUNG TÂM SỰ KIỆN"}
          </span>
          <h1>{plates ? "Tra cứu biển số" : "Sự kiện & xác minh"}</h1>
          <p>
            {plates
              ? "Tra cứu các lượt đọc và bằng chứng. Một lượt đọc không mặc định là vi phạm."
              : "Từ tín hiệu AI đến bằng chứng và kết quả xác minh."}
          </p>
        </div>
        {user.role !== "viewer" && (
          <button
            onClick={async () => {
              try {
                const body = Object.fromEntries(query);
                delete body.page;
                delete body.size;
                await write("/reports/exports", {
                  ...body,
                  is_test: isTest,
                  start: body.start ? Number(body.start) : null,
                  end: body.end ? Number(body.end) : null,
                });
                setMessage(
                  "Đã tạo tác vụ xuất CSV. Mở Báo cáo để tải khi hoàn tất.",
                );
              } catch (e) {
                setMessage((e as Error).message);
              }
            }}
          >
            <Download size={16} />
            Xuất CSV theo bộ lọc
          </button>
        )}
      </div>
      <ErrorBox message={error} />
      <div className={"dataset-switch " + (isTest ? "test" : "")}>
        <div>
          <b>
            {isTest
              ? "Đang xem dữ liệu thử nghiệm"
              : "Đang xem dữ liệu vận hành"}
          </b>
          <span>
            {isTest
              ? "Bao gồm chạy thử, video có sẵn và camera mô phỏng. Không nằm trong báo cáo thật."
              : "Không bao gồm sự kiện chạy thử, video có sẵn hoặc camera mô phỏng."}
          </span>
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={isTest}
            onChange={(e) => change("is_test", String(e.target.checked))}
          />
          Xem dữ liệu thử
        </label>
      </div>
      <section className="panel">
        <div className="filter-bar">
          <SlidersHorizontal size={16} />
          <select
            aria-label="Lọc camera"
            value={sp.get("camera_id") || ""}
            onChange={(e) => change("camera_id", e.target.value)}
          >
            <option value="">Tất cả camera</option>
            {cameras.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          {!plates && (
            <select
              aria-label="Lọc module"
              value={sp.get("module") || ""}
              onChange={(e) => change("module", e.target.value)}
            >
              <option value="">Tất cả module</option>
              {Object.entries(moduleLabels).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          )}
          <select
            aria-label="Lọc xác minh"
            value={sp.get("review") || ""}
            onChange={(e) => change("review", e.target.value)}
          >
            <option value="">Mọi kết quả</option>
            {Object.entries(reviewLabels).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <div className="search">
            <Search size={15} />
            <input
              aria-label="Tìm biển số"
              placeholder="Tìm biển số…"
              value={sp.get("plate") || ""}
              onChange={(e) => change("plate", e.target.value)}
            />
          </div>
          <label className="date-filter">
            Từ
            <input
              type="date"
              onChange={(e) =>
                change(
                  "start",
                  e.target.value
                    ? String(
                        new Date(e.target.value + "T00:00:00+07:00").getTime() /
                          1000,
                      )
                    : "",
                )
              }
            />
          </label>
          <label className="date-filter">
            Đến
            <input
              type="date"
              onChange={(e) =>
                change(
                  "end",
                  e.target.value
                    ? String(
                        new Date(e.target.value + "T23:59:59+07:00").getTime() /
                          1000,
                      )
                    : "",
                )
              }
            />
          </label>
        </div>
        {message && (
          <p className="inline-message" role="status">
            {message}
          </p>
        )}
        {data.items.length ? (
          <div className="table-scroll">
            <table className="events-table">
              <thead>
                <tr>
                  <th>Bằng chứng</th>
                  <th>Sự kiện / Camera</th>
                  <th>Thời điểm</th>
                  <th>Biển số</th>
                  <th>Xác minh</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.items.map((event) => (
                  <tr
                    key={event.id}
                    onClick={() => {
                      change("id", event.id);
                    }}
                    tabIndex={0}
                    onKeyDown={(e) =>
                      e.key === "Enter" && change("id", event.id)
                    }
                  >
                    <td>
                      {event.image_url ? (
                        <img
                          className="event-thumb"
                          src={event.image_url}
                          alt="Bằng chứng"
                        />
                      ) : (
                        <span className="muted">Không có ảnh</span>
                      )}
                    </td>
                    <td>
                      <b>{moduleLabels[event.module] || event.event_type}</b>
                      <small>
                        {event.camera_name}
                        {event.is_test ? " · THỬ NGHIỆM" : ""}
                      </small>
                    </td>
                    <td>{time(event.start)}</td>
                    <td>
                      <span className="plate">{event.plate || "—"}</span>
                    </td>
                    <td>
                      <Badge
                        tone={
                          event.review === "confirmed"
                            ? "success"
                            : event.review === "false_positive"
                              ? "warning"
                              : ""
                        }
                      >
                        {reviewLabels[event.review]}
                      </Badge>
                    </td>
                    <td>
                      <ChevronRight size={16} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty
            title={
              plates ? "Chưa có lượt đọc phù hợp" : "Không có sự kiện phù hợp"
            }
            description={
              isTest
                ? "Bật module chạy thử và vẽ vùng cho camera mô phỏng để kiểm tra luồng."
                : "Dữ liệu thử được tách riêng. Kiểm tra trạng thái camera và AI trước khi kết luận không có sự kiện."
            }
          />
        )}
        <div className="pagination">
          <span>
            {data.total} {plates ? "lượt ghi nhận" : "sự kiện"} · Thời gian Việt
            Nam (UTC+7)
          </span>
          <div>
            <button
              aria-label="Trang trước"
              disabled={page <= 1}
              onClick={() => change("page", String(page - 1))}
            >
              <ChevronLeft size={16} />
            </button>
            <span>
              {page} / {Math.max(1, Math.ceil(data.total / 20))}
            </span>
            <button
              aria-label="Trang sau"
              disabled={page * 20 >= data.total}
              onClick={() => change("page", String(page + 1))}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      </section>
      {id && (
        <EventDetail
          id={id}
          onClose={() => change("id", "")}
          onChanged={refresh}
          canReview={user.role !== "viewer"}
        />
      )}
    </>
  );
}
