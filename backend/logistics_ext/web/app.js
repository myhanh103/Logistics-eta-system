"use strict";
const API = "/ext/api";
const TZ = "Asia/Ho_Chi_Minh";
const LABEL = { NEW:"Mới tạo", CONFIRMED:"Đã xác nhận", ASSIGNED:"Đã phân công", IN_DELIVERY:"Đang giao", DELIVERED:"Giao thành công", FAILED:"Giao thất bại", CANCELLED:"Đã hủy",
  PLANNED:"Chờ bắt đầu", IN_PROGRESS:"Đang chạy", COMPLETED:"Hoàn thành", PENDING:"Chờ giao", on_time:"Đúng hạn", at_risk:"Có nguy cơ trễ", late:"Đã trễ" };
const TONE = { NEW:"neutral", CONFIRMED:"info", ASSIGNED:"info", IN_DELIVERY:"warn", DELIVERED:"ok", FAILED:"bad", CANCELLED:"neutral",
  PLANNED:"neutral", IN_PROGRESS:"warn", COMPLETED:"ok", PENDING:"info", on_time:"ok", at_risk:"warn", late:"bad" };
const FLOW = ["NEW", "CONFIRMED", "ASSIGNED", "IN_DELIVERY", "DELIVERED"];
let token = null, me = null, simTimer = null, pollTimer = null;

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
const badge = (v) => `<span class="badge b-${TONE[v] || "neutral"}">${esc(LABEL[v] || v)}</span>`;
const fmtTime = (iso) => { if (!iso) return "–"; const d = new Date(iso); return isNaN(d) ? esc(iso) : d.toLocaleString("vi-VN", { timeZone: TZ, hour12: false, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }); };

function toast(text) { const m = $("msg"); m.textContent = text; m.style.display = "block"; clearTimeout(toast.t); toast.t = setTimeout(() => (m.style.display = "none"), 4500); }
async function api(path, opts = {}) {
  const res = await fetch(API + path, { ...opts, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) }, body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && token) { logout(); throw new Error("Phiên đăng nhập đã hết hạn, hãy đăng nhập lại"); }
  if (!res.ok) { const d = data && data.detail; throw new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map((e) => e.msg).join("; ") : "Lỗi " + res.status); }
  return data;
}
const run = (fn) => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };

// ---------- hộp thoại nhập lý do (thay cho prompt) ----------
function ask(title, label) {
  return new Promise((resolve) => {
    const dlg = $("dlg"); $("dlg-title").textContent = title; $("dlg-label").textContent = label; $("dlg-input").value = "";
    dlg.onclose = () => resolve(dlg.returnValue === "ok" ? $("dlg-input").value.trim() || null : null);
    dlg.showModal(); $("dlg-input").focus();
  });
}

// ---------- đăng nhập ----------
$("b-reg-toggle").onclick = () => { const r = $("reg"); r.classList.toggle("hidden"); $("b-reg-toggle").setAttribute("aria-expanded", String(!r.classList.contains("hidden"))); };
$("b-register").onclick = run(async () => {
  await api("/auth/register", { method: "POST", body: { username: $("r-user").value, password: $("r-pass").value, full_name: $("r-name").value, phone: $("r-phone").value || null } });
  toast("Đăng ký thành công, hãy đăng nhập"); $("reg").classList.add("hidden");
});
$("b-login").onclick = run(async () => {
  const r = await api("/auth/login", { method: "POST", body: { username: $("l-user").value, password: $("l-pass").value } });
  token = r.token; me = r.user; $("l-pass").value = ""; show();
});
$("l-pass").addEventListener("keydown", (e) => { if (e.key === "Enter") $("b-login").click(); });
function logout() {
  token = me = null; clearInterval(simTimer); clearInterval(pollTimer);
  $("app").classList.add("hidden"); $("auth-main").classList.remove("hidden"); $("auth-topbar").classList.remove("hidden");
  $("auth").classList.remove("hidden"); $("who").textContent = ""; $("who-role").textContent = ""; $("avatar-initial").textContent = "";
}
$("b-logout").onclick = logout;
$("b-bell").onclick = () => { const box = $("notif-box"); box.classList.toggle("hidden"); $("b-bell").setAttribute("aria-expanded", String(!box.classList.contains("hidden"))); };
$("b-readall").onclick = run(async () => { await api("/notifications/read-all", { method: "POST" }); await loadNotifs(); });
const ROLE = { admin: "Quản trị", staff: "Nhân viên", shipper: "Shipper", customer: "Khách hàng" };
function show() {
  $("auth-main").classList.add("hidden"); $("auth-topbar").classList.add("hidden"); $("app").classList.remove("hidden");
  $("who").textContent = me.full_name; $("who-role").textContent = ROLE[me.role];
  $("avatar-initial").textContent = (me.full_name || "?").trim().charAt(0).toUpperCase();
  render();
  clearInterval(pollTimer); pollTimer = setInterval(() => run(loadNotifs)(), 15000);
}
// Tự dựng menu sidebar từ tiêu đề (h2) của các panel vừa render, cuộn mượt tới panel khi bấm.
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
    document.getElementById(a.getAttribute("href").slice(1))?.scrollIntoView({ behavior: "smooth", block: "start" });
    nav.querySelectorAll("a").forEach((x) => x.classList.remove("active")); a.classList.add("active");
  }));
}

