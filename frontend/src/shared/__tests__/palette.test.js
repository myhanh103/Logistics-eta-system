import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { PALETTE } from "../palette";

const css = readFileSync("src/index.css", "utf8");
const root = css.slice(css.indexOf(":root {"), css.indexOf("}", css.indexOf(":root {")));
const token = (name) => root.match(new RegExp(`--${name}: (#[0-9a-f]{6});`))?.[1];

function luminance(hex) {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe("bảng màu Logistics Intelligence", () => {
  it("màu cho bản đồ trùng với biến CSS", () => {
    const names = {
      ink: "foreground",
      sand: "chart-2",
      skyBlue: "chart-3",
      historical: "chart-4",
      critical: "destructive",
    };
    for (const [key, hex] of Object.entries(PALETTE)) expect(token(names[key] || key), key).toBe(hex);
  });

  it("chữ đủ tương phản 4.5:1 trên mọi nền được dùng", () => {
    const surfaces = ["background", "card", "secondary", "ai-surface", "row-hover", "row-selected"];
    for (const text of [
      "foreground",
      "secondary-text-strong",
      "primary-ink",
      "destructive-ink",
      "success-ink",
      "warning-ink",
    ])
      for (const surface of surfaces)
        expect(contrast(token(text), token(surface)), `${text} trên ${surface}`).toBeGreaterThanOrEqual(4.5);
    for (const text of ["secondary-text", "primary", "destructive"])
      expect(contrast(token(text), token("card")), text).toBeGreaterThanOrEqual(4.5);
    expect(contrast("#ffffff", token("primary"))).toBeGreaterThanOrEqual(4.5);
    expect(contrast("#94a3b8", token("sidebar"))).toBeGreaterThanOrEqual(4.5);
  });

  it("trang khách và shipper dùng cùng màu với dashboard", () => {
    const ext = readFileSync("../backend/logistics/features/portal/web/styles.css", "utf8").toLowerCase();
    const pairs = {
      bg: "background",
      card: "card",
      ink: "foreground",
      line: "border",
      pri: "primary",
      sidebar: "sidebar",
      ok: "success-ink",
      warn: "warning-ink",
      bad: "destructive-ink",
    };
    for (const [name, main] of Object.entries(pairs)) expect(ext, name).toContain(`--${name}:${token(main)};`);
  });
});
