// Chỉ xử lý dữ liệu trả về từ API; không thay đổi thuật toán ETA hoặc risk backend.
export const GPS_STALE_SECONDS = 60;
export const POLL_INTERVAL_MS = 10_000;
export const REQUEST_TIMEOUT_MS = 15_000;

export const RISK = {
  on_time: { label: "Đúng giờ", className: "text-success" },
  at_risk: { label: "Có nguy cơ trễ", className: "text-warning" },
  late: { label: "Trễ", className: "text-destructive" },
};

// Backend coi timestamp không có offset là giờ Việt Nam. Không để trình duyệt tự dùng múi giờ máy.
export function parseGpsTime(value) {
  if (typeof value !== "string" || !value.trim()) return NaN;
  const s = value.trim();
  return Date.parse(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(s) ? s : `${s}+07:00`);
}

export function formatVNTime(ms) {
  if (!Number.isFinite(ms)) return "Chưa có";
  return new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short", timeStyle: "medium",
  }).format(ms);
}

export function trackingDisplay(status, now = Date.now(), replaying = false, simulatedReceivedAt = null) {
  const gpsTime = parseGpsTime(status?.last_timestamp);
  const hasGps = Number.isFinite(gpsTime);
  const simulatedAge = Number.isFinite(simulatedReceivedAt) ? Math.max(0, Math.floor((now - simulatedReceivedAt) / 1000)) : null;
  const ageSeconds = hasGps ? Math.floor((now - gpsTime) / 1000) : null;
  const finished = ["COMPLETED", "DELIVERED"].includes(status?.status);
  const planned = status?.status === "PLANNED";
  const gpsState = !hasGps ? "missing"
    : simulatedAge != null && simulatedAge > GPS_STALE_SECONDS ? "simulated_stale"
    : replaying ? "simulated" : ageSeconds < 0 ? "future" : ageSeconds > GPS_STALE_SECONDS ? "stale" : "fresh";
  const minutes = status?.updated_eta_min;
  const validEta = typeof minutes === "number" && Number.isFinite(minutes) && minutes >= 0;
  const arrival = hasGps && validEta && !finished && !planned && status?.remaining_stops?.length
    ? gpsTime + minutes * 60_000 : null;
  const risk = RISK[String(status?.delay_risk || "").toLowerCase()] || null;
  return { gpsTime, ageSeconds, simulatedAge, gpsState, finished, planned, validEta, arrival, risk };
}

export function stopState(stop, nextStopId) {
  if (stop.status === "COMPLETED") return { label: "Đã giao", variant: "success" };
  if (stop.status === "PENDING") return stop.order_id === nextStopId
    ? { label: "Điểm tiếp theo", variant: "warning" }
    : { label: "Chờ giao", variant: "outline" };
  return { label: stop.status || "Chưa rõ", variant: "outline" };
}

// Một poller cho mỗi chuyến: chỉ một GET đang chạy; dừng/hủy khi đổi chuyến.
// Timeout hủy fetch thật (AbortSignal được chuyển qua trackingApi.js).
export function createStatusPoller({ request, onStart, onSuccess, onError,
  intervalMs = POLL_INTERVAL_MS, timeoutMs = REQUEST_TIMEOUT_MS }) {
  let stopped = false;
  let timer = null;
  let active = null;
  let controller = null;

  function refresh() {
    if (stopped) return Promise.resolve();
    if (active) return active;
    clearTimeout(timer);
    controller = new AbortController();
    const signal = controller.signal;
    let timedOut = false;
    const timeout = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);
    // Bắt đầu qua microtask để active được gán trước cả khi request throw đồng bộ.
    active = Promise.resolve().then(async () => {
      if (stopped) return;
      onStart?.();
      try {
        const data = await request(signal);
        if (!stopped && !signal.aborted) onSuccess(data);
        else if (!stopped && timedOut) onError(new Error("API phản hồi quá thời gian chờ."), "timeout");
      } catch (error) {
        if (!stopped) {
          if (timedOut) onError(new Error("API phản hồi quá thời gian chờ."), "timeout");
          else if (!signal.aborted) onError(error, error instanceof TypeError ? "offline" : "error");
        }
      }
    }).finally(() => {
      clearTimeout(timeout);
      active = null;
      controller = null;
      if (!stopped) timer = setTimeout(refresh, intervalMs);
    });
    return active;
  }

  async function refreshAfterWrite() {
    // GET bắt đầu trước POST GPS/reset có thể trả snapshot cũ; đợi rồi GET lại.
    if (active) await active;
    return refresh();
  }

  function stop() {
    stopped = true;
    clearTimeout(timer);
    controller?.abort();
  }

  return { refresh, refreshAfterWrite, stop };
}
