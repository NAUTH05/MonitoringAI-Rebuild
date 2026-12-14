import { useState } from "react";
import { Plus, Send, ShieldCheck } from "lucide-react";
import { api, moduleLabels, time, write } from "../api";
import { useResource } from "../hooks";
import { useApp } from "../App";
import { Badge, Empty, ErrorBox, Modal } from "../components";
import type { Camera } from "../types";

interface Bot {
  id: string;
  name: string;
  enabled: boolean;
  verified: boolean;
  username: string;
  has_token: boolean;
  chat_ids: string[];
  scope: string;
  camera_ids: string[];
  modules: string[];
  min_severity: string;
  cooldown: number;
  error: string;
}
interface Delivery {
  id: string;
  bot_id: string;
  event_id: string;
  chat_id: string;
  status: string;
  photo_status: string;
  video_status: string;
  attempts: number;
  created_at: number;
  error: string;
}
const status: Record<string, string> = {
  pending: "Chờ gửi",
  retry: "Chờ gửi lại",
  sending: "Đang gửi",
  waiting_video: "Đã gửi ảnh · Chờ video",
  sent: "Đã gửi",
  partial: "Chỉ gửi được ảnh",
  text_only: "Chỉ gửi được văn bản",
  unknown: "Chưa xác nhận được kết quả gửi",
  failed: "Gửi lỗi",
  skipped: "Bỏ qua",
  not_requested: "Không yêu cầu",
};