// ---------- thông báo ----------
async function loadNotifs() {
  const list = await api("/notifications"); const unread = list.filter((n) => !n.is_read).length;
  const c = $("bell-count"); c.textContent = unread > 99 ? "99+" : unread; c.classList.toggle("hidden", unread === 0);
  $("notifs").innerHTML = list.length ? list.slice(0, 20).map((n) => `<div class="item"><div class="top"><b>${esc(n.title)}</b><span class="muted">${fmtTime(n.created_at)}</span></div>${esc(n.message)} ${n.is_read ? "" : '<span class="badge b-bad">mới</span>'}</div>`).join("") : '<div class="empty">Chưa có thông báo.</div>';
}
async function render() { await loadNotifs(); await ({ customer: renderCustomer, staff: renderStaff, admin: renderStaff, shipper: renderShipper })[me.role](); buildSidebarNav(); }

// ---------- thành phần dùng chung ----------
function stepper(status) {
  if (["FAILED", "CANCELLED"].includes(status)) return `<div class="steps">${badge(status)}</div>`;
  const i = FLOW.indexOf(status);
  return `<div class="steps" aria-label="Tiến trình đơn">${FLOW.map((s, k) => `<span class="s ${k === i ? "cur" : ""}">${k < i ? "✓ " : ""}${esc(LABEL[s])}</span>`).join("→")}</div>`;
}
function orderCard(o, extra = "") {
  const canCancel = me.role !== "shipper" && (me.role === "customer" ? ["NEW", "CONFIRMED"] : ["NEW", "CONFIRMED", "ASSIGNED"]).includes(o.status);
  return `<div class="item"><div class="top"><b>${esc(o.order_code)}</b>${badge(o.status)}</div>
    <div class="muted">${esc(o.delivery_address)} · ${o.items.map((i) => esc(i.item_name) + " ×" + i.quantity).join(", ")}${o.deadline ? " · hạn " + fmtTime(o.deadline) : ""}</div>
    ${stepper(o.status)}
    <div class="actions">${canCancel ? `<button class="danger small" data-cancel="${o.order_id}">Hủy đơn</button>` : ""}${extra}</div></div>`;
}
// Sơ đồ tuyến (SVG): không cần nền bản đồ, nên không phụ thuộc dịch vụ bên ngoài.
function routeDiagram(r) {
  const pts = [{ lat: r.depot_lat, lng: r.depot_lng, kind: "depot", label: "Kho" }, ...r.stops.map((s) => ({ lat: s.lat, lng: s.lng, kind: s.status, label: String(s.seq), title: `${s.order_code} · ${LABEL[s.status]}` }))];
  const veh = r.live && r.live.last_location ? { lat: r.live.last_location.lat, lng: r.live.last_location.lng } : null;
  const all = veh ? [...pts, veh] : pts, W = 600, H = 240, pad = 30;
  const lats = all.map((p) => p.lat), lngs = all.map((p) => p.lng), k = Math.cos((lats.reduce((a, b) => a + b, 0) / lats.length) * Math.PI / 180);
  const minLat = Math.min(...lats), maxLat = Math.max(...lats), minLng = Math.min(...lngs), maxLng = Math.max(...lngs);
  const spanX = Math.max((maxLng - minLng) * k, 1e-5), spanY = Math.max(maxLat - minLat, 1e-5), sc = Math.min((W - 2 * pad) / spanX, (H - 2 * pad) / spanY);
  const ox = (W - spanX * sc) / 2, oy = (H - spanY * sc) / 2;
  const X = (lng) => ox + (lng - minLng) * k * sc, Y = (lat) => H - oy - (lat - minLat) * sc;
  const col = { depot: "var(--ink)", COMPLETED: "var(--ok)", FAILED: "var(--bad)", CANCELLED: "var(--muted)", PENDING: "var(--info)" };
  const line = pts.filter((p) => p.kind !== "CANCELLED").map((p) => `${X(p.lng).toFixed(1)},${Y(p.lat).toFixed(1)}`).join(" ");
  return `<svg class="diagram" viewBox="0 0 ${W} ${H}" role="img" aria-label="Sơ đồ tuyến: kho và ${r.stops.length} điểm giao">
    <polyline points="${line}" fill="none" stroke="var(--muted)" stroke-width="2" stroke-dasharray="6 4"/>
    ${pts.map((p) => `<g><title>${esc(p.title || "Kho xuất phát")}</title><circle cx="${X(p.lng).toFixed(1)}" cy="${Y(p.lat).toFixed(1)}" r="${p.kind === "depot" ? 9 : 11}" fill="${col[p.kind]}"/><text x="${X(p.lng).toFixed(1)}" y="${(Y(p.lat) + 4).toFixed(1)}" text-anchor="middle" style="fill:#fff;font-weight:700">${p.kind === "depot" ? "K" : esc(p.label)}</text></g>`).join("")}
    ${veh ? `<g><title>Vị trí xe</title><path d="M${X(veh.lng)} ${Y(veh.lat) - 11} l8 16 h-16 z" fill="var(--warn)" stroke="var(--ink)" stroke-width="1"/></g>` : ""}</svg>
    <div class="muted">Sơ đồ tuyến (không phải bản đồ nền): K = kho, số = thứ tự giao${veh ? ", ▲ = vị trí xe" : ""}. Xanh lá: đã giao · xanh dương: chờ · đỏ: thất bại.</div>`;
}
function routeCard(r) {
  const l = r.live, alerts = r.open_alerts || [];
  const metrics = l ? `<div class="metrics"><div class="metric"><span class="muted">ETA điểm kế</span><b>${l.current_eta_min ?? "–"} phút</b></div>
      <div class="metric"><span class="muted">ETA điểm cuối</span><b>${l.eta_to_last_stop_min ?? "–"} phút</b></div>
      <div class="metric"><span class="muted">Còn lại</span><b>${l.remaining_distance_km ?? "–"} km</b></div>
      <div class="metric"><span class="muted">Rủi ro trễ</span><b>${badge(l.delay_risk || "on_time")}</b></div></div>` : "";
  return `<div class="item"><div class="top"><b>Tuyến #${r.route_id} · ${esc(r.shipper_name)} (${esc(r.vehicle_id)})</b>${badge(r.status)}</div>
    <div class="muted">${r.stops.map((s) => `${s.seq}. ${esc(s.order_code)} ${badge(s.status)}`).join(" &nbsp; ")}${r.optimized ? " · đã tối ưu thứ tự" : ""}</div>
    ${alerts.map((a) => `<div class="item alert ${a.level}" role="alert"><b>${a.level === "late" ? "Đã trễ hạn" : "Nguy cơ trễ hạn"}</b> · ETA ${a.eta_min} phút${a.slack_min != null ? ` · dư địa ${a.slack_min} phút` : ""}</div>`).join("")}
    ${metrics}${routeDiagram(r)}</div>`;
}
const wireCancel = () => document.querySelectorAll("[data-cancel]").forEach((b) => (b.onclick = run(async () => {
  const reason = me.role === "customer" ? "Khách hàng hủy" : await ask("Hủy đơn hàng", "Lý do hủy"); if (reason === null) return;
  await api(`/orders/${b.dataset.cancel}/cancel`, { method: "POST", body: { reason } }); render();
})));

