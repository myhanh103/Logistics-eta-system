import { afterEach, describe, expect, it, vi } from "vitest";

import { apiRequest, extApiRequest, REQUEST_TIMEOUT_MS, setToken } from "../api";

function hangingFetch() {
  return vi.fn(
    (_url, { signal }) =>
      new Promise((_resolve, reject) => {
        signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      }),
  );
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("báo lỗi dễ hiểu", () => {
  const answer = (status, detail) =>
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(JSON.stringify({ detail }), { status }))),
    );

  it("lỗi nhập liệu chỉ hiện câu nói, không bao giờ hiện lại giá trị vừa gõ", async () => {
    answer(422, [
      { type: "string_too_short", msg: "Mật khẩu: cần ít nhất 8 ký tự", input: "bimat12" },
      { type: "missing", msg: "Họ tên: còn thiếu", input: { password: "bimat12" } },
    ]);
    await expect(extApiRequest("/auth/register")).rejects.toThrow(/^Mật khẩu: cần ít nhất 8 ký tự; Họ tên: còn thiếu$/);
  });

  it("lỗi dạng lạ không in JSON ra màn hình", async () => {
    answer(500, { password: "bimat12" });
    await expect(extApiRequest("/x")).rejects.toThrow(/^Máy chủ báo lỗi \(HTTP 500\)\.$/);
  });

  it("mất mạng thì nói bằng tiếng Việt", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
    );
    await expect(extApiRequest("/x")).rejects.toThrow(/Không kết nối được máy chủ/);
  });

  it("bị đá ra khi đang đăng nhập thì sự kiện kèm lý do; gõ sai mật khẩu thì không phát sự kiện", async () => {
    const kicked = vi.fn();
    const onKick = (e) => kicked(e.detail);
    window.addEventListener("auth:unauthorized", onKick);
    answer(401, "Sai tên đăng nhập hoặc mật khẩu");
    await expect(extApiRequest("/auth/login")).rejects.toThrow("Sai tên");
    expect(kicked).not.toHaveBeenCalled();
    setToken("tok");
    answer(401, "Tài khoản đã bị khoá");
    await expect(extApiRequest("/orders")).rejects.toThrow();
    expect(kicked).toHaveBeenCalledWith("Tài khoản đã bị khoá");
    window.removeEventListener("auth:unauthorized", onKick);
  });
});

describe("request timeout", () => {
  it("huỷ request sau REQUEST_TIMEOUT_MS và báo lỗi tiếng Việt rõ ràng", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", hangingFetch());
    const pending = expect(extApiRequest("/monitor")).rejects.toThrow(/không phản hồi sau 20 giây/);
    await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS);
    await pending;
  });

  it("cho phép đặt thời gian chờ riêng (timeoutMs) và không gửi nó vào fetch", async () => {
    vi.useFakeTimers();
    const fetchMock = hangingFetch();
    vi.stubGlobal("fetch", fetchMock);
    const pending = expect(apiRequest("/routes/multistop", { method: "POST", timeoutMs: 60000 })).rejects.toThrow(
      /60 giây/,
    );
    await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS);
    expect(fetchMock.mock.calls[0][1].signal.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(60000 - REQUEST_TIMEOUT_MS);
    await pending;
    expect(fetchMock.mock.calls[0][1]).not.toHaveProperty("timeoutMs");
  });

  it("request trả lời kịp thời vẫn chạy như cũ", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }))),
    );
    await expect(apiRequest("/health")).resolves.toEqual({ ok: true });
  });
});
