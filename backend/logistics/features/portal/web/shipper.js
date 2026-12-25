"use strict";
const GPS_MIN_INTERVAL_MS = 5000;
const GPS_HEARTBEAT_MS = 60000;
const GPS_MAX_ACCURACY_M = 150;
const GPS_QUEUE_MAX = 5000;
const GPS_RETRY_MS = 15000;
let gpsWatch = null;
let gpsSending = false, gpsRetry = null, wakeLock = null;
const WAIT_OFF = "Đang nhận đơn, nhưng chưa bật vị trí nên hệ thống tạm tính bạn đang ở kho. Bật vị trí để được gán đơn gần bạn nhất.";
const FAR_KM = 0.3;
const WAIT_EVERY_MS = 60000;
let waitTimer = null, waitText = WAIT_OFF;
const waitKey = () => `ext_wait_${me.user_id}`;
let accepting = true, myRoutes = [], myVehicle = null;
let newestJob = null;
if (requireSession(["shipper"])) { run(checkNewJob)(); setInterval(() => run(checkNewJob)(), 10000); setInterval(drawTimers, 1000); }

const JOB_NOTICES = ["ASSIGNMENT", "NO_ANSWER", "EXCEPTION_RESOLVED"];
async function checkNewJob() {
  const job = (await api("/notifications")).find((n) => JOB_NOTICES.includes(n.type)), id = job ? job.notification_id : 0;
  if (id === newestJob) return;
  const first = newestJob === null;
  if (!first && job) { toast(job.title); navigator.vibrate?.([300, 150, 300]); }
  await render(); newestJob = id;
  if (first) resumeGps();
}
function drawTimers() {
  document.querySelectorAll(".answer-timer").forEach((el) => {
    const left = Math.max(0, Math.round((+el.dataset.until - Date.now()) / 1000));
    el.innerHTML = left ? `<b>Đơn mới đang chờ bạn trả lời: còn ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}.</b> Bấm “Bắt đầu giao” hoặc “Từ chối đơn”.`
      : "<b>Đã quá giờ trả lời.</b> Hãy bấm “Bắt đầu giao” hoặc “Từ chối đơn” ngay, đơn có thể chuyển cho người khác bất cứ lúc nào.";
  });
}
const kmBetween = (a, b) => { const r = Math.PI / 180, h = Math.sin((b.lat - a.lat) * r / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin((b.lng - a.lng) * r / 2) ** 2; return 12742 * Math.asin(Math.sqrt(h)); };

async function render() {
  await loadNotifs();
  await renderShipper();
  buildSidebarNav();
}

async function renderShipper() {
  const rank = { IN_PROGRESS: 0, PLANNED: 1 };
  const [list, exceptions, now] = await Promise.all([api("/routes"), api("/exceptions?status=OPEN"), api("/auth/me")]);
  accepting = now.shipper.accepting; myVehicle = now.shipper.vehicle;
  const routes = myRoutes = list.sort((a, b) => (rank[a.status] ?? 2) - (rank[b.status] ?? 2) || (a.status === "PLANNED" ? a.route_id - b.route_id : b.route_id - a.route_id));
  const running = routes.find((r) => r.status === "IN_PROGRESS");
  const free = !routes.some((r) => ["PLANNED", "IN_PROGRESS"].includes(r.status));
  if (!free || !accepting) stopWaiting();
  else if (!waitTimer && localStorage.getItem(waitKey())) armWaiting();
  const working = `<div class="panel"><h2>Nhận đơn quanh đây</h2><p class="muted" id="wait-status" role="status">${!accepting ? `Đang tạm nghỉ: hệ thống không gán đơn mới cho bạn.${free ? "" : " Tuyến đang có vẫn cần làm xong."}` : free ? esc(waitText) : "Đang nhận thêm đơn trên đường đi."}</p>
    <div class="actions">${accepting ? `${free && (!waitTimer || (localStorage.getItem(waitKey()) || "1") !== "1") ? '<button id="b-wait">Bật vị trí</button>' : ""}<button class="ghost" id="b-rest">Tạm nghỉ</button>${free ? '<button class="ghost" id="b-wait-map">Chọn vị trí của tôi trên bản đồ</button>' : ""}` : '<button id="b-rest">Nhận đơn lại</button>'}</div></div>`;
  const done = routes.filter((r) => !["PLANNED", "IN_PROGRESS"].includes(r.status));
  const noVehicle = myVehicle ? (myVehicle.status === "ACTIVE" ? "" : `<div class="panel"><h2>Xe đang tạm ngừng</h2><p>Xe ${esc(myVehicle.plate_number)} chưa hoạt động nên bạn chưa được gán đơn. Hãy hỏi quản lý.</p></div>`)
    : `<div class="panel" role="alert"><h2>Bạn chưa có xe</h2><p>Hệ thống chỉ gán đơn khi biết bạn chạy xe gì, chở được bao nhiêu. Khai xe xong là nhận đơn được ngay, không cần chờ duyệt.</p><div class="actions"><button id="b-vehicle">Khai xe của tôi</button></div></div>`;
  $("panels").innerHTML = `${noVehicle}${free && myVehicle ? working : ""}<div class="panel"><h2>Tuyến được phân công</h2>${routes.filter((r) => !done.includes(r)).map((r) => {
    let primary = "", secondary = "", danger = "", tools = "";
    const waiting = new Set(r.pickups.filter((p) => !p.confirmed_at).map((p) => p.pickup_id));
    const reported = exceptions.filter((e) => e.route_id === r.route_id && e.order_id == null);
    const broken = reported.some((e) => e.category === "VEHICLE_BREAKDOWN");
    const refusable = new Set(r.pickups.filter((p) => !p.confirmed_at && !p.from_route_id).map((p) => p.pickup_id));
    const canRefuse = ["PLANNED", "IN_PROGRESS"].includes(r.status) ? r.stops.filter((s) => s.status === "PENDING" && refusable.has(s.pickup_id)) : [];
    const refuse = canRefuse.map((s) => `<button class="ghost small" data-decline="${r.route_id}:${s.order_id}">Từ chối đơn ${esc(s.order_code)}</button>`).join("");
    if (r.status === "PLANNED") {
      primary = running
        ? `<p class="muted">Chạy sau khi xong tuyến #${running.route_id}</p>`
        : broken ? ""
        : `<button class="btn-primary-step" data-start="${r.route_id}">Bắt đầu giao</button>${r.answer_left_s != null ? `<div class="item alert at_risk answer-timer" role="timer" data-until="${Date.now() + r.answer_left_s * 1000}"></div>` : ""}`;
    }
    if (r.status === "IN_PROGRESS") {
      const pendingStops = r.stops.filter((s) => s.status === "PENDING");
      const tasks = [];
      pendingStops.forEach((s) => { if (!waiting.has(s.pickup_id)) tasks.push({ stop: s }); else if (!tasks.some((t) => t.pickup === s.pickup_id)) tasks.push({ pickup: s.pickup_id }); });
      const taskButton = ({ stop: s, pickup: id }, look) => s
        ? `<button class="${look}" data-deliver="${r.route_id}:${s.order_id}" ${s.needs_code ? 'data-code="1"' : ""}>Đã giao ${esc(s.order_code)}${s.arrived_at ? "" : " (chưa tới)"}</button>`
        : `<button class="${look}" data-pickup="${r.route_id}:${id}">Đã lấy hàng ${codesOf(r, id)}</button>`;
      const main = broken ? null : tasks.find((t) => t.stop?.arrived_at) || tasks[0];
      if (main) primary = taskButton(main, "btn-primary-step");
      secondary = tasks.filter((t) => t !== main).map((t) => taskButton(t, "ghost small")).join("");
      danger = pendingStops.filter((s) => !refusable.has(s.pickup_id)).map((s) => `<button class="danger small" data-fail="${r.route_id}:${s.order_id}">Giao thất bại ${esc(s.order_code)}</button>`).join("");
      tools = `<div class="shipper-gps-row">
          <button class="ghost small" data-watch="${r.route_id}" aria-pressed="${gpsWatch && gpsWatch.routeId === r.route_id}">${gpsWatch && gpsWatch.routeId === r.route_id ? "Tắt GPS" : "Bật GPS"}</button>
          <span class="muted" id="gps-status-${r.route_id}" role="status">${gpsWatch && gpsWatch.routeId === r.route_id ? esc(gpsWatch.status) : "GPS thiết bị: tắt. Trình duyệt chỉ cho định vị khi trang chạy trên HTTPS hoặc localhost."}</span>
        </div>
        <details class="whatif sim-tools">
          <summary>Công cụ thử</summary>
          <div class="actions">
            <button class="ghost small" data-sim="${r.route_id}" data-trip="${esc(r.trip_id)}">Mô phỏng cả tuyến</button>
            <button class="ghost small" data-sim="${r.route_id}" data-trip="${esc(r.trip_id)}" data-jam="1">Mô phỏng khi kẹt xe</button>
            <button class="ghost small" data-gps="${r.route_id}">Gửi vị trí trên bản đồ</button>
          </div>
          <div class="sim-out" id="sim-${r.route_id}" role="status"></div>
        </details>`;
    }
    const incidentBtn = ["PLANNED", "IN_PROGRESS"].includes(r.status) ? `<button class="ghost small" data-incident="${r.route_id}">Báo sự cố</button>` : "";
    const actionsHtml = (primary || secondary || refuse || incidentBtn || danger || tools)
      ? `<div class="shipper-actions">
          ${reported.length ? `<div class="item alert late" role="status"><b>Đã báo: ${reported.map((e) => esc(INCIDENT_LABEL[e.category] || "Sự cố")).join(", ")}.</b> Đang chờ quản lý xử lý${broken ? ", hãy ở lại với hàng" : ""}.</div>` : ""}
          ${primary ? `<div class="shipper-primary">${primary}</div>` : ""}
          ${secondary || refuse ? `<div class="actions">${secondary}${refuse}</div>` : ""}
          ${tools}
          ${(incidentBtn || danger) ? `<div class="shipper-danger-zone">${incidentBtn}${danger}</div>` : ""}
        </div>`
      : "";
    return routeCard(r).replace(/<\/div>$/, `${actionsHtml}</div>`);
  }).join("") || '<div class="empty">Chưa có tuyến nào.</div>'}
    ${done.length ? `<details class="whatif"><summary>Tuyến đã xong (${done.length})</summary>${done.map(routeCard).join("")}</details>` : ""}</div>${free ? "" : working}`;
  if ($("b-vehicle")) $("b-vehicle").onclick = run(() => declareVehicle(now.shipper.vehicle_id));
  drawTimers();
  if (gpsWatch && !routes.some((r) => r.route_id === gpsWatch.routeId && r.status === "IN_PROGRESS")) stopGps();
  if ($("b-rest")) $("b-rest").onclick = run(async () => { await api("/shippers/me/accepting", { method: "POST", body: { accepting: !accepting } }); toast(accepting ? "Đã tạm nghỉ, bạn sẽ không bị gán đơn mới" : "Đã nhận đơn trở lại"); await render(); });
  if ($("b-wait")) $("b-wait").onclick = startWaiting;
  if ($("b-wait-map")) {
    $("b-wait-map").onclick = run(async () => { const p = await pickOnMap(null); if (!p) return; localStorage.setItem(waitKey(), JSON.stringify({ lat: p.lat, lng: p.lng, name: p.name })); stopWaiting(); await sendPlace(p.lat, p.lng, p.name); armWaiting(); await render(); });
  }
  document.querySelectorAll("[data-watch]").forEach((b) => (b.onclick = () => (gpsWatch && gpsWatch.routeId === +b.dataset.watch ? stopGps("GPS thiết bị: đã tắt.") : startGps(+b.dataset.watch))));
  document.querySelectorAll("[data-start]").forEach((b) => (b.onclick = run(async () => { await api(`/routes/${b.dataset.start}/start`, { method: "POST" }); forgetChosenPlace(); await render(); startGps(+b.dataset.start); })));
  document.querySelectorAll("[data-gps]").forEach((b) => (b.onclick = run(async () => {
    const route = routes.find((r) => r.route_id === +b.dataset.gps), at = route.live?.last_location;
    const p = await pickOnMap(at && { ...at, name: "Vị trí gần nhất" }); if (!p) return;
    const r = await api(`/routes/${b.dataset.gps}/gps`, { method: "POST", body: { lat: p.lat, lng: p.lng, speed_kmh: 30 } }); toast(r.message || "Đã gửi vị trí"); render();
  })));
  document.querySelectorAll("[data-deliver]").forEach((b) => (b.onclick = run(async () => {
    const [rid, oid] = b.dataset.deliver.split(":");
    if (b.textContent.includes("(chưa tới)") && !confirm("Hệ thống chưa ghi nhận xe tới điểm này. Vẫn xác nhận đã giao? (khoảng cách tới điểm sẽ được lưu lại)")) return;
    const code = codeOf(rid, oid), send = (body) => api(`/routes/${rid}/orders/${oid}/deliver`, { method: "POST", body });
    if (!b.dataset.code) await send();
    else for (let f = { code: "", why: "" }, error = ""; ;) {
      f = await askForm(`Đã giao ${code}`, [
        { name: "code", label: "Mã nhận hàng khách đọc", value: f.code, inputmode: "numeric", autocomplete: "off", maxlength: 4, pattern: "[0-9]{4}" },
        { name: "why", label: "Hoặc lý do không có mã (vd. khách nhờ bảo vệ nhận)", value: f.why, maxlength: 255 }], "", error);
      if (!f) return;
      try { await send(f.code ? { code: f.code } : { no_code_reason: f.why.trim() || null }); break; } catch (e) { if (e.status && e.status !== 422) throw e; error = e.message; }
    }
    toast(`Đã xác nhận giao ${code}`); render();
  })));
  document.querySelectorAll("[data-pickup]").forEach((b) => (b.onclick = run(async () => {
    const [rid, pid] = b.dataset.pickup.split(":"), r = routeOf(rid), codes = codesOf(r, +pid);
    const km = r.live?.last_timestamp && r.live.last_location ? kmBetween(r.live.last_location, r.pickups.find((p) => p.pickup_id === +pid)) : null;
    if ((km === null || km > FAR_KM) && !confirm(`${km === null ? "Hệ thống chưa có vị trí của bạn." : `Vị trí gần nhất của bạn còn cách điểm lấy ${km.toFixed(1).replace(".", ",")} km.`} Bạn đã cầm hàng của đơn ${codes} chưa? Khách sẽ được báo ngay.`)) return;
    await api(`/routes/${rid}/pickups/${pid}/confirm`, { method: "POST" }); toast(`Đã ghi nhận lấy hàng ${codes}`); render();
  })));
  document.querySelectorAll("[data-fail]").forEach((b) => (b.onclick = run(async () => {
    const [rid, oid] = b.dataset.fail.split(":"); const body = await askFail(codeOf(rid, oid)); if (!body) return;
    await api(`/routes/${rid}/orders/${oid}/fail`, { method: "POST", body }); render();
  })));
  document.querySelectorAll("[data-decline]").forEach((b) => (b.onclick = run(async () => {
    const [rid, oid] = b.dataset.decline.split(":");
    const f = await askForm(b.textContent, [{ name: "reason", label: "Lý do (không bắt buộc)", maxlength: 255 }], "Hệ thống sẽ tìm shipper khác. Bạn sẽ không nhận lại đơn này."); if (!f) return;
    await api(`/routes/${rid}/orders/${oid}/decline`, { method: "POST", body: { reason: f.reason } }); toast("Đã từ chối, đang tìm shipper khác"); render();
  })));
  document.querySelectorAll("[data-incident]").forEach((b) => (b.onclick = run(async () => {
    const body = await askIncident(); if (!body) return;
    await api(`/routes/${b.dataset.incident}/exceptions`, { method: "POST", body }); toast("Đã báo sự cố cho quản lý"); render();
  })));
  document.querySelectorAll("[data-sim]").forEach((b) => (b.onclick = run(() => simulate(b.dataset.sim, b.dataset.trip, !!b.dataset.jam))));
}
const routeOf = (rid) => myRoutes.find((r) => r.route_id === +rid);
const codeOf = (rid, oid) => routeOf(rid).stops.find((s) => s.order_id === +oid).order_code;
const codesOf = (r, pickupId) => r.stops.filter((s) => s.status === "PENDING" && s.pickup_id === pickupId).map((s) => esc(s.order_code)).join(", ");
async function simulate(routeId, tripId, jam) {
  clearInterval(simTimer);
  const r = await api(`/trips/${encodeURIComponent(tripId)}/simulate-run${jam ? "?jam_at=0" : ""}`);
  const clock = (iso) => new Date(iso).toLocaleTimeString("vi-VN", { timeZone: TZ, hour12: false, hour: "2-digit", minute: "2-digit" });
  let i = 0;
  const draw = () => {
    const box = $("sim-" + routeId); if (!box) return clearInterval(simTimer);
    const f = r.frames[i], done = i === r.frames.length - 1;
    box.innerHTML = `<p><b>Mô phỏng${r.jam ? " (kẹt 1 km, 8 km/h)" : ""}</b> · ${clock(f.at)} · ${Math.round(f.progress * 100)}%${f.jammed ? " · đang kẹt xe" : ""}</p>
      <progress max="1" value="${f.progress}" style="width:100%"></progress>
      <p>${f.next_stop ? `Tới ${esc(f.next_stop)} sau ${f.eta_next_min} phút ${badge(f.delay_risk)}` : "Đã giao hết các điểm"}</p>` +
      (done ? `<table><thead><tr><th>Điểm</th><th>Dự báo tới</th><th>${r.jam ? "Khi kẹt xe" : "Mô phỏng"}</th><th>Hạn</th></tr></thead><tbody>${r.stops.map((s) =>
        `<tr><td>${esc(s.order_id)}</td><td>${clock(s.planned_at)}</td><td>${clock(s.simulated_at)}${s.delay_min >= 0.5 ? ` (+${Math.round(s.delay_min)} phút)` : ""}</td><td>${s.deadline ? fmtTime(s.deadline) + (s.late ? " " + badge("late") : "") : "–"}</td></tr>`).join("")}</tbody></table>` : "");
    if (done) clearInterval(simTimer); else i++;
  };
  draw(); simTimer = setInterval(draw, 250);
}

async function declareVehicle(plate) {
  let v = { plate_number: plate || "", capacity_kg: "" }, error = "";
  for (;;) {
    v = await askForm("Khai xe của tôi", [{ name: "plate_number", label: "Biển số xe", value: v.plate_number, required: "", maxlength: 20 },
      { name: "vehicle_type", label: "Loại xe", options: [["MOTORBIKE", "Xe máy"], ["VAN", "Xe van"], ["TRUCK", "Xe tải"]] },
      { name: "capacity_kg", label: "Chở được tối đa (kg)", value: v.capacity_kg, type: "number", min: 1, max: 50000, step: "any", required: "" }], "Quản lý sẽ nhận được thông báo về xe này.", error);
    if (!v) return;
    try { await api("/shippers/me/vehicle", { method: "PUT", body: { ...v, capacity_kg: +v.capacity_kg } }); toast("Đã khai xe, bạn nhận đơn được rồi"); return render(); } catch (e) { error = e.message; }
  }
}

function setWaitText(t) { waitText = t; const el = $("wait-status"); if (el) el.textContent = t; }
async function sendPlace(lat, lng, name) {
  const r = await api("/shippers/me/location", { method: "POST", body: { lat, lng } });
  setWaitText(`Đang chờ đơn ở gần ${name || "vị trí hiện tại"}. Cập nhật lúc ${new Date().toLocaleTimeString("vi-VN", { timeZone: TZ, hour12: false })}.`);
  if (r.has_work) { toast("Bạn có đơn mới"); render(); }
}
function forgetChosenPlace() {
  if ((localStorage.getItem(waitKey()) || "1") !== "1") localStorage.setItem(waitKey(), "1");
}
function startWaiting() {
  localStorage.setItem(waitKey(), "1"); stopWaiting();
  if (!armWaiting()) return toast("Trình duyệt chỉ cho định vị trên HTTPS hoặc localhost. Hãy dùng nút chọn vị trí trên bản đồ.");
  render();
}
function armWaiting() {
  const chosen = JSON.parse(localStorage.getItem(waitKey()) || "1");
  if (chosen !== 1) {
    const report = run(() => sendPlace(chosen.lat, chosen.lng, chosen.name));
    waitTimer = setInterval(report, WAIT_EVERY_MS); report();
    return true;
  }
  if (!navigator.geolocation || !window.isSecureContext) return false;
  const ask = () => navigator.geolocation.getCurrentPosition((pos) => run(() => sendPlace(pos.coords.latitude, pos.coords.longitude))(),
    (e) => { if (e.code === 1) { localStorage.removeItem(waitKey()); stopWaiting("Bạn đã từ chối quyền vị trí. Hãy chọn vị trí trên bản đồ."); render(); } else setWaitText("Chưa định vị được, sẽ thử lại."); }, GPS_OPTIONS);
  waitTimer = setInterval(ask, WAIT_EVERY_MS); waitText = "Đang lấy vị trí…"; ask();
  return true;
}
function stopWaiting(text = WAIT_OFF) { clearInterval(waitTimer); waitTimer = null; waitText = text; }

function setGpsStatus(text) {
  if (!gpsWatch) return;
  gpsWatch.status = text; const el = $("gps-status-" + gpsWatch.routeId); if (el) el.textContent = text;
}
async function keepScreenOn() {
  if (!gpsWatch || document.visibilityState !== "visible" || !("wakeLock" in navigator)) return;
  try { const lock = await navigator.wakeLock.request("screen"); if (gpsWatch) wakeLock = lock; else lock.release(); } catch { wakeLock = null; }
}
document.addEventListener("visibilitychange", () => { if (gpsWatch && document.visibilityState === "visible") { keepScreenOn(); pollPosition(); flushGps(); } });
window.addEventListener("online", () => flushGps());

const gpsQueueKey = () => `ext_gps_queue_${me.user_id}`;
function gpsQueue() { try { return JSON.parse(localStorage.getItem(gpsQueueKey())) || []; } catch { return []; } }
function saveGpsQueue(q) { try { localStorage.setItem(gpsQueueKey(), JSON.stringify(q.slice(-GPS_QUEUE_MAX))); } catch { toast("Bộ nhớ trình duyệt đầy, không lưu được GPS chờ gửi"); } }

const GPS_OPTIONS = { enableHighAccuracy: true, maximumAge: 0, timeout: 20000 };
const pollPosition = () => navigator.geolocation.getCurrentPosition(onGpsPosition, onGpsError, GPS_OPTIONS);
function startGps(routeId) {
  if (!navigator.geolocation) return toast("Trình duyệt này không hỗ trợ định vị (geolocation). Hãy dùng Chrome/Edge/Firefox/Safari bản mới.");
  if (!window.isSecureContext) return toast("Trình duyệt chỉ cho phép định vị khi trang chạy trên HTTPS hoặc localhost. Hãy mở trang qua HTTPS (hoặc http://localhost).");
  stopGps();
  gpsWatch = { id: null, routeId, lastKept: 0, status: "GPS thiết bị: đang chờ vị trí…" };
  gpsWatch.id = navigator.geolocation.watchPosition(onGpsPosition, onGpsError, GPS_OPTIONS);
  gpsWatch.beat = setInterval(() => { if (gpsWatch && Date.now() - gpsWatch.lastKept >= GPS_HEARTBEAT_MS) pollPosition(); }, GPS_HEARTBEAT_MS);
  sessionStorage.setItem("ext_gps_route", routeId);
  keepScreenOn(); render();
}
function resumeGps() {
  const routeId = +sessionStorage.getItem("ext_gps_route");
  if (routeId && document.querySelector(`[data-watch="${routeId}"]`)) startGps(routeId);
  flushGps();
}
function stopGps(msg) {
  if (!gpsWatch) return;
  navigator.geolocation.clearWatch(gpsWatch.id); clearInterval(gpsWatch.beat); gpsWatch = null;
  sessionStorage.removeItem("ext_gps_route");
  if (wakeLock) { wakeLock.release().catch(() => {}); wakeLock = null; }
  if (msg) { toast(msg); render(); }
}
function onGpsPosition(pos) {
  const w = gpsWatch; if (!w) return;
  const { latitude, longitude, speed, accuracy } = pos.coords;
  if (accuracy > GPS_MAX_ACCURACY_M) return setGpsStatus(`GPS thiết bị: tín hiệu yếu (sai số ~${Math.round(accuracy)} m), đang chờ tốt hơn…`);
  if (pos.timestamp - w.lastKept < GPS_MIN_INTERVAL_MS) return;
  w.lastKept = pos.timestamp;
  const q = gpsQueue();
  q.push({ routeId: w.routeId, lat: latitude, lng: longitude, accuracy_m: accuracy, timestamp: new Date(pos.timestamp).toISOString(),
    speed_kmh: speed != null && isFinite(speed) ? Math.min(200, Math.max(0, speed * 3.6)) : undefined });
  saveGpsQueue(q); flushGps();
}
async function flushGps() {
  if (gpsSending) return;
  gpsSending = true; clearTimeout(gpsRetry);
  try {
    for (let q = gpsQueue(); q.length; q = gpsQueue()) {
      const { routeId, ...body } = q[0];
      let r = null;
      try { r = await api(`/routes/${routeId}/gps`, { method: "POST", body }); } catch (e) {
        if (!e.status || e.status === 401 || e.status === 429 || e.status >= 500) {
          setGpsStatus(`GPS thiết bị: chưa gửi được, đang giữ ${q.length} điểm để gửi bù. Đừng khoá màn hình.`);
          gpsRetry = setTimeout(flushGps, GPS_RETRY_MS); return;
        }
        if ([403, 404, 409].includes(e.status)) {
          saveGpsQueue(gpsQueue().filter((p) => p.routeId !== routeId));
          if (gpsWatch && gpsWatch.routeId === routeId) { stopGps(); toast("Tuyến đã kết thúc, đã tắt GPS."); render(); }
          continue;
        }
        setGpsStatus("GPS thiết bị: máy chủ từ chối một điểm — " + e.message);
      }
      const rest = gpsQueue().slice(1); saveGpsQueue(rest);
      if (!r) continue;
      if (r.ignored) setGpsStatus("GPS thiết bị: bỏ qua một điểm vì vị trí nhảy bất thường, đang chờ điểm tiếp theo");
      else setGpsStatus(`GPS thiết bị: đã gửi điểm lúc ${new Date(body.timestamp).toLocaleTimeString("vi-VN", { timeZone: TZ, hour12: false })} (sai số ~${Math.round(body.accuracy_m)} m)` +
        (rest.length ? ` · còn ${rest.length} điểm gửi bù` : "") + (wakeLock && !wakeLock.released ? " · đang giữ màn hình sáng" : " · đừng khoá màn hình"));
      showLive(r.route, !rest.length);
    }
  } finally { gpsSending = false; }
}
function showLive(fresh, last) {
  const known = fresh && routeOf(fresh.route_id); if (!known) return;
  const stage = (r) => r.status + r.stops.map((s) => `${s.order_id}${s.status}${!!s.arrived_at}`);
  known.live = fresh.live;
  const box = $("live-" + fresh.route_id); if (box) box.outerHTML = routeLive(fresh);
  if (last && stage(fresh) !== stage(known)) render();
}
function onGpsError(err) {
  const msg = err.code === 1 ? "Bạn đã từ chối quyền vị trí. Hãy cho phép trang này truy cập vị trí trong cài đặt trình duyệt rồi bật lại."
    : err.code === 2 ? "Không xác định được vị trí (mất tín hiệu GPS/mạng). Sẽ tiếp tục thử."
    : err.code === 3 ? "Hết thời gian chờ định vị. Sẽ tiếp tục thử." : "Lỗi định vị: " + err.message;
  if (err.code === 1) stopGps(msg); else { setGpsStatus("GPS thiết bị: " + msg); }
}

const FAIL_REASONS = [["CUSTOMER_UNAVAILABLE", "Khách vắng nhà"], ["WRONG_ADDRESS", "Sai địa chỉ"], ["REFUSED", "Khách từ chối nhận"], ["DAMAGED", "Hàng hư hỏng"], ["OTHER", "Lý do khác (bắt buộc ghi chú)"]];
const askFail = (code) => askReason(`Báo giao thất bại ${code}`, FAIL_REASONS, (code, text) => ({ reason_code: code, ...(text ? { reason: text } : {}) }));
const INCIDENTS = [["VEHICLE_BREAKDOWN", "Xe hỏng (xe chuyển sang bảo trì)"], ["CAPACITY_VIOLATION", "Quá tải trọng"], ["OTHER", "Sự cố khác (bắt buộc ghi chú)"]];
const INCIDENT_LABEL = { VEHICLE_BREAKDOWN: "Xe hỏng", CAPACITY_VIOLATION: "Quá tải trọng", GPS_LOST: "Mất GPS", MISSED_WINDOW: "Lỡ giờ giao", OTHER: "Sự cố khác" };
const askIncident = () => askReason("Báo sự cố", INCIDENTS, (category, text) => ({ category, ...(text ? { note: text } : {}) }));
function askReason(title, options, build) {
  return new Promise((resolve) => {
    const dlg = $("dlg"), sel = $("dlg-code"), note = $("dlg-input");
    $("dlg-title").textContent = title; $("dlg-label").textContent = "Ghi chú (bắt buộc nếu chọn mục khác)";
    sel.innerHTML = options.map(([c, l]) => `<option value="${c}">${esc(l)}</option>`).join(""); note.value = "";
    $("dlg-code-box").classList.remove("hidden");
    dlg.onclose = () => {
      $("dlg-code-box").classList.add("hidden");
      if (dlg.returnValue !== "ok") return resolve(null);
      const text = note.value.trim();
      if (sel.value === "OTHER" && !text) { toast("Chọn mục khác thì cần nhập ghi chú"); return resolve(null); }
      resolve(build(sel.value, text));
    };
    dlg.returnValue = ""; dlg.showModal(); sel.focus();
  });
}