// ---------- nhân viên: thêm đơn vào tuyến đang chạy + mô phỏng what-if ----------
// (audit 12/2026: 2 API POST /routes/{id}/orders và /routes/{id}/simulate(/apply) đã có ở backend
// từ trước nhưng chưa có chỗ bấm trên giao diện — thêm phần này ngay dưới mỗi tuyến PLANNED/
// IN_PROGRESS trong panel "Tuyến" của nhân viên/quản trị. Chỉ STAFF mới gọi được 2 API này (xem
// api/routes.py, api/simulation.py), nên không thêm vào renderShipper.)
function staffRouteExtras(r, ready) {
  if (!["PLANNED", "IN_PROGRESS"].includes(r.status)) return "";
  const pending = r.stops.filter((s) => s.status === "PENDING");
  const addOpts = ready.map((o) => `<option value="${o.order_id}">${esc(o.order_code)} · ${esc(o.delivery_address)}</option>`).join("");
  const removeOpts = pending.map((s) => `<option value="${s.order_id}">${esc(s.order_code)}</option>`).join("");
  return `<div class="item">
    <h3>Tuyến #${r.route_id} · thêm đơn &amp; mô phỏng what-if</h3>
    <div class="actions">
      <select id="ao-${r.route_id}" ${ready.length ? "" : "disabled"} aria-label="Đơn cần thêm vào tuyến">${addOpts || '<option value="">(không có đơn đã xác nhận, chưa gán tuyến)</option>'}</select>
      <button class="small" data-add-order="${r.route_id}" ${ready.length ? "" : "disabled"}>Thêm vào tuyến này</button>
    </div>
    <details class="whatif">
      <summary>Mô phỏng what-if (xem trước, không đổi gì cho tới khi bấm Áp dụng)</summary>
      <div class="grid mt">
        <div class="field"><label for="sc-${r.route_id}">Kịch bản</label>
          <select id="sc-${r.route_id}" data-sim-scenario="${r.route_id}">
            <option value="vehicle_delay">Xe trễ X phút (chỉ xem trước, không áp dụng được)</option>
            <option value="remove_order">Gỡ một đơn khỏi tuyến</option>
            <option value="add_order">Thêm một đơn đã xác nhận</option>
          </select>
        </div>
        <div class="field" data-sim-field="vehicle_delay:${r.route_id}"><label for="sd-${r.route_id}">Số phút trễ</label><input id="sd-${r.route_id}" type="number" min="0" value="15"></div>
        <div class="field hidden" data-sim-field="remove_order:${r.route_id}"><label for="sr-${r.route_id}">Đơn cần gỡ</label><select id="sr-${r.route_id}">${removeOpts || '<option value="">(không có điểm chờ giao)</option>'}</select></div>
        <div class="field hidden" data-sim-field="add_order:${r.route_id}"><label for="sa-${r.route_id}">Đơn cần thêm</label><select id="sa-${r.route_id}">${addOpts || '<option value="">(không có đơn đã xác nhận)</option>'}</select></div>
      </div>
      <div class="actions">
        <button class="ghost small" data-sim-preview="${r.route_id}">Xem trước</button>
        <button class="small hidden" data-sim-apply="${r.route_id}">Áp dụng kết quả này</button>
      </div>
      <div id="simres-${r.route_id}"></div>
    </details>
  </div>`;
}
function renderSimResult(routeId, r) {
  const box = $("simres-" + routeId); if (!box) return;
  if (!r.feasible) { box.innerHTML = '<div class="item alert late" role="alert">Không khả thi: vi phạm hạn chót của một hoặc nhiều điểm còn lại.</div>'; return; }
  const s = r.result, d = r.delta, mins = (sec) => (sec == null ? "–" : Math.round(sec / 60));
  const signed = (v) => (v == null ? "–" : (v > 0 ? "+" : "") + v);
  box.innerHTML = `<div class="metrics">
    <div class="metric"><span class="muted">Tổng thời gian sau khi ${LABEL_SIM[r.scenario] || "thay đổi"}</span><b>${mins(s.total_time_s)} phút</b><span class="muted">${signed(d && Math.round(d.time_s / 60))} phút so với hiện tại</span></div>
    <div class="metric"><span class="muted">Số đơn trễ hạn</span><b>${s.late_count}</b><span class="muted">${signed(d && d.late_count)} so với hiện tại</span></div>
  </div>`;
}
const LABEL_SIM = { vehicle_delay: "xe trễ", remove_order: "gỡ đơn", add_order: "thêm đơn" };
function wireRouteExtras(ready) {
  document.querySelectorAll("[data-sim-scenario]").forEach((sel) => (sel.onchange = () => {
    const rid = sel.dataset.simScenario;
    ["vehicle_delay", "remove_order", "add_order"].forEach((sc) => document.querySelector(`[data-sim-field="${sc}:${rid}"]`)?.classList.toggle("hidden", sc !== sel.value));
    document.querySelector(`[data-sim-apply="${rid}"]`)?.classList.add("hidden");
    const box = $("simres-" + rid); if (box) box.innerHTML = "";
  }));
  document.querySelectorAll("[data-sim-preview]").forEach((b) => (b.onclick = run(async () => {
    const rid = b.dataset.simPreview, scenario = $("sc-" + rid).value, body = { scenario };
    if (scenario === "vehicle_delay") body.vehicle_delay_min = +$("sd-" + rid).value || 0;
    if (scenario === "remove_order") {
      const v = $("sr-" + rid).value; if (!v) throw new Error("Chưa chọn đơn cần gỡ"); body.remove_order_id = +v;
    }
    if (scenario === "add_order") {
      const v = $("sa-" + rid).value; if (!v) throw new Error("Chưa chọn đơn cần thêm");
      const order = ready.find((o) => String(o.order_id) === v); if (!order) throw new Error("Đơn không còn hợp lệ, hãy tải lại");
      body.add_order = { lat: order.lat, lng: order.lng, deadline: order.deadline || null };
    }
    const r = await api(`/routes/${rid}/simulate`, { method: "POST", body });
    renderSimResult(rid, r);
    document.querySelector(`[data-sim-apply="${rid}"]`)?.classList.toggle("hidden", scenario === "vehicle_delay" || !r.feasible);
  })));
  document.querySelectorAll("[data-sim-apply]").forEach((b) => (b.onclick = run(async () => {
    const rid = b.dataset.simApply, scenario = $("sc-" + rid).value, body = { scenario };
    if (scenario === "remove_order") body.remove_order_id = +$("sr-" + rid).value;
    if (scenario === "add_order") body.add_order_id = +$("sa-" + rid).value;
    await api(`/routes/${rid}/simulate/apply`, { method: "POST", body }); toast("Đã áp dụng"); render();
  })));
  document.querySelectorAll("[data-add-order]").forEach((b) => (b.onclick = run(async () => {
    const rid = b.dataset.addOrder, oid = +$("ao-" + rid).value; if (!oid) throw new Error("Chưa chọn đơn");
    await api(`/routes/${rid}/orders`, { method: "POST", body: { order_id: oid } }); toast("Đã thêm đơn vào tuyến"); render();
  })));
}

