"use strict";
if (sessionStorage.getItem("logout_reason")) { toast(sessionStorage.getItem("logout_reason")); sessionStorage.removeItem("logout_reason"); }
$("b-reg-toggle").onclick = () => { const r = $("reg"); r.classList.toggle("hidden"); $("b-reg-toggle").setAttribute("aria-expanded", String(!r.classList.contains("hidden"))); };
$("b-register").onclick = run(async () => {
  await api("/auth/register", { method: "POST", body: { username: $("r-user").value, password: $("r-pass").value, full_name: $("r-name").value, phone: $("r-phone").value || null } });
  toast("Đăng ký thành công, hãy đăng nhập"); $("reg").classList.add("hidden");
});
$("b-login").onclick = run(async () => {
  const r = await api("/auth/login", { method: "POST", body: { username: $("l-user").value, password: $("l-pass").value } });
  sessionStorage.setItem("ext_token", r.token);
  sessionStorage.setItem("ext_me", JSON.stringify({ ...r.user, must_change_password: r.must_change_password, temporary_password: r.temporary_password }));
  location.href = ROUTE_FOR_ROLE[r.user.role] || "index.html";
});
$("l-pass").addEventListener("keydown", (e) => { if (e.key === "Enter") $("b-login").click(); });
(function () {
  const meRaw = sessionStorage.getItem("ext_me");
  if (!meRaw) return;
  try { location.href = ROUTE_FOR_ROLE[JSON.parse(meRaw).role] || "index.html"; } catch { sessionStorage.clear(); }
})();
