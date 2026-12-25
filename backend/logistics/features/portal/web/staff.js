"use strict";
if (requireSession(["admin", "manager"])) run(render)();

async function render() {
  await loadNotifs();
  await renderStaff();
  buildSidebarNav();
}

function shipperBlock(s) {
  if (s.status !== "AVAILABLE") return "bận";
  if (!s.fleet_vehicle_status) return "chưa có xe";
  if (s.fleet_vehicle_status === "MAINTENANCE") return "xe bảo trì";
  if (s.fleet_vehicle_status !== "ACTIVE") return "xe ngừng hoạt động";
  return "";
}

async function renderStaff() {
  const [orders, shippers, routes, alerts, depots] = await Promise.all([api("/orders"), api("/shippers"), api("/routes"), api("/alerts"), api("/depots")]);
  let depot = depots[0] || { lat: 10.7769, lng: 106.7009, name: "Phường Sài Gòn" };
  const ready = orders.filter((o) => o.status === "CONFIRMED" && !o.waiting_for_pickup);
  $("panels").innerHTML = `
    <div class="panel"><h2>Cảnh báo giao trễ đang mở (${alerts.length})</h2>${alerts.map((a) => `<div class="item alert ${a.level}" role="alert"><b>${esc(a.order_code)}</b> ${badge(a.level)} · ETA ${a.eta_min} phút · dư địa ${a.slack_min ?? "?"} phút</div>`).join("") || '<div class="empty">Không có cảnh báo.</div>'}</div>
    <div class="panel"><h2>Phân công tuyến nhiều điểm</h2><div class="grid">
      <div class="field"><label for="p-ship">Shipper</label><select id="p-ship">${shippers.map((s) => { const why = shipperBlock(s); return `<option value="${s.shipper_id}" ${why ? "disabled" : ""}>${esc(s.full_name)} · ${esc(s.fleet_plate || s.vehicle_id)} (${why || (s.accepting ? "rảnh" : "đang nghỉ, hãy gọi trước")})</option>`; }).join("")}</select></div>
      <div class="field"><label for="p-depot">Kho xuất phát</label><select id="p-depot">${(depots.length ? depots : [depot]).map((d, i) => `<option value="${i}">${esc(d.name)}</option>`).join("")}<option value="map">Nơi khác, chọn trên bản đồ…</option></select></div></div>
      <p class="muted" style="margin:12px 0 4px">Đơn đã xác nhận (chọn nhiều)</p>
      <div>${ready.map((o) => `<label style="display:flex;gap:8px;align-items:center;margin:4px 0"><input type="checkbox" class="pick" value="${o.order_id}" style="width:auto"> ${esc(o.order_code)} · ${esc(o.delivery_address)}</label>`).join("") || '<span class="muted">Chưa có đơn nào đã xác nhận.</span>'}</div>
      <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="p-opt" checked style="width:auto"> Tối ưu thứ tự giao (tối đa 5 điểm)</label>
      <div class="actions"><button id="b-route">Tạo tuyến</button></div></div>
    <div class="panel"><h2>Tuyến</h2>${routes.map((r) => routeCard(r) + staffRouteExtras(r, ready)).join("") || '<div class="empty">Chưa có tuyến.</div>'}</div>
    <div class="panel"><h2>Đơn hàng</h2>${orders.map((o) => orderCard(o, (o.status === "NEW" ? `<button class="small" data-confirm="${o.order_id}">Xác nhận</button>` : "") + (o.waiting_for_pickup && ["NEW", "CONFIRMED"].includes(o.status) ? `<button class="small" data-dispatch="${o.order_id}">Tìm shipper</button>` : "") + (o.status === "FAILED" ? `<button class="small" data-redeliver="${o.order_id}">Giao lại</button>` : ""))).join("") || '<div class="empty">Chưa có đơn.</div>'}</div>`;
  document.querySelectorAll("[data-dispatch]").forEach((b) => (b.onclick = run(async () => { const o = await api(`/orders/${b.dataset.dispatch}/dispatch`, { method: "POST" }); toast(o.shipper ? `Đã gán cho ${o.shipper.full_name}` : "Chưa có shipper phù hợp, xem lý do ở chuông thông báo"); render(); })));
  document.querySelectorAll("[data-confirm]").forEach((b) => (b.onclick = run(async () => { await api(`/orders/${b.dataset.confirm}/confirm`, { method: "POST" }); render(); })));
  document.querySelectorAll("[data-redeliver]").forEach((b) => (b.onclick = run(async () => {
    const reason = await ask("Giao lại đơn thất bại", "Ghi chú (tùy chọn, vd. khách hẹn lại)"); if (reason === null && $("dlg").returnValue !== "ok") return;
    await api(`/orders/${b.dataset.redeliver}/redeliver`, { method: "POST", body: reason ? { reason } : {} }); toast("Đơn đã về 'Đã xác nhận', có thể xếp vào tuyến mới"); render();
  })));
  $("p-depot").onchange = run(async (e) => {
    const sel = e.target;
    if (sel.value !== "map") { depot = sel.selectedOptions[0].place || depots[+sel.value] || depot; return; }
    const p = await pickOnMap(depot);
    if (!p) { sel.value = "0"; depot = depots[0] || depot; return; }
    const opt = new Option(p.name, "picked"); opt.place = depot = p;
    sel.querySelector('[value="picked"]')?.remove(); sel.add(opt, sel.options.length - 1); sel.value = "picked";
  });
  $("b-route").onclick = run(async () => {
    const ids = [...document.querySelectorAll(".pick:checked")].map((c) => +c.value);
    const r = await api("/routes", { method: "POST", body: { shipper_id: +$("p-ship").value, order_ids: ids, depot: { lat: depot.lat, lng: depot.lng }, optimize: $("p-opt").checked } });
    toast(["Đã tạo tuyến", ...(r.warnings || [])].join(" · ")); render();
  });
  wireCancel();
  wireRouteExtras(ready);
}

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
      <button class="small" data-cancel-route="${r.route_id}">Hủy tuyến</button>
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
  document.querySelectorAll("[data-cancel-route]").forEach((b) => (b.onclick = run(async () => {
    const reason = (prompt(`Lý do hủy tuyến #${b.dataset.cancelRoute}?`) || "").trim();
    if (!reason) return;
    await api(`/routes/${b.dataset.cancelRoute}/cancel`, { method: "POST", body: { reason } });
    toast("Đã hủy tuyến; đơn chưa giao trở về 'Đã xác nhận'"); render();
  })));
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
