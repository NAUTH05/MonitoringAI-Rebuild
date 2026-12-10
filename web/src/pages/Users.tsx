import { useState } from "react";
import { Plus } from "lucide-react";
import { useResource } from "../hooks";
import { write } from "../api";
import { Badge, ErrorBox, Modal } from "../components";
import type { Camera, User } from "../types";

export default function UsersPage() {
  const { data, refresh } = useResource<User[]>("/users", []);
  const { data: cameras } = useResource<Camera[]>("/cameras", []);
  const [open, setOpen] = useState(false),
    [error, setError] = useState(""),
    [scope, setScope] = useState("selected");
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">QUYỀN TRUY CẬP</span>
          <h1>Người dùng</h1>
          <p>
            Cấp rõ vai trò và phạm vi camera. Danh sách rỗng không có nghĩa là
            tất cả.
          </p>
        </div>
        <button className="primary" onClick={() => setOpen(true)}>
          <Plus size={16} />
          Thêm người dùng
        </button>
      </div>
      <section className="panel table-scroll">
        <table>
          <thead>
            <tr>
              <th>Tài khoản</th>
              <th>Vai trò</th>
              <th>Phạm vi camera</th>
              <th>Trạng thái</th>
            </tr>
          </thead>
          <tbody>
            {data.map((u) => (
              <tr key={u.id}>
                <td>{u.username}</td>
                <td>{u.role}</td>
                <td>
                  {u.role === "admin" || u.scope === "all"
                    ? "Tất cả"
                    : u.camera_ids.length
                      ? u.camera_ids.join(", ")
                      : "Chưa được cấp camera"}
                </td>
                <td>
                  <Badge tone="success">
                    {u.active ? "Hoạt động" : "Đã khóa"}
                  </Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {open && (
        <Modal title="Thêm người dùng" onClose={() => setOpen(false)}>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              try {
                await write("/users", {
                  username: form.get("username"),
                  password: form.get("password"),
                  role: form.get("role"),
                  scope,
                  camera_ids: form.getAll("camera_ids"),
                });
                setOpen(false);
                setError("");
                await refresh();
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            <ErrorBox message={error} />
            <label>
              Tên đăng nhập
              <input
                name="username"
                minLength={3}
                required
                autoComplete="off"
              />
            </label>
            <label>
              Mật khẩu
              <input
                type="password"
                name="password"
                minLength={10}
                required
                autoComplete="new-password"
              />
            </label>
            <label>
              Vai trò
              <select name="role">
                <option value="viewer">Chỉ xem</option>
                <option value="operator">Vận hành / xác minh / xuất</option>
                <option value="admin">Quản trị</option>
              </select>
            </label>
            <label>
              Phạm vi
              <select value={scope} onChange={(e) => setScope(e.target.value)}>
                <option value="selected">Chỉ camera được chọn</option>
                <option value="all">Tất cả camera</option>
              </select>
            </label>
            {scope === "selected" &&
              cameras.map((c) => (
                <label className="check" key={c.id}>
                  <input type="checkbox" name="camera_ids" value={c.id} />
                  {c.name}
                </label>
              ))}
            <div className="form-actions">
              <button type="button" onClick={() => setOpen(false)}>
                Hủy
              </button>
              <button className="primary">Tạo người dùng</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