function BotForm({
  bot,
  cameras,
  onClose,
  onSaved,
}: {
  bot?: Bot;
  cameras: Camera[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [scope, setScope] = useState(bot?.scope || "selected");
  return (
    <Modal
      title={bot ? "Cấu hình bot Telegram" : "Thêm bot Telegram"}
      onClose={onClose}
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          const f = new FormData(e.currentTarget);
          try {
            await write(
              "/telegram/bots" + (bot ? "/" + bot.id : ""),
              {
                name: f.get("name"),
                token: f.get("token") || "",
                enabled: f.get("enabled") === "on",
                chat_ids: String(f.get("chat_ids") || "")
                  .split(/[\s,;]+/)
                  .filter(Boolean),
                scope,
                camera_ids: f.getAll("camera"),
                modules: f.getAll("module"),
                min_severity: f.get("min_severity"),
                cooldown: Number(f.get("cooldown")),
              },
              bot ? "PUT" : "POST",
            );
            onSaved();
            onClose();
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <ErrorBox message={error} />
        <div className="notice">
          1. Lưu token → 2. Xác thực bot → 3. Lưu Chat ID và quy tắc → 4. Gửi
          thử → 5. Bật gửi tự động.
        </div>
        <label>
          Tên bot
          <input
            name="name"
            required
            maxLength={100}
            defaultValue={bot?.name}
          />
        </label>
        <label>
          Bot token
          <input
            name="token"
            type="password"
            autoComplete="new-password"
            required={!bot}
            placeholder={
              bot?.has_token
                ? "Đã lưu mã hóa · để trống để giữ"
                : "Token từ @BotFather"
            }
          />
        </label>
        <label>
          Chat ID nhận cảnh báo
          <textarea
            name="chat_ids"
            rows={2}
            defaultValue={bot?.chat_ids.join("\n")}
            placeholder="123456789 hoặc -1001234567890"
          />
        </label>
        <p className="small">
          Người nhận cần nhấn Start với bot hoặc thêm bot vào nhóm. Mỗi ID một
          dòng; các đích được lưu sẽ nhận tin khi bấm Gửi thử.
        </p>
        <label>
          Phạm vi camera
          <select value={scope} onChange={(e) => setScope(e.target.value)}>
            <option value="selected">Các camera được chọn</option>
            <option value="all">Tất cả camera</option>
          </select>
        </label>
        {scope === "selected" && (
          <div className="zone-options">
            {cameras
              .filter((c) => c.source_kind === "rtsp")
              .map((c) => (
                <label key={c.id} className="check">
                  <input
                    type="checkbox"
                    name="camera"
                    value={c.id}
                    defaultChecked={bot?.camera_ids.includes(c.id)}
                  />
                  {c.name}
                </label>
              ))}
          </div>
        )}
        <label>Loại cảnh báo</label>
        <div className="zone-options">
          {Object.entries(moduleLabels).map(([key, label]) => (
            <label className="check" key={key}>
              <input
                type="checkbox"
                name="module"
                value={key}
                defaultChecked={bot?.modules.includes(key)}
              />
              {label}
            </label>
          ))}
        </div>
        <div className="form-grid">
          <label>
            Mức độ tối thiểu
            <select
              name="min_severity"
              defaultValue={bot?.min_severity || "high"}
            >
              {["low", "medium", "high", "critical"].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label>
            Chống lặp mỗi camera/module (giây)
            <input
              name="cooldown"
              type="number"
              min={5}
              max={86400}
              defaultValue={bot?.cooldown || 30}
            />
          </label>
        </div>
        <label className="check">
          <input
            type="checkbox"
            name="enabled"
            defaultChecked={bot?.enabled}
            disabled={!bot?.verified}
          />
          Bật gửi tự động (cần xác thực trước)
        </label>
        <div className="form-actions">
          <button type="button" onClick={onClose}>
            Hủy
          </button>
          <button className="primary" disabled={busy}>
            Lưu cấu hình
          </button>
        </div>
      </form>
    </Modal>
  );
}

export default function TelegramPage() {
  const { system } = useApp();
  const {
    data: bots,
    error,
    refresh,
  } = useResource<Bot[]>("/telegram/bots", [], 4000);
  const { data: cameras } = useResource<Camera[]>("/cameras", []);
  const { data: deliveries, refresh: refreshLogs } = useResource<Delivery[]>(
    "/telegram/deliveries",
    [],
    3000,
  );
  const [edit, setEdit] = useState<Bot | null | undefined>(),
    [actionError, setActionError] = useState(""),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState("");
  async function action(bot: Bot, kind: string) {
    if (
      kind === "test" &&
      !window.confirm(
        "Gửi tin nhắn kiểm tra tới tất cả Chat ID đã lưu của " + bot.name + "?",
      )
    )
      return;
    if (
      kind === "delete" &&
      !window.confirm("Xóa bot " + bot.name + "? Nhật ký đã gửi vẫn được giữ.")
    )
      return;
    setBusy(bot.id);
    setActionError("");
    setMessage("");
    try {
      if (kind === "delete")
        await api("/telegram/bots/" + bot.id, { method: "DELETE" });
      else if (kind === "verify") {
        const result = await write<Bot>(
          "/telegram/bots/" + bot.id + "/verify",
          {},
        );
        if (!result.verified) throw new Error(result.error);
        setMessage("Đã xác thực @" + result.username);
      } else {
        const result = await write<{
          results: { chat_id: string; status: string; error: string }[];
        }>("/telegram/bots/" + bot.id + "/test", {});
        setMessage(
          result.results
            .map(
              (r) =>
                r.chat_id +
                ": " +
                (status[r.status] || r.status) +
                (r.error ? " · " + r.error : ""),
            )
            .join("; "),
        );
      }
      void refresh();
      void refreshLogs();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">KÊNH CẢNH BÁO</span>
          <h1>Telegram</h1>
          <p>Gửi ảnh và clip bằng chứng tới những đích nhận đã cấu hình.</p>
          {system?.telegram_worker_online != null && (
            <Badge tone={system.telegram_worker_online ? "success" : "danger"}>
              {system.telegram_worker_online
                ? "Hàng đợi đang chạy"
                : "Hàng đợi đã dừng"}
            </Badge>
          )}
        </div>
        <button className="primary" onClick={() => setEdit(null)}>
          <Plus size={17} />
          Thêm bot
        </button>
      </div>
      <ErrorBox message={error || actionError} />
      {message && (
        <div className="notice" role="status">
          {message}
        </div>
      )}
      <div className="notice muted">
        Cảnh báo vận hành từ RTSP và video file gửi ảnh, sau đó gửi clip MP4
        không âm thanh. Nếu thiếu ảnh, bot có thể gửi văn bản. Sự kiện thử và mô
        phỏng không tự gửi.
      </div>
      <div className="bot-grid">
        {bots.map((bot) => (
          <section className="panel bot-card" key={bot.id}>
            <div className="section-title">
              <h2>{bot.name}</h2>
              <Badge tone={bot.enabled ? "success" : "warning"}>
                {bot.enabled ? "Đang bật" : "Đã tắt"}
              </Badge>
            </div>
            <p>
              {bot.verified
                ? "Đã xác thực @" + bot.username
                : "Chưa xác thực token"}
            </p>
            <p>
              {bot.chat_ids.length} đích nhận ·{" "}
              {bot.scope === "all"
                ? "Tất cả camera"
                : bot.camera_ids.length + " camera"}
            </p>
            <p>
              {bot.modules.map((m) => moduleLabels[m]).join(", ") ||
                "Chưa chọn cảnh báo"}
            </p>
            <ErrorBox message={bot.error} />
            <p>
              Chỉ gửi từ mức <b>{bot.min_severity}</b> · Chống lặp{" "}
              {bot.cooldown} giây
            </p>
            <div className="toolbar-actions">
              <button disabled={!!busy} onClick={() => setEdit(bot)}>
                Cấu hình
              </button>
              <button
                disabled={!!busy}
                onClick={() => void action(bot, "verify")}
              >
                <ShieldCheck size={15} />
                Xác thực
              </button>
              <button
                disabled={!!busy || !bot.verified || !bot.chat_ids.length}
                onClick={() => void action(bot, "test")}
              >
                <Send size={15} />
                Gửi thử
              </button>
              <button
                disabled={!!busy}
                className="danger-button"
                onClick={() => void action(bot, "delete")}
              >
                Xóa
              </button>
            </div>
          </section>
        ))}
      </div>
      {!bots.length && (
        <section className="panel">
          <Empty
            title="Chưa có bot Telegram"
            description="Thêm bot, xác thực và cấu hình đích nhận trước khi bật gửi cảnh báo."
          />
        </section>
      )}
      <section className="panel">
        <div className="section-title">
          <h2>Nhật ký gửi gần nhất</h2>
          <span>100 lượt gần nhất</span>
        </div>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Thời gian / Bot</th>
                <th>Chat / Sự kiện</th>
                <th>Kết quả</th>
                <th>Ảnh / Video</th>
                <th>Chi tiết</th>
              </tr>
            </thead>
            <tbody>
              {deliveries.map((d) => (
                <tr key={d.id}>
                  <td>
                    {time(d.created_at)}
                    <small>
                      {bots.find((b) => b.id === d.bot_id)?.name ||
                        "Bot đã xóa"}
                    </small>
                  </td>
                  <td>
                    {d.chat_id}
                    <small>
                      {d.event_id.startsWith("connection-test")
                        ? "Kiểm tra kết nối"
                        : d.event_id}
                    </small>
                  </td>
                  <td>
                    <Badge
                      tone={
                        d.status === "sent"
                          ? "success"
                          : ["failed", "partial"].includes(d.status)
                            ? "danger"
                            : "warning"
                      }
                    >
                      {status[d.status] || d.status}
                    </Badge>
                  </td>
                  <td>
                    {status[d.photo_status] || d.photo_status} /{" "}
                    {status[d.video_status] || d.video_status}
                  </td>
                  <td>{d.error || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!deliveries.length && (
            <p className="report-notes">Chưa có lượt gửi.</p>
          )}
        </div>
      </section>
      {edit !== undefined && (
        <BotForm
          bot={edit || undefined}
          cameras={cameras}
          onClose={() => setEdit(undefined)}
          onSaved={refresh}
        />
      )}
    </>
  );
}
