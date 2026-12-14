import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  CheckCircle2,
  FlaskConical,
  Plus,
  RefreshCw,
  Save,
  Trash2,
  Undo2,
} from "lucide-react";
import { useApp } from "../App";
import { api, objectLabels, time, write } from "../api";
import { confirmDiscard, useDirty, useResource } from "../hooks";
import { useZoneSnapshot } from "../snapshot";
import { Badge, ErrorBox, Video } from "../components";
import { CameraActions, CameraForm } from "./Cameras";
import type { Camera, Module, ModuleConfig, Schedule, Zone } from "../types";

function ModuleEditor({
  definition,
  config,
  camera,
  onSaved,
}: {
  definition: Module;
  config: ModuleConfig;
  camera: Camera;
  onSaved: () => void;
}) {
  const { system } = useApp();
  const [draft, setDraft] = useState(config),
    [message, setMessage] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const editable = (c: ModuleConfig) =>
    JSON.stringify([c.enabled, c.test_mode, c.zone_ids, c.schedule, c.params]);
  const dirty = editable(draft) !== editable(config);
  useDirty(camera.id + ":" + config.module, dirty);
  // Preserve local edits when another operator publishes a newer version.
  useEffect(() => {
    if (!dirty) setDraft(config);
  }, [config.version]);
  const state = system?.cameras[camera.id]?.modules[config.module];
  const zones = camera.zones.filter((z) =>
    definition.zone_kinds.includes(z.kind),
  );
  const schedule = draft.schedule;
  function setWindow(index: number, patch: Partial<Schedule>) {
    setDraft({
      ...draft,
      schedule: schedule.map((s, i) => (i === index ? { ...s, ...patch } : s)),
    });
  }
  return (
    <section className="module-editor">
      <div className="module-heading">
        <div>
          <h3>{definition.title}</h3>
          <p>{definition.description}</p>
        </div>
        <Badge
          tone={
            state?.state === "error"
              ? "danger"
              : state?.applied_version === config.version
                ? "success"
                : "warning"
          }
        >
          {state?.state === "error"
            ? "Lỗi áp dụng"
            : state?.applied_version === config.version
              ? state.state === "disabled"
                ? "Đã tắt"
                : state.state === "outside_schedule"
                  ? "Ngoài lịch"
                  : "Đã áp dụng v" + config.version
              : "Đã lưu · Chờ worker"}
        </Badge>
      </div>
      <ErrorBox message={error || state?.error || ""} />
      <div className="form-grid">
        <label className="check">
          <input
            type="checkbox"
            checked={draft.enabled}
            onChange={(e) => setDraft({ ...draft, enabled: e.target.checked })}
          />
          Bật module
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={draft.test_mode}
            disabled={camera.source_kind === "demo"}
            onChange={(e) =>
              setDraft({ ...draft, test_mode: e.target.checked })
            }
          />
          <FlaskConical size={15} />
          Chạy thử — tách dữ liệu thật
        </label>
      </div>
      <label>Vùng áp dụng — bắt buộc chọn rõ</label>
      {zones.length ? (
        <div className="zone-options">
          {zones.map((z) => (
            <label className="check" key={z.id}>
              <input
                type="checkbox"
                checked={draft.zone_ids.includes(z.id)}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    zone_ids: e.target.checked
                      ? [...draft.zone_ids, z.id]
                      : draft.zone_ids.filter((v) => v !== z.id),
                  })
                }
              />
              {z.name}
            </label>
          ))}
        </div>
      ) : (
        <p className="notice">
          Chưa có vùng phù hợp. Mở tab Vùng để vẽ{" "}
          {definition.zone_kinds.includes("polygon")
            ? "vùng đa giác"
            : "làn có mũi tên"}
          .
        </p>
      )}
      <div className="form-grid">
        {Object.entries(definition.schema.properties).map(([key, property]) => (
          <label key={key}>
            {property.title || key}
            {key === "severity" ? (
              <select
                value={draft.params[key] ?? "medium"}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    params: { ...draft.params, [key]: e.target.value },
                  })
                }
              >
                {["low", "medium", "high", "critical"].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            ) : property.enum ? (
              <select
                value={draft.params[key] ?? property.default ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    params: { ...draft.params, [key]: e.target.value },
                  })
                }
              >
                {property.enum.map((value) => (
                  <option key={value} value={value}>
                    {objectLabels[value] || value}
                  </option>
                ))}
              </select>
            ) : (
              <input
                type="number"
                min={property.minimum}
                max={property.maximum}
                step={property.type === "integer" ? 1 : "any"}
                value={draft.params[key] ?? property.default ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    params: { ...draft.params, [key]: Number(e.target.value) },
                  })
                }
              />
            )}
          </label>
        ))}
      </div>
      <details className="schedule">
        <summary>
          Lịch hoạt động{" "}
          <span>
            {schedule.length ? schedule.length + " khung giờ" : "24/7"}
          </span>
        </summary>
        <p className="small">
          Giờ Việt Nam (UTC+7). Khung qua đêm thuộc ngày bắt đầu; giờ bắt đầu
          bằng kết thúc nghĩa là cả ngày.
        </p>
        {schedule.map((s, i) => (
          <div className="schedule-row" key={i}>
            <div className="day-options">
              {["T2", "T3", "T4", "T5", "T6", "T7", "CN"].map((d, n) => (
                <label key={d}>
                  <input
                    type="checkbox"
                    checked={s.days.includes(n + 1)}
                    onChange={(e) =>
                      setWindow(i, {
                        days: e.target.checked
                          ? [...s.days, n + 1]
                          : s.days.filter((day) => day !== n + 1),
                      })
                    }
                  />
                  {d}
                </label>
              ))}
            </div>
            <input
              aria-label="Giờ bắt đầu"
              type="time"
              value={s.start}
              onChange={(e) => setWindow(i, { start: e.target.value })}
            />
            <span>→</span>
            <input
              aria-label="Giờ kết thúc"
              type="time"
              value={s.end}
              onChange={(e) => setWindow(i, { end: e.target.value })}
            />
            <button
              className="icon"
              aria-label="Xóa lịch"
              onClick={() =>
                setDraft({
                  ...draft,
                  schedule: schedule.filter((_, n) => n !== i),
                })
              }
            >
              <Trash2 size={16} />
            </button>
          </div>
        ))}
        <button
          onClick={() =>
            setDraft({
              ...draft,
              schedule: [
                ...schedule,
                { days: [1, 2, 3, 4, 5, 6, 7], start: "22:00", end: "06:00" },
              ],
            })
          }
        >
          <Plus size={15} />
          Thêm khung giờ
        </button>
      </details>
      <div className="form-actions">
        <span className="small" role="status">
          {message}
        </span>
        <button
          className="primary"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setError("");
            try {
              const saved = await write<ModuleConfig>(
                "/cameras/" + camera.id + "/modules/" + config.module,
                {
                  enabled: draft.enabled,
                  test_mode: draft.test_mode,
                  zone_ids: draft.zone_ids,
                  schedule: draft.schedule,
                  params: draft.params,
                  expected_version: draft.version,
                },
                "PUT",
              );
              setDraft(saved);
              setMessage("Đã lưu cấu hình v" + saved.version + ".");
              onSaved();
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <Save size={16} />
          Lưu và áp dụng
        </button>
      </div>
    </section>
  );
}

