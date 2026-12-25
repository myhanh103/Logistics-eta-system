"use strict";
const API = "/ext/api";
const TZ = "Asia/Ho_Chi_Minh";
const LABEL = { NEW:"Mới tạo", CONFIRMED:"Đã xác nhận", ASSIGNED:"Đã phân công", IN_DELIVERY:"Đang giao", DELIVERED:"Giao thành công", FAILED:"Giao thất bại", CANCELLED:"Đã hủy",
  PLANNED:"Chờ bắt đầu", IN_PROGRESS:"Đang chạy", COMPLETED:"Hoàn thành", PENDING:"Chờ giao", ARRIVED:"Đã tới · chờ xác nhận", on_time:"Đúng hạn", at_risk:"Có nguy cơ trễ", late:"Đã trễ" };
const TONE = { NEW:"neutral", CONFIRMED:"neutral", ASSIGNED:"neutral", IN_DELIVERY:"info", DELIVERED:"ok", FAILED:"bad", CANCELLED:"neutral",
  PLANNED:"neutral", IN_PROGRESS:"info", COMPLETED:"ok", PENDING:"neutral", ARRIVED:"info", on_time:"ok", at_risk:"warn", late:"bad" };
const FLOW = ["NEW", "CONFIRMED", "ASSIGNED", "IN_DELIVERY", "DELIVERED"];
const ROLE = { admin: "Quản trị", manager: "Quản lý", shipper: "Shipper", customer: "Khách hàng" };
const ROUTE_FOR_ROLE = { customer: "customer.html", admin: "staff.html", manager: "staff.html", shipper: "shipper.html" };
try { document.documentElement.classList.toggle("dark", localStorage.getItem("logistics-theme-v2") === "dark"); } catch (e) { console.warn("Không đọc được giao diện đã chọn", e); }
let token = null, me = null, simTimer = null, pollTimer = null;

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
const badge = (v) => `<span class="badge b-${TONE[v] || "neutral"}">${esc(LABEL[v] || v)}</span>`;
const fmtTime = (iso) => { if (!iso) return "–"; const d = new Date(iso); return isNaN(d) ? esc(iso) : d.toLocaleString("vi-VN", { timeZone: TZ, hour12: false, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }); };

function toast(text) { const m = $("msg"); if (!m) return; m.textContent = text; m.style.display = "block"; clearTimeout(toast.t); toast.t = setTimeout(() => (m.style.display = "none"), 4500); }
async function api(path, opts = {}) {
  let res;
  try {
    res = await fetch(API + path, { ...opts, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}), ...opts.headers }, body: opts.body ? JSON.stringify(opts.body) : undefined });
  } catch { throw new Error("Không kết nối được máy chủ. Hãy kiểm tra mạng rồi thử lại."); }
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && token) { sessionStorage.setItem("logout_reason", typeof data.detail === "string" ? data.detail : "Phiên đăng nhập đã hết hạn."); logout(); throw new Error("Phiên đăng nhập đã hết hạn, hãy đăng nhập lại"); }
  if (!res.ok) { const d = data && data.detail; throw Object.assign(new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map((e) => e.msg).join("; ") : "Lỗi " + res.status), { status: res.status }); }
  return data;
}
const run = (fn) => async (...a) => {
  const button = a[0]?.currentTarget instanceof HTMLButtonElement ? a[0].currentTarget : null;
  if (button?.dataset.busy) return;
  if (button) button.dataset.busy = "1";
  try { await fn(...a); } catch (e) { toast(e.message); } finally { if (button) delete button.dataset.busy; }
};

function ask(title, label) {
  return new Promise((resolve) => {
    const dlg = $("dlg"); $("dlg-title").textContent = title; $("dlg-label").textContent = label; $("dlg-input").value = "";
    dlg.onclose = () => resolve(dlg.returnValue === "ok" ? $("dlg-input").value.trim() || null : null);
    dlg.returnValue = ""; dlg.showModal(); $("dlg-input").focus();
  });
}