// ---------- khách hàng ----------
async function renderCustomer() {
  const orders = await api("/orders");
  $("panels").innerHTML = `<div class="panel"><h2>Tạo đơn hàng</h2><div class="grid">
      <div class="field"><label for="o-item">Tên hàng</label><input id="o-item" value="Hàng hóa"></div>
      <div class="field"><label for="o-qty">Số lượng</label><input id="o-qty" type="number" min="1" value="1"></div>
      <div class="field"><label for="o-addr">Địa chỉ giao</label><input id="o-addr" value="${esc(me.customer?.address || "")}"></div>
      <div class="field"><label for="o-lat">Vĩ độ</label><input id="o-lat" value="${me.customer?.lat ?? ""}" inputmode="decimal"></div>
      <div class="field"><label for="o-lng">Kinh độ</label><input id="o-lng" value="${me.customer?.lng ?? ""}" inputmode="decimal"></div>
      <div class="field"><label for="o-dl">Hạn giao (tùy chọn, giờ Việt Nam)</label><input id="o-dl" type="datetime-local"></div></div>
      <div class="actions"><button id="b-find" class="ghost">Tìm tọa độ theo địa chỉ</button><button id="b-order">Gửi đơn</button></div></div>
    <div class="panel"><h2>Đơn của tôi</h2>${orders.map((o) => orderCard(o)).join("") || '<div class="empty">Chưa có đơn nào.</div>'}</div>`;
  $("b-find").onclick = run(async () => {
    const r = await fetch(`/api/v1/geocode/search?q=${encodeURIComponent($("o-addr").value)}`); const d = await r.json();
    const first = (Array.isArray(d) ? d : d.results || [])[0]; if (!first) throw new Error("Không tìm thấy địa điểm (hoặc không có mạng)");
    $("o-lat").value = first.lat; $("o-lng").value = first.lng ?? first.lon; toast("Đã điền tọa độ");
  });
  $("b-order").onclick = run(async () => {
    const dl = $("o-dl").value ? new Date($("o-dl").value).toISOString() : null;
    await api("/orders", { method: "POST", body: { items: [{ item_name: $("o-item").value, quantity: +$("o-qty").value || 1 }], delivery_address: $("o-addr").value, lat: $("o-lat").value === "" ? null : +$("o-lat").value, lng: $("o-lng").value === "" ? null : +$("o-lng").value, deadline: dl } });
    toast("Đã tạo đơn"); render();
  });
  wireCancel();
}