function ZoneEditor({
  camera,
  onSaved,
}: {
  camera: Camera;
  onSaved: () => void;
}) {
  const [zones, setZones] = useState<Zone[]>(camera.zones),
    [draft, setDraft] = useState<Zone | null>(null),
    [phase, setPhase] = useState<"points" | "arrow" | "done">("points"),
    [error, setError] = useState(""),
    [dirty, setDirty] = useState(false);
  const background = useZoneSnapshot(camera.id, camera.enabled);
  const ready = camera.enabled && background.ready;
  useEffect(() => {
    if (!dirty) setZones(camera.zones);
  }, [camera.version]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty || draft) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, draft]);
  const shown = [
    ...zones.filter((z) => z.id !== draft?.id),
    ...(draft ? [draft] : []),
  ];
  useDirty(camera.id + ":zones", dirty || !!draft);
  function start(kind: Zone["kind"]) {
    if (draft && !confirm("Bỏ phần vùng đang vẽ?")) return;
    setDraft({
      id: "z-" + Date.now().toString(36),
      name: "Vùng " + (zones.length + 1),
      kind,
      points: [],
      direction: [],
    });
    setPhase("points");
  }
  return (
    <>
      <div className="zone-toolbar">
        <div>
          {(["polygon", "line", "lane"] as const).map((kind) => (
            <button key={kind} disabled={!ready} onClick={() => start(kind)}>
              +{" "}
              {kind === "polygon"
                ? "Vùng"
                : kind === "line"
                  ? "Vạch"
                  : "Làn + hướng"}
            </button>
          ))}
        </div>
        <button
          onClick={background.refresh}
          disabled={!camera.enabled || (!ready && !background.error)}
        >
          <RefreshCw size={15} />
          Ảnh nền mới
        </button>
      </div>
      <div className="zone-layout">
        <div>
          <div className="zone-canvas" data-ready={!!ready}>
            {background.url && (
              <img
                key={background.url}
                src={background.url}
                alt="Ảnh camera để vẽ vùng"
                onLoad={(e) => background.decoded(e.currentTarget, true)}
                onError={(e) => background.decoded(e.currentTarget, false)}
              />
            )}
            {!ready && (
              <div
                className="zone-status"
                role={background.error ? "alert" : "status"}
              >
                <span>{background.error || "Đang tải ảnh nền camera…"}</span>
                {background.error && camera.enabled && (
                  <button onClick={background.refresh}>
                    <RefreshCw size={15} /> Thử lại
                  </button>
                )}
              </div>
            )}
            <svg
              viewBox="0 0 1000 1000"
              preserveAspectRatio="none"
              onClick={(e) => {
                if (!ready || !draft || phase === "done") return;
                const rect = e.currentTarget.getBoundingClientRect();
                if (rect.width <= 0 || rect.height <= 0) return;
                const point = [
                  Math.max(
                    0,
                    Math.min(1, (e.clientX - rect.left) / rect.width),
                  ),
                  Math.max(
                    0,
                    Math.min(1, (e.clientY - rect.top) / rect.height),
                  ),
                ];
                if (phase === "points")
                  setDraft({ ...draft, points: [...draft.points, point] });
                else {
                  const direction = [...draft.direction, point];
                  setDraft({ ...draft, direction });
                  if (direction.length === 2) setPhase("done");
                }
              }}
            >
              <defs>
                <marker
                  id="arrow"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="#f4c67f" />
                </marker>
              </defs>
              {shown.map((z) => (
                <g key={z.id}>
                  <polyline
                    points={
                      z.points
                        .map((p) => p.map((n) => n * 1000).join(","))
                        .join(" ") +
                      (z.kind !== "line" && z !== draft
                        ? " " + z.points[0]?.map((n) => n * 1000).join(",")
                        : "")
                    }
                    fill={z.kind === "line" ? "none" : "#75d6c51a"}
                    stroke="#75d6c5"
                    strokeWidth="4"
                    vectorEffect="non-scaling-stroke"
                  />
                  {z.points.map((p, i) => (
                    <circle
                      key={i}
                      cx={p[0] * 1000}
                      cy={p[1] * 1000}
                      r={6}
                      fill="#d8f6ee"
                    />
                  ))}
                  {z.direction.length === 2 && (
                    <line
                      x1={z.direction[0][0] * 1000}
                      y1={z.direction[0][1] * 1000}
                      x2={z.direction[1][0] * 1000}
                      y2={z.direction[1][1] * 1000}
                      stroke="#f4c67f"
                      strokeWidth="5"
                      markerEnd="url(#arrow)"
                    />
                  )}
                </g>
              ))}
            </svg>
          </div>
          <p className="small">
            {!draft
              ? "Chọn loại vùng để bắt đầu."
              : phase === "points"
                ? "Bấm lên ảnh để thêm điểm, sau đó chọn Xong điểm."
                : phase === "arrow"
                  ? "Bấm hai điểm theo hướng được phép: gốc → ngọn."
                  : "Đặt tên rồi chọn Giữ vùng; cuối cùng Lưu tất cả vùng."}
          </p>
        </div>
        <section className="zone-list">
          {draft && (
            <>
              <label>
                Tên vùng
                <input
                  value={draft.name}
                  onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                />
              </label>
              <div className="toolbar-actions">
                {phase === "points" && (
                  <>
                    <button
                      onClick={() =>
                        setDraft({
                          ...draft,
                          points: draft.points.slice(0, -1),
                        })
                      }
                    >
                      <Undo2 size={14} />
                    </button>
                    <button
                      onClick={() => {
                        if (
                          draft.points.length < (draft.kind === "line" ? 2 : 3)
                        )
                          return setError("Chưa đủ điểm");
                        if (draft.kind === "line" && draft.points.length !== 2)
                          return setError("Vạch chỉ gồm hai điểm");
                        setError("");
                        setPhase(draft.kind === "lane" ? "arrow" : "done");
                      }}
                    >
                      Xong điểm
                    </button>
                  </>
                )}
                {phase === "done" && (
                  <button
                    onClick={() => {
                      setZones([
                        ...zones.filter((z) => z.id !== draft.id),
                        draft,
                      ]);
                      setDraft(null);
                      setDirty(true);
                    }}
                  >
                    Giữ vùng
                  </button>
                )}
                <button onClick={() => setDraft(null)}>Hủy vẽ</button>
              </div>
            </>
          )}
          {zones.map((z) => (
            <div className="zone-item" key={z.id}>
              <button
                onClick={() => {
                  setDraft({ ...z });
                  setPhase("done");
                }}
              >
                {z.name}
                <small>{z.kind}</small>
              </button>
              <button
                className="icon"
                aria-label={"Xóa " + z.name}
                onClick={() => {
                  if (confirm("Xóa vùng " + z.name + "?")) {
                    setZones(zones.filter((v) => v.id !== z.id));
                    setDirty(true);
                  }
                }}
              >
                <Trash2 size={15} />
              </button>
            </div>
          ))}
          <ErrorBox message={error} />
          <button
            className="primary"
            disabled={!dirty || !!draft}
            onClick={async () => {
              try {
                await write(
                  "/cameras/" + camera.id + "/zones",
                  { zones, expected_version: camera.version },
                  "PUT",
                );
                setDirty(false);
                setError("");
                onSaved();
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            <Save size={16} />
            Lưu tất cả vùng
          </button>
          {dirty && <Badge tone="warning">Có thay đổi chưa lưu</Badge>}
        </section>
      </div>
    </>
  );
}

export default function CameraConfig() {
  const navigate = useNavigate();
  const { id } = useParams();
  const { system } = useApp();
  const {
    data: camera,
    error,
    refresh,
  } = useResource<Camera | null>("/cameras/" + id, null, 4000);
  const { data: definitions } = useResource<Module[]>("/modules", []);
  const { data: configs, refresh: refreshConfigs } = useResource<
    ModuleConfig[]
  >("/cameras/" + id + "/modules", [], 3000);
  const { data: history, refresh: refreshHistory } = useResource<
    { id: string; action: string; at: number; data: unknown }[]
  >("/cameras/" + id + "/history", []);
  const [tab, setTab] = useState("modules"),
    [edit, setEdit] = useState(false),
    [probe, setProbe] = useState("");
  if (!camera || camera.id !== id)
    return <ErrorBox message={error || "Đang tải camera…"} />;
  return (
    <>
      <Link className="back-link" to="/cameras">
        <ArrowLeft size={15} />
        Danh sách camera
      </Link>
      <div className="page-heading">
        <div>
          <span className="eyebrow">CẤU HÌNH THIẾT BỊ / {camera.id}</span>
          <h1>
            {camera.name}
            {camera.source_kind === "demo" && (
              <Badge tone="warning">Mô phỏng</Badge>
            )}
          </h1>
          <p>
            {camera.area || "Chưa gán khu vực"} ·{" "}
            {camera.fps ? camera.fps + " FPS AI tối đa" : "FPS AI theo nguồn"} ·
            Camera v{camera.version}
          </p>
        </div>
        <button
          onClick={async () => {
            try {
              const r = await write<{ state: string; message: string }>(
                "/cameras/" + id + "/probe",
                {},
              );
              setProbe(r.message || r.state);
            } catch (e) {
              setProbe((e as Error).message);
            }
          }}
        >
          <RefreshCw size={16} />
          Kiểm tra nguồn
        </button>
      </div>
      {camera.runtime.gateway_error && (
        <div className="notice">{camera.runtime.gateway_error}</div>
      )}
      {probe && <div className="notice">{probe}</div>}
      <CameraActions
        camera={camera}
        onChanged={refresh}
        onDeleted={() => navigate("/cameras")}
      />
      <div className="tabs">
        {[
          ["modules", "Module AI"],
          ["zones", "Vùng"],
          ["info", "Thông tin"],
          ["history", "Lịch sử thay đổi"],
        ].map(([key, label]) => (
          <button
            className={tab === key ? "active" : ""}
            key={key}
            onClick={() => {
              if (key === tab || confirmDiscard()) setTab(key);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <section className="panel config-panel">
        {tab === "modules" && (
          <div className="config-layout">
            <div>
              {definitions.map((d) => {
                const c = configs.find((c) => c.module === d.name);
                return c ? (
                  <ModuleEditor
                    key={d.name}
                    definition={d}
                    config={c}
                    camera={camera}
                    onSaved={() => {
                      void refreshConfigs();
                      void refreshHistory();
                    }}
                  />
                ) : null;
              })}
            </div>
            <aside className="config-preview">
              <Video camera={camera} system={system} />
              <div className="notice">
                <FlaskConical size={18} />
                <span>
                  Video local và RTSP ghi sự kiện vận hành. Mỗi module cần vùng
                  đúng loại; cấu hình chỉ có hiệu lực khi worker xác nhận.
                </span>
              </div>
              <Link
                className="button"
                to={
                  "/events?camera_id=" +
                  camera.id +
                  "&is_test=" +
                  (camera.source_kind === "demo")
                }
              >
                Xem sự kiện
              </Link>
            </aside>
          </div>
        )}
        {tab === "zones" && (
          <ZoneEditor
            key={camera.id}
            camera={camera}
            onSaved={() => {
              void refresh();
              void refreshHistory();
            }}
          />
        )}
        {tab === "info" && (
          <div>
            <h2>Thông tin kết nối</h2>
            <div className="metadata">
              <span>
                Luồng chính<b>{camera.main_display || "Nguồn mô phỏng"}</b>
              </span>
              <span>
                Luồng phụ<b>{camera.sub_display || "Dùng chung luồng chính"}</b>
              </span>
              <span>
                Bằng chứng
                <b>Ảnh và clip H.264 lấy mẫu từ nguồn khi có sự kiện</b>
              </span>
            </div>
            <button onClick={() => setEdit(true)}>Chỉnh sửa thông tin</button>
          </div>
        )}
        {tab === "history" && (
          <>
            <h2>Nhật ký thay đổi</h2>
            {history.map((h) => (
              <details className="history" key={h.id}>
                <summary>
                  {time(h.at)} · {h.action}
                </summary>
                <pre>{JSON.stringify(h.data, null, 2)}</pre>
              </details>
            ))}
          </>
        )}
      </section>
      {edit && (
        <CameraForm
          camera={camera}
          onClose={() => setEdit(false)}
          onSaved={() => {
            void refresh();
            void refreshHistory();
          }}
        />
      )}
    </>
  );
}