function askForm(title, fields, note = "", error = "") {
  return new Promise((resolve) => {
    const dlg = document.createElement("dialog");
    dlg.innerHTML = `<form method="dialog"><h3>${esc(title)}</h3>${note ? `<p class="muted">${esc(note)}</p>` : ""}${error ? `<p class="item alert late" role="alert">${esc(error)}</p>` : ""}${fields.map(({ name, label, ...attrs }) =>
      `<div class="field"><label for="f-${name}">${esc(label)}</label>${attrs.options ? `<select id="f-${name}" name="${name}">${attrs.options.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join("")}</select>`
      : `<input id="f-${name}" name="${name}" ${Object.entries(attrs).map(([k, v]) => `${k}="${esc(v)}"`).join(" ")}>`}</div>`).join("")}
      <div class="actions"><button value="ok">Xác nhận</button><button value="cancel" class="ghost" formnovalidate>Đóng</button></div></form>`;
    dlg.onclose = () => { resolve(dlg.returnValue === "ok" ? Object.fromEntries(new FormData(dlg.querySelector("form"))) : null); dlg.remove(); };
    document.body.append(dlg); dlg.showModal();
  });
}
async function editProfile() {
  const now = await api("/auth/me"); let draft = { full_name: now.full_name, phone: now.phone || "" }, error = "";
  const v = now.shipper?.vehicle;
  const note = `Tên đăng nhập: ${now.username} · ${ROLE[now.role]}${now.role === "shipper" ? ` · Xe: ${v ? `${v.plate_number}${v.capacity_kg ? `, chở tối đa ${v.capacity_kg} kg` : ""}` : "chưa có"}` : ""}`;
  for (;;) {
    draft = await askForm("Thông tin của tôi", [
      { name: "full_name", label: "Họ và tên", value: draft.full_name, required: "", maxlength: 100, autocomplete: "name" },
      { name: "phone", label: "Số điện thoại", value: draft.phone, type: "tel", maxlength: 20, autocomplete: "tel" }], note, error);
    if (!draft) return;
    try {
      const saved = await api("/auth/me", { method: "PUT", body: draft });
      me.full_name = saved.full_name; sessionStorage.setItem("ext_me", JSON.stringify(me)); showWho();
      try {
        const u = JSON.parse(localStorage.getItem("logistics_eta_user"));
        if (u) localStorage.setItem("logistics_eta_user", JSON.stringify({ ...u, fullName: saved.full_name }));
      } catch {  }
      return toast("Đã lưu thông tin");
    } catch (e) { error = e.message; }
  }
}
function showWho() {
  $("who").textContent = me.full_name; $("who-role").textContent = ROLE[me.role];
  $("avatar-initial").textContent = (me.full_name || "?").trim().charAt(0).toUpperCase();
}
function pickOnMap(at) {
  return new Promise((resolve) => {
    const dlg = document.createElement("dialog"), q = new URLSearchParams({ "chon-vi-tri": 1, ...(at?.lat != null ? { lat: at.lat, lng: at.lng, ten: at.name || "Điểm đã chọn" } : {}) });
    dlg.className = "map-dialog"; dlg.setAttribute("aria-label", "Chọn vị trí trên bản đồ");
    localStorage.setItem("logistics_eta_token", token);
    dlg.innerHTML = `<iframe src="/?${q}" title="Bản đồ chọn vị trí"></iframe>`;
    let picked = null;
    const onMessage = (e) => { if (e.origin === location.origin && e.data?.type === "place-picked") { picked = e.data.place; dlg.close(); } };
    window.addEventListener("message", onMessage);
    dlg.onclose = () => { window.removeEventListener("message", onMessage); dlg.remove(); resolve(picked); };
    dlg.firstChild.onload = (e) => e.target.contentWindow.addEventListener("keydown", (k) => { if (k.key === "Escape" && !k.defaultPrevented) dlg.close(); });
    document.body.append(dlg); dlg.showModal();
  });
}
function suggestPlaces(input, onPick) {
  const list = document.createElement("div"); list.className = "suggest hidden"; list.id = input.id + "-list"; list.setAttribute("role", "listbox");
  input.after(list); input.parentElement.style.position = "relative";
  Object.entries({ role: "combobox", autocomplete: "off", "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": list.id }).forEach(([k, v]) => input.setAttribute(k, v));
  let items = [], active = -1, turn = 0, timer = null;
  const show = (on) => { list.classList.toggle("hidden", !on); input.setAttribute("aria-expanded", String(on)); };
  const choose = (i) => { turn++; clearTimeout(timer); show(false); onPick(items[i]); };
  const draw = (note) => {
    list.innerHTML = items.map((p, i) => `<div role="option" id="${list.id}-${i}" aria-selected="${i === active}" data-i="${i}"><b>${esc(p.name)}</b><span class="muted">${esc(p.detail)}</span></div>`).join("") +
      (note ? `<p class="muted" role="status">${esc(note)}</p>` : "") + '<p class="muted">© OpenStreetMap contributors</p>';
    if (active >= 0) input.setAttribute("aria-activedescendant", `${list.id}-${active}`); else input.removeAttribute("aria-activedescendant");
    show(true);
  };
  input.addEventListener("input", () => {
    clearTimeout(timer); const mine = ++turn, q = input.value.trim(); active = -1;
    if (q.length < 2) return show(false);
    timer = setTimeout(async () => {
      let note = "";
      try {
        const r = await api("/places/suggest?q=" + encodeURIComponent(q)); if (mine !== turn) return;
        items = r.results;
        note = !r.online ? "Chưa tra được tên đường, chỉ gợi ý phường. Hãy chỉnh lại trên bản đồ." : items.length ? "" : "Không thấy nơi nào. Thử ghi tên đường và phường, hoặc chọn trên bản đồ.";
      } catch (e) { if (mine !== turn) return; items = []; note = e.message; }
      draw(note);
    }, 350);
  });
  input.addEventListener("keydown", (e) => {
    if (list.classList.contains("hidden")) return;
    if (e.key === "Escape") { e.preventDefault(); show(false); }
    else if (e.key === "Enter" && items.length) { e.preventDefault(); choose(Math.max(active, 0)); }
    else if (["ArrowDown", "ArrowUp"].includes(e.key) && items.length) { e.preventDefault(); active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length; draw(); }
  });
  input.addEventListener("blur", () => show(false));
  list.addEventListener("mousedown", (e) => { e.preventDefault(); const el = e.target.closest("[data-i]"); if (el) choose(+el.dataset.i); });
}
const changePassword = run(async () => {
  const f = await askForm("Đổi mật khẩu", [
    { name: "current", label: "Mật khẩu hiện tại", type: "password", required: "", autocomplete: "current-password" },
    { name: "next", label: "Mật khẩu mới (từ 8 ký tự)", type: "password", required: "", minlength: 8, autocomplete: "new-password" },
    { name: "again", label: "Nhập lại mật khẩu mới", type: "password", required: "", autocomplete: "new-password" }],
    "Đổi xong, các thiết bị khác đang đăng nhập tài khoản này sẽ bị đăng xuất.");
  if (!f) return;
  if (f.next !== f.again) throw new Error("Hai lần nhập mật khẩu mới không giống nhau");
  const r = await api("/auth/change-password", { method: "POST", body: { current_password: f.current, new_password: f.next } });
  token = r.token; sessionStorage.setItem("ext_token", token);
  if (localStorage.getItem("logistics_eta_token")) localStorage.setItem("logistics_eta_token", token);
  if (me.temporary_password) { me.temporary_password = me.must_change_password = false; sessionStorage.setItem("ext_me", JSON.stringify(me)); return location.reload(); }
  me.must_change_password = false; sessionStorage.setItem("ext_me", JSON.stringify(me));
  $("pw-remind")?.remove(); toast("Đã đổi mật khẩu");
});

