import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

const unsaved = new Set<string>();
export function confirmDiscard() {
  return (
    unsaved.size === 0 ||
    window.confirm(
      "Có thay đổi chưa lưu. Rời phần cấu hình này và bỏ thay đổi?",
    )
  );
}
export function useDirty(key: string, dirty: boolean) {
  useEffect(() => {
    if (dirty) unsaved.add(key);
    else unsaved.delete(key);
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      unsaved.delete(key);
      window.removeEventListener("beforeunload", warn);
    };
  }, [key, dirty]);
}

export function useResource<T>(url: string, initial: T, interval = 0) {
  const [data, setData] = useState<T>(initial),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true);
  const refresh = useCallback(async () => {
    try {
      const next = await api<T>(url);
      setData(next);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [url]);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const next = await api<T>(url);
        if (alive) {
          setData(next);
          setError("");
        }
      } catch (e) {
        if (alive) setError((e as Error).message);
      } finally {
        if (alive) setLoading(false);
      }
    };
    setLoading(true);
    void load();
    const timer = interval ? window.setInterval(load, interval) : undefined;
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [url, interval]);
  return { data, error, loading, refresh };
}
