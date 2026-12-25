import fs from "node:fs";
import path from "node:path";
import { vi } from "vitest";

const WEB = path.resolve(process.cwd(), "../backend/logistics/features/portal/web");
const read = (file) => fs.readFileSync(path.join(WEB, file), "utf8");
export const settle = (ms = 0) => new Promise((resolve) => setTimeout(resolve, ms));

HTMLDialogElement.prototype.showModal = function () {
  this.open = true;
};
HTMLDialogElement.prototype.close = function (value) {
  this.open = false;
  if (value !== undefined) this.returnValue = value;
  this.onclose?.(new Event("close"));
};

export async function openExtPage(name, { me, server, geolocation, exposed = "", permissions }) {
  document.body.innerHTML = read(`${name}.html`)
    .match(/<body>([\s\S]*)<\/body>/)[1]
    .replace(/<script[^>]*><\/script>/g, "");
  sessionStorage.setItem("ext_token", "tok");
  sessionStorage.setItem("ext_me", JSON.stringify(me));
  const calls = [];
  const fetch = async (url, opts = {}) => {
    const call = {
      method: opts.method || "GET",
      path: url.replace("/ext/api", ""),
      body: opts.body && JSON.parse(opts.body),
      headers: opts.headers,
    };
    calls.push(call);
    try {
      return new Response(JSON.stringify((await server(call.method, call.path, call.body, call.headers)) ?? {}));
    } catch (e) {
      if (e.status) return new Response(JSON.stringify({ detail: e.detail }), { status: e.status });
      throw new TypeError("Failed to fetch");
    }
  };
  const ticks = [];
  const confirm = vi.fn(() => true);
  const navigator = { geolocation, permissions, vibrate: vi.fn(), onLine: true };
  const run = new Function(
    ...["fetch", "setInterval", "confirm", "navigator", "isSecureContext"],
    `${read("common.js")}\n${read(`${name}.js`)}\nreturn { toast, ${exposed} };`,
  );
  Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
  const page = run(fetch, (fn, ms) => ticks.push({ fn, ms }), confirm, navigator, true);
  await settle(20);
  return {
    calls,
    confirm,
    navigator,
    page,
    tick: async (ms) => {
      ticks.filter((t) => t.ms === ms).forEach((t) => t.fn());
      await settle(20);
    },
  };
}

export const sent = (calls, method, path) => calls.filter((c) => c.method === method && c.path === path);
export const text = () => document.getElementById("panels").textContent.replace(/\s+/g, " ");
export const toastText = () => document.getElementById("msg").textContent;
export const button = (label) => [...document.querySelectorAll("button")].find((b) => b.textContent.includes(label));
export async function submitDialog(values = {}, answer = "ok") {
  const dialog = [...document.querySelectorAll("dialog")].findLast((d) => d.open);
  for (const [k, v] of Object.entries(values)) dialog.querySelector(`[name="${k}"]`).value = v;
  dialog.close(answer);
  await settle(20);
}
