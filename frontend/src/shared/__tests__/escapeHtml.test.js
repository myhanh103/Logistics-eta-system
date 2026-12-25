import { describe, expect, it } from "vitest";

import { escapeHtml } from "../escapeHtml";

describe("escapeHtml", () => {
  it("escape 5 ký tự HTML và chấp nhận null/số", () => {
    expect(escapeHtml(`<a href="x">'&'</a>`)).toBe("&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;");
    expect(escapeHtml(null)).toBe("");
    expect(escapeHtml(7)).toBe("7");
  });
});