// ---------- nhân viên / admin ----------
async function renderStaff() {
  const [orders, shippers, routes, alerts] = await Promise.all([api("/orders"), api("/shippers"), api("/routes"), api("/alerts")]);
  const ready = orders.filter((o) => o.status === "CONFIRMED");
  $("panels").innerHTML = `
    <div class="panel"><h2>Cảnh báo giao trễ đang mở (${alerts.length})</h2>${alerts.map((a) => `<div class="item alert ${a.level}" role="alert"><b>${esc(a.order_code)}</b> ${badge(a.level)} · ETA ${a.eta_min} phút · dư địa ${a.slack_min ?? "?"} phút</div>`).join("") || '<div class="empty">Không có cảnh báo.</div>'}</div>
    <div class="panel"><h2>Phân công tuyến nhiều điểm</h2><div class="grid">
      <div class="field"><label for="p-ship">Shipper</label><select id="p-ship">${shippers.map((s) => `<option value="${s.shipper_id}" ${s.status !== "AVAILABLE" ? "disabled" : ""}>${esc(s.full_name)} · ${esc(s.vehicle_id)} (${s.status === "AVAILABLE" ? "rảnh" : "bận"})</option>`).join("")}</select></div>
      <div class="field"><label for="p-depot">Kho xuất phát (vĩ độ, kinh độ)</label><input id="p-depot" value="10.7769, 106.7009"></div></div>
      <p class="muted" style="margin:12px 0 4px">Đơn đã xác nhận (chọn nhiều)</p>
      <div>${ready.map((o) => `<label style="display:flex;gap:8px;align-items:center;margin:4px 0"><input type="checkbox" class="pick" value="${o.order_id}" style="width:auto"> ${esc(o.order_code)} · ${esc(o.delivery_address)}</label>`).join("") || '<span class="muted">Chưa có đơn nào đã xác nhận.</span>'}</div>
      <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="p-opt" checked style="width:auto"> Tối ưu thứ tự giao (tối đa 5 điểm)</label>
      <div class="actions"><button id="b-route">Tạo tuyến</button></div></div>
    <div class="panel"><h2>Tuyến</h2>${routes.map((r) => routeCard(r) + staffRouteExtras(r, ready)).join("") || '<div class="empty">Chưa có tuyến.</div>'}</div>
    <div class="panel"><h2>Đơn hàng</h2>${orders.map((o) => orderCard(o, o.status === "NEW" ? `<button class="small" data-confirm="${o.order_id}">Xác nhận</button>` : "")).join("") || '<div class="empty">Chưa có đơn.</div>'}</div>`;
  document.querySelectorAll("[data-confirm]").forEach((b) => (b.onclick = run(async () => { await api(`/orders/${b.dataset.confirm}/confirm`, { method: "POST" }); render(); })));
  $("b-route").onclick = run(async () => {
    const [lat, lng] = $("p-depot").value.split(",").map((x) => parseFloat(x));
    const ids = [...document.querySelectorAll(".pick:checked")].map((c) => +c.value);
    await api("/routes", { method: "POST", body: { shipper_id: +$("p-ship").value, order_ids: ids, depot: { lat, lng }, optimize: $("p-opt").checked } });
    toast("Đã tạo tuyến"); render();
  });
  wireCancel();
  wireRouteExtras(ready);
}

