import { createContext, useContext, useEffect, useState } from "react";
import {
  BrowserRouter,
  NavLink,
  Navigate,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";
import {
  Activity,
  ArrowUpRight,
  Bell,
  Camera,
  ChartNoAxesCombined,
  ChevronRight,
  LogOut,
  ScanLine,
  Search,
  Settings2,
  ShieldCheck,
  Users,
  Video,
} from "lucide-react";
import { api, setCsrf, write } from "./api";
import { confirmDiscard, useResource } from "./hooks";
import { ErrorBox } from "./components";
import type { System, User } from "./types";
import Live from "./pages/Live";
import Cameras from "./pages/Cameras";
import CameraConfig from "./pages/CameraConfig";
import Events from "./pages/Events";
import Reports from "./pages/Reports";
import SystemPage from "./pages/System";
import UsersPage from "./pages/Users";
import TelegramPage from "./pages/Telegram";

const Context = createContext<{ user: User; system: System | null }>({
  user: null!,
  system: null,
});
export const useApp = () => useContext(Context);

function Login({
  setup,
  onLogin,
}: {
  setup: boolean;
  onLogin: (user: User) => void;
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <div className="auth">
      <section className="auth-story">
        <div className="brand">
          <ScanLine /> AI MONITORING
        </div>
        <span className="eyebrow">LOCAL INTELLIGENCE / 01</span>
        <h1>
          Quan sát rõ hơn.
          <br />
          Phản hồi kịp thời.
        </h1>
        <p>
          Một không gian vận hành cho camera, quy tắc AI và bằng chứng. Dữ liệu
          được xử lý tại máy chủ của bạn.
        </p>
        <div className="auth-grid">
          <ShieldCheck />
          <span>Chạy tại chỗ</span>
          <Activity />
          <span>Giám sát có ngữ cảnh</span>
        </div>
        <small>CAMERA OPERATIONS WORKSPACE</small>
      </section>
      <section className="auth-form">
        <span className="eyebrow">
          {setup ? "THIẾT LẬP LẦN ĐẦU" : "CHÀO MỪNG TRỞ LẠI"}
        </span>
        <h2>{setup ? "Tạo tài khoản quản trị" : "Đăng nhập hệ thống"}</h2>
        <p>
          {setup
            ? "Bạn tự đặt tài khoản. Hệ thống không có mật khẩu mặc định."
            : "Tiếp tục vào không gian giám sát của bạn."}
        </p>
        <ErrorBox message={error} />
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            const form = new FormData(e.currentTarget);
            try {
              const result = await write<{ user: User; csrf: string }>(
                "/auth/" + (setup ? "setup" : "login"),
                {
                  username: form.get("username"),
                  password: form.get("password"),
                },
              );
              setCsrf(result.csrf);
              onLogin(result.user);
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Tên đăng nhập
            <input
              name="username"
              required
              minLength={setup ? 3 : 1}
              autoComplete="username"
              placeholder="Tên đăng nhập của bạn"
            />
          </label>
          <label>
            Mật khẩu
            <input
              name="password"
              type="password"
              required
              minLength={setup ? 10 : 1}
              autoComplete={setup ? "new-password" : "current-password"}
              placeholder={setup ? "Tối thiểu 10 ký tự" : "Nhập mật khẩu"}
            />
          </label>
          <button className="primary" disabled={busy}>
            {busy
              ? "Đang xử lý…"
              : setup
                ? "Tạo tài khoản và bắt đầu"
                : "Vào không gian giám sát"}
            <ArrowUpRight size={18} />
          </button>
        </form>
        <small>Phiên đăng nhập được bảo vệ bằng cookie HttpOnly.</small>
      </section>
    </div>
  );
}

function Shell({ user, onLogout }: { user: User; onLogout: () => void }) {
  const { data: system } = useResource<System | null>("/system", null, 2000);
  const nav = useNavigate();
  const items = [
    ["/live", Video, "Giám sát"],
    ["/events", Bell, "Sự kiện"],
    ["/plates", Search, "Biển số"],
    ["/reports", ChartNoAxesCombined, "Báo cáo"],
    ...(user.role === "admin"
      ? ([
          ["/cameras", Camera, "Camera & AI"],
          ["/telegram", Bell, "Telegram"],
        ] as const)
      : []),
    ["/system", Activity, "Hệ thống"],
    ...(user.role === "admin"
      ? ([["/users", Users, "Người dùng"]] as const)
      : []),
  ] as const;
  return (
    <Context.Provider value={{ user, system }}>
      <div
        className="workspace"
        onClickCapture={(e) => {
          const link = (e.target as HTMLElement).closest?.("a[href]");
          if (link && !confirmDiscard()) {
            e.preventDefault();
            e.stopPropagation();
          }
        }}
      >
        <aside className="sidebar">
          <NavLink to="/live" className="brand">
            <ScanLine size={25} />
            <span>
              AI MONITORING<small>LOCAL OPERATIONS</small>
            </span>
          </NavLink>
          <div className="workspace-name">
            <span className="live-dot" />
            <div>
              Không gian local<small>Máy chủ tại chỗ</small>
            </div>
            <ChevronRight size={14} />
          </div>
          <span className="nav-label">KHÔNG GIAN LÀM VIỆC</span>
          <nav>
            {items.map(([to, Icon, label]) => (
              <NavLink key={to} to={to}>
                <Icon size={18} />
                {label}
                {to === "/live" && <span className="nav-badge">LIVE</span>}
              </NavLink>
            ))}
          </nav>
          <div className="sidebar-bottom">
            <div className="local-health">
              <ShieldCheck size={18} />
              <div>
                Lưu trữ tại chỗ
                <small>
                  {system?.worker_online
                    ? "Worker đang hoạt động"
                    : "Đang kiểm tra worker"}
                </small>
              </div>
            </div>
            <button
              className="profile"
              onClick={async () => {
                await write("/auth/logout", {});
                onLogout();
                nav("/live");
              }}
            >
              <span className="avatar">{user.username[0].toUpperCase()}</span>
              <span>
                {user.username}
                <small>
                  {user.role === "admin"
                    ? "Quản trị viên"
                    : user.role === "operator"
                      ? "Vận hành"
                      : "Chỉ xem"}
                </small>
              </span>
              <LogOut size={16} />
            </button>
          </div>
        </aside>
        <div className="content">
          <header className="topbar">
            <span>
              <span className="muted">Workspace</span>
              <ChevronRight size={13} /> Giám sát AI
            </span>
            <div>
              <span
                className={
                  "health-indicator " + (system?.worker_online ? "ok" : "")
                }
              />
              {system?.worker_online ? "Worker kết nối" : "Chờ worker"}
              <span className="top-divider" /> LOCAL <ShieldCheck size={15} />
            </div>
          </header>
          <main>
            <Routes>
              <Route path="/live" element={<Live />} />
              <Route
                path="/cameras"
                element={
                  user.role === "admin" ? <Cameras /> : <Navigate to="/live" />
                }
              />
              <Route
                path="/cameras/:id"
                element={
                  user.role === "admin" ? (
                    <CameraConfig />
                  ) : (
                    <Navigate to="/live" />
                  )
                }
              />
              <Route path="/events" element={<Events />} />
              <Route path="/plates" element={<Events plates />} />
              <Route path="/reports" element={<Reports />} />
              <Route path="/system" element={<SystemPage />} />
              <Route
                path="/telegram"
                element={
                  user.role === "admin" ? (
                    <TelegramPage />
                  ) : (
                    <Navigate to="/live" />
                  )
                }
              />
              <Route
                path="/users"
                element={
                  user.role === "admin" ? (
                    <UsersPage />
                  ) : (
                    <Navigate to="/live" />
                  )
                }
              />
              <Route path="*" element={<Navigate to="/live" replace />} />
            </Routes>
          </main>
          <footer>
            AI Monitoring <span>Phiên bản 0.2 · Xử lý video tại chỗ</span>
          </footer>
        </div>
      </div>
    </Context.Provider>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null),
    [setup, setSetup] = useState(false),
    [loading, setLoading] = useState(true),
    [error, setError] = useState("");
  useEffect(() => {
    async function start() {
      try {
        const status = await api<{ setup_required: boolean }>("/auth/status");
        setSetup(status.setup_required);
        if (!status.setup_required) {
          try {
            const result = await api<{ user: User; csrf: string }>("/auth/me");
            setCsrf(result.csrf);
            setUser(result.user);
          } catch {
            /* unauthenticated users get login */
          }
        }
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setLoading(false);
      }
    }
    void start();
  }, []);
  if (loading) return <div className="boot">Đang kết nối AI Monitoring…</div>;
  if (error)
    return (
      <div className="boot">
        <ErrorBox message={error} />
        <button onClick={() => location.reload()}>Kết nối lại</button>
      </div>
    );
  return (
    <BrowserRouter>
      {user ? (
        <Shell
          user={user}
          onLogout={() => {
            setUser(null);
            setSetup(false);
            setCsrf("");
          }}
        />
      ) : (
        <Login
          setup={setup}
          onLogin={(u) => {
            setUser(u);
            setSetup(false);
          }}
        />
      )}
    </BrowserRouter>
  );
}
