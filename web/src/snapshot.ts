import { useEffect, useState } from "react";

const errors: Record<number, string> = {
  401: "Phiên đã hết hạn. Hãy đăng nhập lại rồi thử lại.",
  403: "Bạn không có quyền xem camera này.",
  404: "Không tìm thấy camera.",
  409: "Camera đã tắt hoặc cấu hình vừa thay đổi.",
  410: "Video không còn trong thư viện.",
  500: "Máy chủ không tạo được ảnh nền.",
  502: "Không đọc được video. Hãy kiểm tra kết nối camera.",
  503: "Nguồn video chưa sẵn sàng. Hãy thử lại sau ít giây.",
  504: "Quá thời gian chờ ảnh. Hãy kiểm tra kết nối camera.",
};

export async function fetchSnapshot(cameraId: string, signal: AbortSignal) {
  const response = await fetch(
    "/api/cameras/" + encodeURIComponent(cameraId) + "/snapshot",
    { credentials: "same-origin", cache: "no-store", signal },
  );
  if (!response.ok)
    throw new Error(errors[response.status] || "Không lấy được ảnh camera.");
  const blob = await response.blob();
  if (!blob.size || !["image/jpeg", "image/png"].includes(blob.type))
    throw new Error("Camera trả về dữ liệu ảnh không hợp lệ.");
  return blob;
}

type Background = { url?: string; ready?: boolean; error?: string };

export function useZoneSnapshot(cameraId: string, enabled: boolean) {
  const [revision, setRevision] = useState(0);
  const [image, setImage] = useState<Background>({});
  useEffect(() => {
    if (!enabled) {
      setImage({ error: "Camera đã tắt. Hãy bật camera để lấy ảnh nền." });
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    let url: string | undefined;
    setImage({});
    const timer = window.setTimeout(() => {
      controller.abort();
      setImage({ error: errors[504] });
    }, 15000);
    fetchSnapshot(cameraId, signal)
      .then((blob) => {
        if (signal.aborted) return;
        url = URL.createObjectURL(blob);
        setImage({ url });
      })
      .catch((error) => {
        if (!signal.aborted)
          setImage({
            error:
              error instanceof TypeError
                ? "Không kết nối được máy chủ."
                : error.message,
          });
      })
      .finally(() => window.clearTimeout(timer));
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      if (url) URL.revokeObjectURL(url);
    };
  }, [cameraId, enabled, revision]);

  function decoded(element: HTMLImageElement, success: boolean) {
    setImage((current) => {
      if (current.url !== element.src) return current;
      return success && element.naturalWidth > 0 && element.naturalHeight > 0
        ? { url: current.url, ready: true }
        : { error: "Không giải mã được ảnh camera." };
    });
  }
  return { ...image, refresh: () => setRevision((n) => n + 1), decoded };
}
