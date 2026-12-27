// Quản lý phiên đăng nhập cho Control Tower, nối với backend thật (/ext/api/auth/*):
// băm mật khẩu PBKDF2, token ký HMAC có hạn dùng, rate-limit chống dò mật khẩu.
// localStorage chỉ còn giữ token + bản sao thông tin user (để khởi tạo Redux đồng bộ lúc
// tải trang), không còn lưu mật khẩu hay tự chế tài khoản như trước.
import { extApiRequest, setToken } from "./api";

const USER_KEY = "logistics_eta_user";

function getInitials(name) {
  const parts = String(name || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return "LG";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

const ROLE_LABEL = {
  admin: "Quản trị viên",
  staff: "Điều phối viên",
  shipper: "Shipper",
  customer: "Khách hàng",
};

function toSessionUser(user) {
  return {
    id: user.user_id,
    fullName: user.full_name,
    username: user.username,
    role: user.role,
    roleLabel: ROLE_LABEL[user.role] || user.role,
    avatarInitials: getInitials(user.full_name),
  };
}

function saveSession(user) {
  const sessionUser = toSessionUser(user);
  localStorage.setItem(USER_KEY, JSON.stringify(sessionUser));
  return sessionUser;
}

export function getCurrentUser() {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export async function loginUser({ username, password }) {
  const cleanUsername = String(username || "").trim();
  if (!cleanUsername || !password) {
    throw new Error("Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.");
  }
  const data = await extApiRequest("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username: cleanUsername, password }),
  });
  setToken(data.token);
  return saveSession(data.user);
}

// Tự đăng ký làm khách hàng: tạo xong được kích hoạt ngay, đăng nhập luôn cho tiện.
export async function registerCustomer({ fullName, username, password, phone }) {
  if (!fullName || !username || !password) {
    throw new Error("Vui lòng điền đầy đủ thông tin bắt buộc.");
  }
  await extApiRequest("/auth/register", {
    method: "POST",
    body: JSON.stringify({ full_name: fullName, username, password, phone: phone || undefined }),
  });
  return loginUser({ username, password });
}

// Tự đăng ký làm shipper: tạo xong KHÔNG đăng nhập được ngay — tài khoản bị khoá (is_active=0)
// cho tới khi nhân viên điều phối duyệt ở trang "Duyệt shipper". Trả về null (không có phiên).
export async function registerShipper({ fullName, username, password, phone, vehicleId }) {
  if (!fullName || !username || !password || !vehicleId) {
    throw new Error("Vui lòng điền đầy đủ thông tin bắt buộc, gồm cả mã xe.");
  }
  await extApiRequest("/auth/register", {
    method: "POST",
    body: JSON.stringify({
      full_name: fullName,
      username,
      password,
      phone: phone || undefined,
      role: "shipper",
      vehicle_id: vehicleId,
    }),
  });
  return null;
}

// Tài khoản nhân viên/quản trị (role "staff"/"admin") không tự đăng ký công khai được — phải
// do admin cấp qua API riêng (POST /ext/api/users). Control Tower chỉ dùng ở đây.

export async function refreshCurrentUser() {
  const user = await extApiRequest("/auth/me");
  return saveSession(user);
}

export function logoutUser() {
  setToken(null);
  localStorage.removeItem(USER_KEY);
}
