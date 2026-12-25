const SERVER_ORIGIN = import.meta.env.PROD ? window.location.origin : "http://127.0.0.1:8000";
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || `${SERVER_ORIGIN}/api/v1`).replace(/\/$/, "");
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

export const REQUEST_TIMEOUT_MS = 20000;

function errorText(detail, status) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.every((e) => e.msg)) return detail.map((e) => e.msg).join("; ");
  return `Máy chủ báo lỗi (HTTP ${status}).`;
}

async function request(baseUrl, path, options = {}) {
  const token = getToken();
  const { timeoutMs = REQUEST_TIMEOUT_MS, asText = false, ...fetchOptions } = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response;
  let text;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...fetchOptions,
      signal: controller.signal,
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(options.headers || {}),
      },
    });
    if (response.status === 204) return null;
    text = await response.text();
  } catch (err) {
    if (controller.signal.aborted) {
      throw new Error(`Máy chủ không phản hồi sau ${Math.round(timeoutMs / 1000)} giây. Vui lòng thử lại.`);
    }
    throw new Error("Không kết nối được máy chủ. Hãy kiểm tra mạng rồi thử lại.", { cause: err });
  } finally {
    clearTimeout(timer);
  }
  if (asText && response.ok) return text;
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    throw new Error(`Backend trả về dữ liệu không phải JSON (HTTP ${response.status}).`);
  }
  if (!response.ok) {
    const { detail } = data;
    const message = errorText(detail, response.status);
    if (response.status === 401 && token) {
      setToken(null);
      window.dispatchEvent(new CustomEvent("auth:unauthorized", { detail: message }));
    }
    throw new Error(message);
  }
  return data;
}

export function apiRequest(path, options = {}) {
  return request(API_BASE_URL, path, options);
}

export function extApiRequest(path, options = {}) {
  return request(EXT_API_BASE_URL, path, options);
}

export function extWsUrl(path) {
  return `${EXT_API_BASE_URL.replace(/^http/, "ws")}${path}`;
}

export { API_BASE_URL, EXT_API_BASE_URL };
