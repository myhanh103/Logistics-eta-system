"use strict";
if (requireSession(["customer"])) { run(render)(); setInterval(() => run(refreshOrders)(), 10000); }

const ends = { from: null, to: null };
let options = [], chosen = null, optionsTurn = 0, sending = false;
let lastSend = null;

const FORM = ["a-from", "a-to", "o-item", "o-qty", "o-kg", "o-to-name", "o-to-phone", "o-note", "o-due"];
const draftKey = () => "ext_draft_" + me.user_id;
function readDraft() { try { return JSON.parse(localStorage.getItem(draftKey())); } catch { return null; } }
function saveDraft() { try { localStorage.setItem(draftKey(), JSON.stringify({ ends, lastSend, fields: FORM.map((id) => $(id).value) })); } catch {  } }

async function render() {
  await loadNotifs();
  const c = me.customer, draft = readDraft();
  ends.from = c?.lat != null ? { lat: c.lat, lng: c.lng, name: c.address } : null; ends.to = null; options = []; chosen = null;
  if (draft) { Object.assign(ends, draft.ends); lastSend = draft.lastSend; }
  const field = (id, label, hint, value) => `<div class="field" style="grid-column:1/-1"><label for="${id}">${label}</label><div class="with-button"><input id="${id}" value="${esc(value)}" placeholder="${hint}"><button type="button" class="ghost map-btn" id="${id}-map" aria-label="Chọn ${label.toLowerCase()} trên bản đồ"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/><circle cx="12" cy="10" r="3"/></svg>Bản đồ</button></div><div id="${id}-place" class="place" aria-live="polite"></div></div>`;
  $("panels").innerHTML = `<div class="panel"><h2>Đặt giao hàng</h2><div class="grid order-grid">
      ${field("a-from", "Điểm lấy hàng", "Shipper tới đây lấy hàng", c?.address || "")}
      ${field("a-to", "Điểm giao hàng", "Người nhận ở đâu", "")}
      <div class="field wide"><label for="o-item">Tên hàng</label><input id="o-item" value="Hàng hóa"></div>
      <div class="field"><label for="o-qty">Số lượng</label><input id="o-qty" type="number" min="1" value="1"></div>
      <div class="field"><label for="o-kg">Cân nặng một món (kg)</label><input id="o-kg" type="number" min="0" step="any" inputmode="decimal"></div>
      <div class="field"><label for="o-to-name">Tên người nhận (nếu không phải bạn)</label><input id="o-to-name" maxlength="100" autocomplete="off"></div>
      <div class="field"><label for="o-to-phone">Số điện thoại người nhận</label><input id="o-to-phone" type="tel" maxlength="20" autocomplete="off"></div>
      <div class="field wide"><label for="o-due">Giao trước (không bắt buộc)</label><input id="o-due" type="datetime-local"></div>
      <div class="field wide"><label for="o-note">Ghi chú cho shipper</label><input id="o-note" maxlength="500" placeholder="Tầng, hẻm, cổng, giờ gọi…"></div></div>
      <div id="o-roads" aria-live="polite"></div>
      <div class="actions order-bar"><button id="b-order">Đặt giao ngay</button></div></div>
    <div class="panel"><h2 id="my-orders-title" tabindex="-1">Đơn của tôi</h2><div id="my-orders"></div></div>`;
  if (draft) FORM.forEach((id, i) => { $(id).value = draft.fields[i] ?? ""; });
  wireEnd("from"); wireEnd("to");
  $("b-order").closest(".panel").addEventListener("input", saveDraft);
  $("b-order").onclick = run(sendOrder);
  await refreshOrders(); buildSidebarNav(); showEnd("from"); showEnd("to");
  if (ends.from && ends.to) loadRoads();
}

