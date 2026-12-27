const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");
// Backend thật (chạy qua `uvicorn logistics_ext.main:app`) gắn thêm router đăng nhập/đăng ký
// thật ở /ext/api, trên cùng 1 tiến trình/cổng với API Control Tower cũ ở /api/v1. Mặc định
// suy ra từ API_BASE_URL (bỏ hậu tố /api/v1, thêm /ext/api); có thể ghi đè riêng qua
// VITE_EXT_API_BASE_URL nếu backend ext chạy ở nơi khác.
const EXT_API_BASE_URL = (
  import.meta.env.VITE_EXT_API_BASE_URL || API_BASE_URL.replace(/\/api\/v1$/, "/ext/api")
).replace(/\/$/, "");

const TOKEN_KEY = "logistics_eta_token";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function request(baseUrl, path, options = {}) {
  const token = getToken();
  const response = await fetch(`${baseUrl}${path}`, {
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
  });
  // 204 No Content (vd. từ chối shipper): không có body để đọc/parse.
  if (response.status === 204) return null;
  const text = await response.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    throw new Error(`Backend trả về dữ liệu không phải JSON (HTTP ${response.status}).`);
  }
  if (!response.ok) {
    if (response.status === 401) {
      // Token hết hạn/không hợp lệ: xoá phiên và báo cho toàn app (main.jsx lắng nghe sự kiện
      // này để đưa người dùng về lại màn hình đăng nhập) thay vì để mỗi trang tự xử lý riêng lẻ.
      setToken(null);
      window.dispatchEvent(new CustomEvent("auth:unauthorized"));
    }
    const detail = data.detail;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail || `HTTP ${response.status}`));
  }
  return data;
}

export function apiRequest(path, options = {}) {
  return request(API_BASE_URL, path, options);
}

export function extApiRequest(path, options = {}) {
  return request(EXT_API_BASE_URL, path, options);
}

// Đổi http(s)://host/ext/api -> ws(s)://host/ext/api — dùng cho các kết nối WebSocket theo dõi realtime.
export function extWsUrl(path) {
  return `${EXT_API_BASE_URL.replace(/^http/, "ws")}${path}`;
}

export { API_BASE_URL, EXT_API_BASE_URL };
