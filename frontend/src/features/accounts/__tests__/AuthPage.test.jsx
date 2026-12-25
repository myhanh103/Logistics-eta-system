import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../authService", () => ({
  loginUser: vi.fn(),
  registerCustomer: vi.fn(),
  registerShipper: vi.fn(),
}));

const api = vi.hoisted(() => ({ extApiRequest: vi.fn() }));
vi.mock("@/shared/api", () => api);

const INFO = {
  stats: { delivered_orders: 12, active_shippers: 3, eta_error_min: 2.5, training_trips: 12345, answer_min: 7 },
  contact: { phone: "0900 000 000" },
  social: { facebook: "https://facebook.com/vi-du" },
};

async function renderAuthPage() {
  vi.resetModules();
  const { default: AuthPage } = await import("../AuthPage");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AuthPage onAuthenticated={() => {}} dark={false} onToggleDark={() => {}} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal ??= vi.fn();
  localStorage.clear();
  api.extApiRequest.mockReset().mockResolvedValue(INFO);
});

describe("Trang giới thiệu", () => {
  it("lấy số liệu, liên hệ, mạng xã hội từ máy chủ", async () => {
    await renderAuthPage();
    expect(await screen.findByText("12.345")).toBeTruthy();
    expect(screen.getByText("2,5 phút")).toBeTruthy();
    expect(screen.getByText(/0900 000 000/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Facebook" }).href).toBe("https://facebook.com/vi-du");
    expect(screen.queryByRole("link", { name: /TikTok/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Shipping policy", hidden: true }));
    expect(screen.getByText(/trong 7 phút/)).toBeTruthy();
  });

  it("máy chủ lỗi thì hiện gạch, không hiện số cũ hay số đoán", async () => {
    api.extApiRequest.mockRejectedValue(new Error("mất mạng"));
    await renderAuthPage();
    expect(screen.getAllByText("–")).toHaveLength(4);
  });

  it("khung cuối trang tiếng Anh, mỗi chính sách mở đúng nội dung", async () => {
    await renderAuthPage();
    const { landingContent } = await import("@/features/landing/landingContent");
    const { footer, policies } = landingContent();
    expect(footer.policies).toHaveLength(policies.length);
    expect(screen.getByText("Contact us")).toBeTruthy();
    expect(screen.getByText("Đơn đã giao")).toBeTruthy();
    footer.policies.forEach((name, i) => {
      fireEvent.click(screen.getByText(name));
      expect(screen.getByText(policies[i][0])).toBeTruthy();
    });
  });
});

describe("AuthPage — tài khoản demo", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("mặc định KHÔNG hiện nút Vào nhanh", async () => {
    await renderAuthPage();
    expect(screen.queryByText(/Vào nhanh/)).toBeNull();
  });

  it("hiện nút khi build với VITE_DEMO_ACCOUNTS=1", async () => {
    vi.stubEnv("VITE_DEMO_ACCOUNTS", "1");
    await renderAuthPage();
    expect(screen.getByText(/Vào nhanh/)).toBeTruthy();
  });
});
