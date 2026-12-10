let csrf = "";
export function setCsrf(value: string) {
  csrf = value;
}
export async function api<T>(
  url: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch("/api" + url, {
    ...options,
    headers: {
      "Content-Type":
        options.body instanceof Blob
          ? "application/octet-stream"
          : "application/json",
      "X-CSRF-Token": csrf,
      ...options.headers,
    },
    credentials: "same-origin",
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = Array.isArray(data.detail)
      ? data.detail.map((e: { msg: string }) => e.msg).join("; ")
      : data.detail;
    throw new Error(
      detail || "Yêu cầu không thành công (" + response.status + ")",
    );
  }
  return response.json();
}
export function write<T>(url: string, data: unknown, method = "POST") {
  return api<T>(url, { method, body: JSON.stringify(data) });
}
export const time = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
  });
export const reviewLabels: Record<string, string> = {
  new: "Chưa xác minh",
  reviewing: "Đang kiểm tra",
  confirmed: "Đã xác nhận",
  false_positive: "Báo nhầm",
  insufficient: "Không đủ bằng chứng",
};
export const moduleLabels: Record<string, string> = {
  object_detection: "Người và xe",
  intrusion: "Vùng cấm",
  illegal_parking: "Dừng đỗ",
  wrong_way: "Ngược chiều",
  lpr: "Biển số",
};
export const objectLabels: Record<string, string> = {
  person: "Người",
  bicycle: "Xe đạp",
  motorcycle: "Xe máy",
  car: "Ô tô",
  bus: "Xe buýt",
  truck: "Xe tải",
  all: "Tất cả",
  vehicle: "Phương tiện",
  rider_candidate: "Người có thể ngồi trên xe (cần xác minh)",
};
export const sourceLabels: Record<string, string> = {
  pending: "Chờ worker",
  idle: "Chưa phân tích",
  simulated: "Mô phỏng",
  disabled: "Đã tắt",
  online: "Có tín hiệu",
  connecting: "Đang kết nối",
  playing: "Đang phát",
  paused: "Tạm dừng",
  ended: "Đã hết video",
};