function requireSession(allowedRoles) {
  token = sessionStorage.getItem("ext_token");
  const meRaw = sessionStorage.getItem("ext_me");
  if (!token || !meRaw) { location.replace("index.html"); return null; }
  try { me = JSON.parse(meRaw); } catch { location.replace("index.html"); return null; }
  if (!allowedRoles.includes(me.role)) { location.replace(ROUTE_FOR_ROLE[me.role] || "index.html"); return null; }
  showWho(); $("b-me").onclick = run(editProfile);
  $("b-logout").onclick = () => { localStorage.removeItem("ext_draft_" + me.user_id); logout(); };
  $("b-logout").insertAdjacentHTML("beforebegin", '<button class="ghost small b-logout" id="b-profile">Thông tin của tôi</button><button class="ghost small b-logout" id="b-password">Đổi mật khẩu</button>');
  $("b-profile").onclick = run(editProfile);
  $("b-password").onclick = changePassword;
  if (me.role !== "customer" && me.role !== "shipper" && sessionStorage.getItem("ext_home")) {
    document.querySelector(".sidebar-brand").insertAdjacentHTML("afterend", '<a class="back-home" href="/">← Bảng điều khiển</a>');
  }
  if (me.must_change_password) {
    $("panels").insertAdjacentHTML("beforebegin", '<div class="item alert" id="pw-remind" role="alert">' + (me.temporary_password ? "<b>Bạn đang dùng mật khẩu tạm.</b> Đổi mật khẩu rồi mới dùng tiếp được." : "<b>Mật khẩu đang dùng là mật khẩu mẫu.</b> Người khác có thể đoán được.") + ' <button class="small" id="b-remind">Đổi ngay</button></div>');
    $("b-remind").onclick = changePassword;
    if (me.temporary_password) { changePassword(); return null; }
  }
  $("b-bell").onclick = () => { const box = $("notif-box"); box.classList.toggle("hidden"); if (!box.classList.contains("hidden")) box.scrollIntoView?.({ block: "start" }); $("b-bell").setAttribute("aria-expanded", String(!box.classList.contains("hidden"))); };
  const menu = (on) => { $("user-menu").classList.toggle("open", on); $("b-menu").setAttribute("aria-expanded", String(on)); };
  $("b-menu").onclick = () => menu(!$("user-menu").classList.contains("open"));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("user-menu").classList.contains("open")) { menu(false); $("b-menu").focus(); } });
  document.addEventListener("click", (e) => { if (!e.target.closest(".sidebar")) menu(false); });
  $("b-readall").onclick = run(async () => { await api("/notifications/read-all", { method: "POST" }); await loadNotifs(); });
  clearInterval(pollTimer); pollTimer = setInterval(() => run(loadNotifs)(), 15000);
  return me;
}
function logout() {
  const home = sessionStorage.getItem("ext_home");
  ["ext_token", "ext_me", "ext_home"].forEach((k) => sessionStorage.removeItem(k));
  ["logistics_eta_token", "logistics_eta_user"].forEach((k) => localStorage.removeItem(k));
  clearInterval(simTimer); clearInterval(pollTimer);
  if (typeof stopGps === "function") stopGps();
  location.replace(home || "index.html");
}

