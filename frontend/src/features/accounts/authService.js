import { extApiRequest, getToken, setToken } from "@/shared/api";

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
  manager: "Quản lý",
  shipper: "Shipper",
  customer: "Khách hàng",
};

function toSessionUser(user, login) {
  return {
    id: user.user_id,
    fullName: user.full_name,
    username: user.username,
    role: user.role,
    roleLabel: ROLE_LABEL[user.role] || user.role,
    avatarInitials: getInitials(user.full_name),
    mustChangePassword: Boolean(login.must_change_password),
    temporaryPassword: Boolean(login.temporary_password),
  };
}

function saveSession(login) {
  const sessionUser = toSessionUser(login.user, login);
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
  return saveSession(data);
}

export const getMyProfile = () => extApiRequest("/auth/me");

export async function updateMyProfile(form) {
  const saved = await extApiRequest("/auth/me", { method: "PUT", body: JSON.stringify(form) });
  const user = { ...getCurrentUser(), fullName: saved.full_name, avatarInitials: getInitials(saved.full_name) };
  localStorage.setItem(USER_KEY, JSON.stringify(user));
  return user;
}

export async function changePassword(currentPassword, newPassword) {
  const data = await extApiRequest("/auth/change-password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
  setToken(data.token);
  const user = { ...getCurrentUser(), mustChangePassword: false, temporaryPassword: false };
  localStorage.setItem(USER_KEY, JSON.stringify(user));
  return user;
}

export const HAS_EXT_PAGES = !import.meta.env.DEV;

export async function openExtPage(file) {
  const me = await extApiRequest("/auth/me");
  sessionStorage.setItem("ext_token", getToken());
  sessionStorage.setItem(
    "ext_me",
    JSON.stringify({ ...me, must_change_password: getCurrentUser()?.mustChangePassword ?? false }),
  );
  sessionStorage.setItem("ext_home", "/");
  window.location.assign(`/ext/${file}`);
}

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

export function logoutUser() {
  setToken(null);
  localStorage.removeItem(USER_KEY);
}