// ---------- shipper ----------
async function renderShipper() {
  const routes = await api("/routes");
  $("panels").innerHTML = `<div class="panel"><h2>Tuyến được phân công</h2>${routes.map((r) => {
    let act = "";
    if (r.status === "PLANNED") act = `<button data-start="${r.route_id}">Bắt đầu giao</button>`;
    if (r.status === "IN_PROGRESS") act = `<button data-sim="${r.route_id}" data-trip="${esc(r.trip_id)}">Mô phỏng chạy theo đường dự kiến</button>
      <input id="g-${r.route_id}" placeholder="vĩ độ, kinh độ" aria-label="Vị trí GPS" style="max-width:200px"><button class="ghost" data-gps="${r.route_id}">Gửi vị trí</button>` +
      r.stops.filter((s) => s.status === "PENDING").map((s) => `<button class="danger small" data-fail="${r.route_id}:${s.order_id}">Giao thất bại ${esc(s.order_code)}</button>`).join("");
    return routeCard(r).replace(/<\/div>$/, `<div class="actions">${act}</div></div>`);
  }).join("") || '<div class="empty">Chưa có tuyến được phân công.</div>'}</div>`;
  document.querySelectorAll("[data-start]").forEach((b) => (b.onclick = run(async () => { await api(`/routes/${b.dataset.start}/start`, { method: "POST" }); render(); })));
  document.querySelectorAll("[data-gps]").forEach((b) => (b.onclick = run(async () => {
    const [lat, lng] = $("g-" + b.dataset.gps).value.split(",").map((x) => parseFloat(x));
    const r = await api(`/routes/${b.dataset.gps}/gps`, { method: "POST", body: { lat, lng, speed_kmh: 30 } }); toast(r.message || "Đã gửi vị trí"); render();
  })));
  document.querySelectorAll("[data-fail]").forEach((b) => (b.onclick = run(async () => {
    const [rid, oid] = b.dataset.fail.split(":"); const reason = await ask("Báo giao thất bại", "Lý do giao thất bại"); if (!reason) return;
    await api(`/routes/${rid}/orders/${oid}/fail`, { method: "POST", body: { reason } }); render();
  })));
  document.querySelectorAll("[data-sim]").forEach((b) => (b.onclick = run(() => simulate(b.dataset.sim, b.dataset.trip))));
}
// Phát lại các điểm GPS mô phỏng của hệ thống ETA (GET /api/v1/trips/{id}/replay) qua API của shipper.
async function simulate(routeId, tripId) {
  const rep = await (await fetch(`/api/v1/trips/${encodeURIComponent(tripId)}/replay?step_m=150`)).json();
  const pts = rep.points || []; if (!pts.length) throw new Error("Không có điểm mô phỏng");
  const start = Date.now() - (pts.length + 5) * 1000; let i = 0; toast(`Bắt đầu mô phỏng ${pts.length} điểm GPS`); clearInterval(simTimer);
  simTimer = setInterval(async () => {
    if (i >= pts.length) { clearInterval(simTimer); toast("Mô phỏng xong"); render(); return; }
    const p = pts[i]; const ts = new Date(start + i * 1000).toISOString(); i++;
    try {
      const r = await api(`/routes/${routeId}/gps`, { method: "POST", body: { lat: p.lat, lng: p.lng, speed_kmh: 30, timestamp: ts } });
      if (r.completed_stops?.length) render();
      if (r.route?.status === "COMPLETED") { clearInterval(simTimer); toast("Tuyến hoàn thành"); render(); }
    } catch (e) { clearInterval(simTimer); toast(e.message); }
  }, 350);
}