async function loadNotifs() {
  const list = await api("/notifications"); const unread = list.filter((n) => !n.is_read).length;
  const c = $("bell-count"); c.textContent = unread > 99 ? "99+" : unread; c.classList.toggle("hidden", unread === 0);
  $("b-bell").setAttribute("aria-label", unread ? `Thông báo (${unread} chưa đọc)` : "Thông báo");
  $("notifs").innerHTML = list.length ? list.slice(0, 20).map((n) => `<div class="item"><div class="top"><b>${esc(n.title)}</b><span class="muted">${fmtTime(n.created_at)}</span></div>${esc(n.message)} ${n.is_read ? "" : '<span class="badge b-bad">mới</span>'}</div>`).join("") : '<div class="empty">Chưa có thông báo.</div>';
}
function buildSidebarNav() {
  const nav = $("sidebar-nav"); if (!nav) return;
  const panels = [...document.querySelectorAll("#panels > .panel")];
  nav.innerHTML = panels.map((p, i) => {
    const title = p.querySelector("h2")?.textContent || `Mục ${i + 1}`;
    if (!p.id) p.id = "panel-" + i;
    return `<a href="#${p.id}" class="${i === 0 ? "active" : ""}"><span class="dot"></span>${esc(title)}</a>`;
  }).join("");
  nav.querySelectorAll("a").forEach((a) => (a.onclick = (e) => {
    e.preventDefault();
    document.getElementById(a.getAttribute("href").slice(1))?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    nav.querySelectorAll("a").forEach((x) => x.classList.remove("active")); a.classList.add("active");
  }));
}