async function refreshOrders() {
  const box = $("my-orders"); if (!box) return;
  const html = (await api("/orders")).map((o) => orderCard(o)).join("") || '<div class="empty">Chưa có đơn nào. Chọn điểm lấy và điểm giao ở trên để đặt đơn đầu tiên.</div>';
  if (box.dataset.html === html) return;
  box.dataset.html = html; box.innerHTML = html; wireCancel();
}

function wireEnd(end) {
  const input = $("a-" + end);
  suggestPlaces(input, run(async (p) => {
    const house = input.value.match(/^\s*(\d[\w/]*)\s/)?.[1];
    input.value = (house && p.exact && !p.name.startsWith(house) ? house + " " : "") + p.name + (p.exact ? ", " + p.detail : "");
    ends[end] = p; await showEnd(end); await loadRoads();
  }));
  input.addEventListener("input", () => { ends[end] = null; showEnd(end); loadRoads(); });
  $(`a-${end}-map`).onclick = run(async () => {
    const p = await pickOnMap(ends[end]); if (!p) return;
    ends[end] = p; input.value = input.value.trim() || p.name;
    await showEnd(end); await loadRoads();
  });
}

const checkAddress = async (end) => (await api("/address-check", { method: "POST", body: { address: $("a-" + end).value, points: [{ lat: ends[end].lat, lng: ends[end].lng }] } }))[0];

async function showEnd(end) {
  const box = $(`a-${end}-place`), now = ends[end];
  if (!now) { box.innerHTML = '<span class="muted">Chọn một gợi ý hoặc bấm “Bản đồ”.</span>'; return; }
  const check = await checkAddress(end); if (now !== ends[end]) return;
  box.innerHTML = `Vị trí: <b>${esc(now.name)}</b>` +
    (now.exact === false ? '<br><span class="badge b-warn">Mới là giữa phường</span> <span class="muted">Mở bản đồ để chọn đúng nhà.</span>' : "") +
    (check.status === "mismatch" ? `<br><span class="badge b-bad">Khác địa chỉ bạn ghi</span> <span class="muted">${esc(check.note)}</span>` : "");
}

async function loadRoads() {
  saveDraft();
  const mine = ++optionsTurn, box = $("o-roads"); options = []; chosen = null; markReady();
  if (!ends.from || !ends.to) { box.innerHTML = ""; return; }
  box.innerHTML = '<p class="muted">Đang tìm các đường đi…</p>';
  let r;
  try { r = await api("/route-options", { method: "POST", body: { origin: pick(ends.from), destination: pick(ends.to) } }); } catch (e) { r = { options: [], note: e.message }; }
  if (mine !== optionsTurn) return;
  options = r.options; chosen = options.find((o) => o.recommended)?.route_id || null;
  if (!options.length) { box.innerHTML = `<p class="muted">${esc(r.note)}</p>`; return; }
  box.innerHTML = `<fieldset class="roads"><legend>Chọn đường đi</legend>${options.map((o, i) => `<label class="road"><input type="radio" name="road" value="${esc(o.route_id)}" ${o.route_id === chosen ? "checked" : ""}>
      <span><b>${o.recommended ? "Nhanh nhất" : "Đường khác " + options.slice(0, i + 1).filter((x) => !x.recommended).length}</b> <span class="muted">${o.distance_km} km · khoảng ${Math.round(o.duration_min)} phút</span></span></label>`).join("")}</fieldset>
    <iframe class="roads-map" id="roads-map" src="/?xem-duong=1" title="Bản đồ các đường đi"></iframe>`;
  box.querySelectorAll("input[name=road]").forEach((el) => (el.onchange = () => { chosen = el.value; drawRoads(); }));
}
const markReady = () => document.querySelector(".order-bar")?.classList.toggle("ready", !!(ends.from && ends.to));
const pick = ({ lat, lng }) => ({ lat, lng });
function drawRoads() {
  $("roads-map")?.contentWindow.postMessage({ type: "roads", options, chosen, origin: ends.from, destination: ends.to }, location.origin);
}
window.addEventListener("message", (e) => {
  if (e.origin !== location.origin) return;
  if (e.data?.type === "roads-ready") drawRoads();
  if (e.data?.type === "road-picked") { const el = document.querySelector(`input[name=road][value="${CSS.escape(e.data.route_id)}"]`); if (el) { el.checked = true; el.onchange(); } }
});

async function sendOrder() {
  if (sending) return;
  sending = true; $("b-order").disabled = true; $("b-order").textContent = "Đang gửi…";
  try { await submitOrder(); } finally { sending = false; const b = $("b-order"); b.disabled = false; b.textContent = "Đặt giao ngay"; }
}
async function submitOrder() {
  const wrong = (id, message) => { $(id).focus(); return new Error(message); };
  const name = $("o-item").value.trim(), qty = $("o-qty").value.trim(), kg = $("o-kg").value.trim();
  if (!name) throw wrong("o-item", "Tên hàng không được để trống");
  if (!/^\d+$/.test(qty) || +qty < 1) throw wrong("o-qty", "Số lượng phải là số nguyên từ 1 trở lên");
  if (kg && !(+kg >= 0)) throw wrong("o-kg", "Cân nặng phải là số từ 0 trở lên");
  const due = $("o-due").value ? new Date($("o-due").value) : null;
  if (due && due <= Date.now()) throw wrong("o-due", "Hạn giao phải ở tương lai");
  if (!ends.from) throw new Error("Hãy chọn điểm lấy hàng trong gợi ý hoặc trên bản đồ");
  if (!ends.to) throw new Error("Hãy chọn điểm giao hàng trong gợi ý hoặc trên bản đồ");
  for (const [end, what] of [["from", "lấy hàng"], ["to", "giao hàng"]]) {
    const check = await checkAddress(end);
    if (ends[end].exact === false && !confirm(`Điểm ${what} mới là giữa phường, shipper sẽ không tới đúng nhà. Vẫn đặt?`)) return;
    if (check.status === "mismatch" && !confirm(`Điểm ${what}: ${check.note}\n\nShipper sẽ chạy tới vị trí trên bản đồ, không phải địa chỉ ghi bằng chữ. Vẫn đặt?`)) return;
  }
  const item = { item_name: name, quantity: +qty, ...(kg ? { weight_kg: +kg } : {}) };
  const extra = Object.fromEntries([["recipient_name", "o-to-name"], ["recipient_phone", "o-to-phone"], ["note", "o-note"]].map(([key, id]) => [key, $(id).value.trim()]).filter(([, value]) => value));
  const road = options.find((o) => o.route_id === chosen);
  if (due && road && due - Date.now() < road.duration_min * 60000 && !confirm(`Riêng quãng đường đã mất khoảng ${Math.round(road.duration_min)} phút, đơn có thể tới sau hạn bạn chọn. Vẫn đặt?`)) return;
  const body = { items: [item], pickup_address: $("a-from").value, pickup_lat: ends.from.lat, pickup_lng: ends.from.lng,
    delivery_address: $("a-to").value, lat: ends.to.lat, lng: ends.to.lng, ...extra, ...(due ? { deadline: due.toISOString() } : {}) };
  const content = JSON.stringify([body, road?.distance_km]);
  if (lastSend?.content !== content) { lastSend = { content, key: newKey() }; saveDraft(); }
  $("b-order").textContent = "Đang tìm shipper…";
  const o = await api("/orders", { method: "POST", headers: { "Idempotency-Key": lastSend.key }, body: { ...body,
    ...(road ? { route_choice: { distance_km: road.distance_km, duration_min: road.duration_min, geometry: road.geometry } } : {}) } });
  lastSend = null; localStorage.removeItem(draftKey());
  toast(o.shipper ? `Đã tìm được shipper ${o.shipper.full_name}` : o.waiting_note || "Đã đặt đơn, đang tìm shipper rảnh"); await render();
  $("my-orders-title").focus();
}
const newKey = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