function stepper(status) {
  if (["FAILED", "CANCELLED"].includes(status)) return `<div class="steps">${badge(status)}</div>`;
  const i = FLOW.indexOf(status);
  return `<div class="steps" aria-label="Tiến trình đơn">${FLOW.map((s, k) => `<span class="s ${k === i ? "cur" : ""}">${k < i ? "✓ " : ""}${esc(LABEL[s])}</span>`).join("→")}</div>`;
}
function etaLine(o) {
  if (o.status !== "IN_DELIVERY") return "";
  if (!o.eta) return `<div class="muted">ETA: ${esc(o.eta_reason || "chưa có")}</div>`;
  return `<div class="eta">Dự kiến tới lúc <b>${fmtTime(o.eta.predicted_arrival)}</b> (còn khoảng ${Math.round(o.eta.eta_min)} phút${o.eta.distance_km != null ? ", " + o.eta.distance_km + " km" : ""}) ${o.deadline ? badge(o.eta.delay_risk || "on_time") : ""}
    <span class="muted">· cập nhật ${fmtTime(o.eta.as_of)}</span></div>`;
}
function failLine(o) {
  if (o.status !== "FAILED") return "";
  const f = [...(o.progress || [])].reverse().find((p) => p.status === "FAILED");
  return f ? `<div class="muted">Giao thất bại: ${esc(f.note || "không nêu lý do")}</div>` : "";
}
const windowText = (o) => (o.ready_at ? " · nhận từ " + fmtTime(o.ready_at) : "") + (o.deadline ? " · giao trước " + fmtTime(o.deadline) : "");
function orderCard(o, extra = "") {
  const canCancel = me.role !== "shipper" && (me.role === "customer" ? ["NEW", "CONFIRMED", ...(o.pickup_lat != null ? ["ASSIGNED"] : [])] : ["NEW", "CONFIRMED", "ASSIGNED"]).includes(o.status);
  return `<div class="item"><div class="top"><b>${esc(o.order_code)}</b>${badge(o.status)}</div>
    <div class="muted">${o.pickup_address ? `Lấy: ${esc(o.pickup_address)} → Giao: ` : ""}${esc(o.delivery_address)} · ${o.items.map((i) => esc(i.item_name) + " ×" + i.quantity + (i.weight_kg ? ` (${i.weight_kg} kg/món)` : "")).join(", ")}${windowText(o)}</div>
    ${o.address_status === "mismatch" ? `<div class="item alert late" role="alert"><b>Địa chỉ và vị trí trên bản đồ không khớp.</b> ${esc(o.address_note)}</div>` : ""}
    ${o.delivery_code && !["DELIVERED", "CANCELLED"].includes(o.status) ? `<div class="code">Mã nhận hàng <b>${esc(o.delivery_code)}</b><span class="muted">Chỉ đọc cho shipper khi đã cầm hàng</span></div>` : ""}
    ${o.shipper ? `<div>Shipper <b>${esc(o.shipper.full_name)}</b>${o.shipper.plate_number ? " · xe " + esc(o.shipper.plate_number) : ""}${o.shipper.phone ? ` · <a href="tel:${esc(o.shipper.phone)}">${esc(o.shipper.phone)}</a>` : ""}</div>` : ""}
    ${o.recipient_name || o.recipient_phone ? `<div class="muted">Người nhận: ${esc([o.recipient_name, o.recipient_phone].filter(Boolean).join(" · "))}</div>` : ""}${o.note ? `<div class="muted">Ghi chú: ${esc(o.note)}</div>` : ""}
    ${o.delivered ? `<div>Đã giao lúc <b>${fmtTime(o.delivered.at)}</b> · Shipper ${esc(o.delivered.shipper_name)}</div>` : ""}
    ${o.waiting_note ? `<div class="item alert late" role="status">${esc(o.waiting_note)}</div>` : o.status === "CONFIRMED" && o.waiting_for_pickup ? '<div role="status"><span class="badge b-info">Đang tìm shipper</span> <span class="muted">Có người rảnh là gán ngay, không cần đặt lại.</span></div>' : ""}
    ${stepper(o.status)}${etaLine(o)}${failLine(o)}
    <div class="actions">${canCancel ? `<button class="danger small" data-cancel="${o.order_id}">Hủy đơn</button>` : ""}${extra}</div></div>`;
}
const ICONS = {
  MOTORBIKE: '<path d="m18 14-1-3"/><path d="m3 9 6 2a2 2 0 0 1 2-2h2a2 2 0 0 1 1.99 1.81"/><path d="M8 17h3a1 1 0 0 0 1-1 6 6 0 0 1 6-6 1 1 0 0 0 1-1v-.75A5 5 0 0 0 17 5"/><circle cx="19" cy="17" r="3"/><circle cx="5" cy="17" r="3"/>',
  VAN: '<path d="M13 6v5a1 1 0 0 0 1 1h6.102a1 1 0 0 1 .712.298l.898.91a1 1 0 0 1 .288.702V17a1 1 0 0 1-1 1h-3"/><path d="M5 18H3a1 1 0 0 1-1-1V8a2 2 0 0 1 2-2h12c1.1 0 2.1.8 2.4 1.8l1.176 4.2"/><path d="M9 18h5"/><circle cx="16" cy="18" r="2"/><circle cx="7" cy="18" r="2"/>',
  TRUCK: '<path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18H9"/><path d="M19 18h2a1 1 0 0 0 1-1v-3.65a1 1 0 0 0-.22-.624l-3.48-4.35A1 1 0 0 0 17.52 8H14"/><circle cx="17" cy="18" r="2"/><circle cx="7" cy="18" r="2"/>',
  DEPOT: '<path d="M18 21V10a1 1 0 0 0-1-1H7a1 1 0 0 0-1 1v11"/><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 1.132-1.803l7.95-3.974a2 2 0 0 1 1.837 0l7.948 3.974A2 2 0 0 1 22 8z"/><path d="M6 13h12"/><path d="M6 17h12"/>',
};
const iconAt = (name, x, y, r, fill) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke="var(--card)" stroke-width="2"/><g transform="translate(${x - 8} ${y - 8}) scale(.667)" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</g>`;
function routeDiagram(r) {
  const pts = [{ lat: r.depot_lat, lng: r.depot_lng, kind: "depot", label: "Kho", title: r.pickups?.some((p) => p.address) ? "Shipper xuất phát" : "Kho xuất phát" }, ...(r.pickups || []).filter((p) => p.address).map((p) => ({ lat: p.lat, lng: p.lng, kind: p.confirmed_at ? "COMPLETED" : "PENDING", label: "L", title: `Lấy hàng: ${p.address}` })), ...r.stops.map((s) => ({ lat: s.lat, lng: s.lng, kind: s.status, label: String(s.seq), title: `${s.order_code} · ${LABEL[s.status]}` }))];
  const veh = r.live && r.live.last_location ? { lat: r.live.last_location.lat, lng: r.live.last_location.lng } : null;
  const all = veh ? [...pts, veh] : pts, W = 600, H = 240, pad = 30;
  const lats = all.map((p) => p.lat), lngs = all.map((p) => p.lng), k = Math.cos((lats.reduce((a, b) => a + b, 0) / lats.length) * Math.PI / 180);
  const minLat = Math.min(...lats), maxLat = Math.max(...lats), minLng = Math.min(...lngs), maxLng = Math.max(...lngs);
  const spanX = Math.max((maxLng - minLng) * k, 1e-5), spanY = Math.max(maxLat - minLat, 1e-5), sc = Math.min((W - 2 * pad) / spanX, (H - 2 * pad) / spanY);
  const ox = (W - spanX * sc) / 2, oy = (H - spanY * sc) / 2;
  const X = (lng) => ox + (lng - minLng) * k * sc, Y = (lat) => H - oy - (lat - minLat) * sc;
  const col = { depot: "var(--ink)", COMPLETED: "var(--ok)", FAILED: "var(--bad)", CANCELLED: "var(--muted)", PENDING: "var(--pending)" };
  const line = pts.filter((p) => p.kind !== "CANCELLED").map((p) => `${X(p.lng).toFixed(1)},${Y(p.lat).toFixed(1)}`).join(" ");
  return `<svg class="diagram" viewBox="0 0 ${W} ${H}" role="img" aria-label="Sơ đồ tuyến: kho và ${r.stops.length} điểm giao">
    <polyline points="${line}" fill="none" stroke="var(--muted)" stroke-width="2" stroke-dasharray="6 4"/>
    ${pts.map((p) => `<g><title>${esc(p.title || "Kho xuất phát")}</title>${p.kind === "depot" ? iconAt("DEPOT", +X(p.lng).toFixed(1), +Y(p.lat).toFixed(1), 13, col.depot) : `<circle cx="${X(p.lng).toFixed(1)}" cy="${Y(p.lat).toFixed(1)}" r="11" fill="${col[p.kind]}"/><text x="${X(p.lng).toFixed(1)}" y="${(Y(p.lat) + 4).toFixed(1)}" text-anchor="middle" style="fill:#fff;font-weight:700">${esc(p.label)}</text>`}</g>`).join("")}
    ${veh ? `<g><title>Vị trí xe</title>${iconAt(ICONS[r.vehicle_type] ? r.vehicle_type : "VAN", +X(veh.lng).toFixed(1), +Y(veh.lat).toFixed(1), 14, "var(--pri)")}</g>` : ""}</svg>
    <div class="muted">Sơ đồ tuyến (không phải bản đồ nền): ${r.pickups?.some((p) => p.address) ? "L = điểm lấy hàng, " : ""}số = thứ tự giao${veh ? ", nền xanh dương = xe" : ""}. Xanh lá: đã giao · xám: chờ · đỏ: thất bại.</div>`;
}
function chosenRoadLink(s) {
  const c = s.route_choice.geometry.coordinates, at = (f) => c[Math.floor((c.length - 1) * f)], p = ([lng, lat]) => `${lat},${lng}`;
  return `https://www.google.com/maps/dir/?api=1&origin=${p(c[0])}&destination=${s.lat},${s.lng}&waypoints=${[0.25, 0.5, 0.75].map((f) => p(at(f))).join("%7C")}`;
}
const telHref = (phone) => "tel:" + String(phone).replace(/[^\d+]/g, "");
const weightText = (items) => { const kg = items.reduce((sum, i) => sum + (i.weight_kg || 0) * i.quantity, 0); return kg ? `${+kg.toFixed(1)} kg` : "chưa khai cân nặng"; };
function stopInfo(s, waitingPickup) {
  const calls = [];
  if (s.recipient_phone) calls.push(["người nhận", s.recipient_name, s.recipient_phone]);
  if (s.sender_phone && (!s.recipient_phone || waitingPickup)) calls.push(["người đặt", s.sender_name, s.sender_phone]);
  const road = s.route_choice ? [chosenRoadLink(s), `Chỉ đường (đường khách chọn, ${s.route_choice.distance_km} km)`] : [`https://www.google.com/maps/dir/?api=1&destination=${s.lat},${s.lng}`, "Chỉ đường"];
  return `<div class="stop-info"><div><b>${s.seq}. ${esc(s.order_code)}</b> · Giao tới <b>${esc(s.delivery_address)}</b></div>
    <div>${s.items.map((i) => `${esc(i.item_name)} ×${i.quantity}`).join(", ")} · ${weightText(s.items)}</div>
    ${s.recipient_name && !s.recipient_phone ? `<div>Người nhận: ${esc(s.recipient_name)}</div>` : ""}
    ${s.note ? `<div class="stop-note">Khách dặn: ${esc(s.note)}</div>` : ""}
    <div class="actions"><a class="btn" href="${road[0]}" target="_blank" rel="noopener">${road[1]}</a>${calls.map(([role, name, phone]) => `<a class="btn" href="${esc(telHref(phone))}">Gọi ${role}${name ? " " + esc(name) : ""}</a>`).join("")}</div></div>`;
}
function routeLive(r) {
  const l = r.live, alerts = r.open_alerts || [];
  const hasEta = !!(l && (l.last_timestamp != null || l.eta_source != null || (Array.isArray(l.stop_etas) && l.stop_etas.length > 0)));
  const fmtMetric = (val, unit) => (val != null ? `${val} ${unit}` : "Chưa có");
  const metrics = !l || !["PLANNED", "IN_PROGRESS"].includes(r.status) ? "" : l.eta_stale && r.status === "IN_PROGRESS"
    ? '<p class="muted eta-missing-note"><b>ETA đang được tính lại</b> vì kế hoạch giao vừa thay đổi.</p>' : !hasEta
    ? `<p class="muted eta-missing-note"><b>ETA: Chưa có.</b> ${r.status === "PLANNED" ? "Sẽ có khi shipper bắt đầu giao và bật GPS." : me.role === "shipper" ? "Bấm “Bật GPS” để hệ thống tính giờ tới nơi." : "Đang chờ vị trí GPS từ shipper."}</p>` : `<div class="metrics"><div class="metric"><span class="muted">ETA điểm kế</span><b>${fmtMetric(l.current_eta_min, "phút")}</b></div>
      <div class="metric"><span class="muted">ETA điểm cuối</span><b>${fmtMetric(l.eta_to_last_stop_min, "phút")}</b></div>
      <div class="metric"><span class="muted">Còn lại</span><b>${fmtMetric(l.remaining_distance_km, "km")}</b></div>
      <div class="metric"><span class="muted">Rủi ro trễ</span><b>${r.stops.some((s) => s.status === "PENDING" && s.deadline) ? badge(l.delay_risk || "on_time") : '<span class="badge b-neutral">Không có hạn</span>'}</b></div></div>`;
  const lost = r.gps_lost ? `<div class="item alert at_risk" role="alert"><b>Mất tín hiệu GPS</b> · ${Math.round(r.gps_silent_min)} phút chưa nhận được vị trí xe</div>` : "";
  return `<div id="live-${r.route_id}">${alerts.map((a) => `<div class="item alert ${a.level}" role="alert"><b>${a.level === "late" ? "Đã trễ hạn" : "Nguy cơ trễ hạn"}: ${esc(r.stops.find((s) => s.order_id === a.order_id)?.order_code || "")}</b> · ETA ${a.eta_min} phút${a.slack_min != null ? ` · dư địa ${a.slack_min} phút` : ""}</div>`).join("")}${lost}${metrics}</div>`;
}
function routeCard(r) {
  const forShipper = me.role === "shipper" && ["PLANNED", "IN_PROGRESS"].includes(r.status);
  const waiting = new Set((r.pickups || []).filter((p) => !p.confirmed_at).map((p) => p.pickup_id));
  return `<div class="item"><div class="top"><b>Tuyến #${r.route_id} · ${esc(r.shipper_name)} (${esc(r.vehicle_id)})${r.trip_no > 1 ? ` · lượt ${r.trip_no}` : ""}</b>${badge(r.status)}</div>
    <div class="muted">${r.stops.map((s) => `${s.seq}. ${esc(s.order_code)} ${badge(s.status === "PENDING" && s.arrived_at ? "ARRIVED" : s.status)}${s.status === "PENDING" ? windowText(s) : ""}`).join(" &nbsp; ")}${r.optimized && r.stops.length > 1 ? " · đã tối ưu thứ tự" : ""}</div>
    ${(r.pickups || []).filter((p) => !p.confirmed_at).map((p) => `<div class="item alert at_risk" role="alert"><b>${p.address ? `Tới lấy hàng: ${esc(p.address)}` : `Ghé lấy hàng từ xe hỏng (tuyến #${p.from_route_id})`}</b> trước khi giao ${r.stops.filter((s) => s.pickup_id === p.pickup_id).map((s) => esc(s.order_code)).join(", ")}: <a href="https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lng}" target="_blank" rel="noopener">chỉ đường tới ${p.lat.toFixed(5)}, ${p.lng.toFixed(5)}</a></div>`).join("")}
    ${forShipper ? r.stops.filter((s) => s.status === "PENDING").map((s) => stopInfo(s, waiting.has(s.pickup_id))).join("") : ""}
    ${r.status !== "COMPLETED" && !forShipper ? r.stops.filter((s) => s.status === "PENDING" && s.route_choice).map((s) => `<div class="muted">Khách chọn đường ${s.route_choice.distance_km} km cho ${esc(s.order_code)}: <a href="${chosenRoadLink(s)}" target="_blank" rel="noopener">mở chỉ đường theo đường này</a></div>`).join("") : ""}
    ${routeLive(r)}${routeDiagram(r)}</div>`;
}
const wireCancel = () => document.querySelectorAll("[data-cancel]").forEach((b) => (b.onclick = run(async () => {
  if (me.role === "customer" && !confirm("Hủy đơn này?")) return;
  const reason = me.role === "customer" ? "Khách hàng hủy" : await ask("Hủy đơn hàng", "Lý do hủy (bắt buộc)");
  if (reason === null) { if ($("dlg").returnValue === "ok") toast("Đơn chưa được hủy: hãy ghi lý do hủy"); return; }
  await api(`/orders/${b.dataset.cancel}/cancel`, { method: "POST", body: { reason } }); location.reload();
})));
