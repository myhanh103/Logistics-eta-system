import { useState } from "react";
import {
  ArrowRight,
  BrainCircuit,
  CheckCircle2,
  Eye,
  EyeOff,
  Lock,
  MapPinned,
  Moon,
  Route,
  ShieldCheck,
  Sparkles,
  Sun,
  Truck,
  User,
  UserCircle,
} from "lucide-react";

import { loginUser, registerCustomer, registerShipper } from "@/services/authService";
import { ErrorAlert, SuccessAlert } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

const DEMO_USERNAME = "demo";
const DEMO_PASSWORD = "demo12345";

export default function AuthPage({ onAuthenticated, dark, onToggleDark }) {
  const [mode, setMode] = useState("login"); // "login" | "register"
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Login state
  const [loginUsername, setLoginUsername] = useState("");
  const [loginPassword, setLoginPassword] = useState("");

  // Register state (grouped per Miller's Law)
  const [accountType, setAccountType] = useState("customer"); // "customer" | "shipper"
  const [fullName, setFullName] = useState("");
  const [regUsername, setRegUsername] = useState("");
  const [phone, setPhone] = useState("");
  const [vehicleId, setVehicleId] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [registeredPending, setRegisteredPending] = useState(false);

  function switchMode(next) {
    setMode(next);
    setError("");
    setRegisteredPending(false);
  }

  async function handleLoginSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const user = await loginUser({ username: loginUsername, password: loginPassword });
      onAuthenticated(user);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRegisterSubmit(e) {
    e.preventDefault();
    setError("");
    if (regPassword !== confirmPassword) {
      setError("Mật khẩu xác nhận không khớp.");
      return;
    }
    setSubmitting(true);
    try {
      if (accountType === "shipper") {
        await registerShipper({ fullName, username: regUsername, password: regPassword, phone, vehicleId });
        // Tài khoản shipper bị khoá tới khi nhân viên duyệt — không có phiên đăng nhập ngay.
        setRegisteredPending(true);
        setMode("login");
        setLoginUsername(regUsername);
      } else {
        const user = await registerCustomer({ fullName, username: regUsername, password: regPassword, phone });
        onAuthenticated(user);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDemoAccess() {
    setError("");
    setSubmitting(true);
    try {
      const user = await loginUser({ username: DEMO_USERNAME, password: DEMO_PASSWORD });
      onAuthenticated(user);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="bg-background text-foreground relative flex min-h-screen flex-col lg:grid lg:grid-cols-[1.05fr_1fr]">
      {/* Theme toggle floating top-right */}
      <div className="fixed top-4 right-4 z-40">
        <Button
          type="button"
          variant="outline"
          size="icon"
          onClick={onToggleDark}
          aria-label="Đổi giao diện sáng/tối"
          className="bg-card/90 shadow-sm backdrop-blur"
        >
          {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
        </Button>
      </div>

      {/* Left Brand & Control Tower Showcase */}
      <div className="bg-slate-950 text-slate-50 relative hidden flex-col justify-between overflow-hidden p-10 lg:flex xl:p-14">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-30"
          style={{
            backgroundImage:
              "radial-gradient(circle at 20% 20%, rgba(59,130,246,0.35), transparent 45%), radial-gradient(circle at 80% 80%, rgba(16,185,129,0.22), transparent 45%)",
          }}
        />
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-20"
          style={{
            backgroundImage: "radial-gradient(rgba(148,163,184,0.35) 1px, transparent 1px)",
            backgroundSize: "24px 24px",
          }}
        />

        {/* Brand Header */}
        <div className="relative z-10 flex items-center gap-3">
          <div className="bg-primary text-primary-foreground flex size-10 items-center justify-center rounded-xl shadow-md">
            <MapPinned className="size-5" />
          </div>
          <div>
            <p className="text-base font-bold tracking-tight">Logistics ETA</p>
            <p className="font-mono text-[11px] tracking-wider text-slate-400 uppercase">Control Tower · TP.HCM</p>
          </div>
        </div>

        {/* Hero Copy & Mini Telemetry Preview */}
        <div className="relative z-10 my-auto space-y-8 py-8">
          <div className="space-y-4">
            <Badge className="border-primary/40 bg-primary/15 text-blue-300 font-mono text-[11px]">
              <Sparkles className="size-3" /> OSRM + RANDOM FOREST ETA
            </Badge>
            <h1 className="text-3xl leading-tight font-bold tracking-tight xl:text-4xl">
              Trung tâm điều phối &amp; dự báo thời gian giao hàng thông minh
            </h1>
            <p className="max-w-lg text-sm leading-relaxed text-slate-300">
              Tối ưu lựa chọn tuyến đường theo giờ khởi hành, điều phối giao hàng đa điểm và giám sát rủi ro trễ theo
              thời gian thực tại TP.HCM.
            </p>
          </div>

          {/* Mini Control Tower Preview Card */}
          <div className="rounded-2xl border border-white/10 bg-white/5 p-5 backdrop-blur-md">
            <div className="mb-4 flex items-center justify-between text-xs text-slate-300">
              <span className="flex items-center gap-2 font-medium">
                <span className="relative flex size-2">
                  <span className="bg-emerald-400 absolute inline-flex size-full animate-ping rounded-full opacity-75" />
                  <span className="bg-emerald-400 relative inline-flex size-2 rounded-full" />
                </span>
                Hành lang giao thông TP.HCM
              </span>
              <span className="font-mono text-slate-400">LIVE TELEMETRY</span>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div className="rounded-xl border border-white/10 bg-slate-900/70 p-3">
                <p className="text-[11px] text-slate-400">Độ chính xác ML</p>
                <p className="mt-1 font-mono text-lg font-bold text-emerald-400">≤ 10 phút</p>
              </div>
              <div className="rounded-xl border border-white/10 bg-slate-900/70 p-3">
                <p className="text-[11px] text-slate-400">Tối ưu VRP</p>
                <p className="mt-1 font-mono text-lg font-bold text-blue-400">Đa điểm</p>
              </div>
              <div className="rounded-xl border border-white/10 bg-slate-900/70 p-3">
                <p className="text-[11px] text-slate-400">Cảnh báo trễ</p>
                <p className="mt-1 font-mono text-lg font-bold text-amber-400">Realtime</p>
              </div>
            </div>
          </div>

          {/* 3 Feature Highlights (Law of Proximity) */}
          <div className="grid gap-3 text-sm text-slate-300">
            <div className="flex items-center gap-3">
              <Route className="size-4 shrink-0 text-blue-400" />
              <span>So sánh đa tuyến ứng viên từ OSRM kèm dự báo ML theo khung giờ.</span>
            </div>
            <div className="flex items-center gap-3">
              <Truck className="size-4 shrink-0 text-emerald-400" />
              <span>Theo dõi GPS trực tiếp, tự động cập nhật ETA &amp; phát hiện nguy cơ trễ.</span>
            </div>
            <div className="flex items-center gap-3">
              <BrainCircuit className="size-4 shrink-0 text-purple-400" />
              <span>Đánh giá minh bạch MAE &amp; Benchmark API trên từng nguồn dữ liệu.</span>
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="relative z-10 flex items-center justify-between border-t border-white/10 pt-5 text-xs text-slate-400">
          <span>© 2026 Logistics ETA System</span>
          <span className="font-mono">OpenGIS · OSRM · FastAPI</span>
        </div>
      </div>

      {/* Right Auth Form Panel */}
      <div className="flex flex-1 flex-col items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-[440px] space-y-6">
          {/* Mobile Brand Header */}
          <div className="flex items-center gap-3 lg:hidden">
            <div className="bg-primary text-primary-foreground flex size-9 items-center justify-center rounded-xl">
              <MapPinned className="size-5" />
            </div>
            <div>
              <p className="text-sm font-bold tracking-tight">Logistics ETA</p>
              <p className="text-muted-foreground font-mono text-[10px]">CONTROL TOWER · TP.HCM</p>
            </div>
          </div>

          {/* Hick's Law: Clean 2-tab switcher */}
          <div className="bg-muted grid grid-cols-2 rounded-xl p-1" role="tablist" aria-label="Chế độ xác thực">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "login"}
              onClick={() => switchMode("login")}
              className={cn(
                "rounded-lg py-2.5 text-sm font-semibold transition-all",
                mode === "login" ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground",
              )}
            >
              Đăng nhập
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              onClick={() => switchMode("register")}
              className={cn(
                "rounded-lg py-2.5 text-sm font-semibold transition-all",
                mode === "register"
                  ? "bg-card text-foreground shadow-xs"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              Đăng ký
            </button>
          </div>

          <Card className="shadow-sm">
            <CardContent className="pt-6">
              {mode === "login" ? (
                <form onSubmit={handleLoginSubmit} className="space-y-5">
                  <div className="space-y-1">
                    <h2 className="text-xl font-bold tracking-tight">Chào mừng trở lại</h2>
                    <p className="text-muted-foreground text-sm">
                      Đăng nhập để truy cập bảng điều phối và theo dõi chuyến giao.
                    </p>
                  </div>

                  {/* Law of Proximity: Tightly grouped credentials */}
                  <div className="space-y-4">
                    <div className="grid gap-1.5">
                      <Label htmlFor="login-username" className="text-xs font-medium">
                        Tên đăng nhập
                      </Label>
                      <div className="relative">
                        <User className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
                        <Input
                          id="login-username"
                          className="h-10 pl-9"
                          placeholder="vd. nguyenvana"
                          value={loginUsername}
                          onChange={(e) => setLoginUsername(e.target.value)}
                          autoComplete="username"
                          required
                        />
                      </div>
                    </div>

                    <div className="grid gap-1.5">
                      <Label htmlFor="login-password" className="text-xs font-medium">
                        Mật khẩu
                      </Label>
                      <div className="relative">
                        <Lock className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
                        <Input
                          id="login-password"
                          type={showPassword ? "text" : "password"}
                          className="h-10 pr-10 pl-9"
                          placeholder="••••••••"
                          value={loginPassword}
                          onChange={(e) => setLoginPassword(e.target.value)}
                          autoComplete="current-password"
                          required
                        />
                        <button
                          type="button"
                          onClick={() => setShowPassword((s) => !s)}
                          className="text-muted-foreground hover:text-foreground absolute top-1/2 right-3 -translate-y-1/2"
                          aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                        >
                          {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                        </button>
                      </div>
                    </div>
                  </div>

                  {registeredPending && (
                    <SuccessAlert title="Đăng ký thành công">
                      Tài khoản shipper của bạn đang chờ nhân viên điều phối duyệt. Vui lòng quay lại đăng nhập sau.
                    </SuccessAlert>
                  )}
                  <ErrorAlert title="Đăng nhập thất bại">{error}</ErrorAlert>

                  {/* Fitts's Law: Large, reachable bottom CTA */}
                  <div className="space-y-2.5 pt-1">
                    <Button type="submit" size="lg" className="h-11 w-full text-sm font-semibold" disabled={submitting}>
                      Đăng nhập vào Control Tower
                      <ArrowRight className="size-4" />
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="lg"
                      className="h-10 w-full text-xs font-medium"
                      onClick={handleDemoAccess}
                      disabled={submitting}
                    >
                      <ShieldCheck className="text-primary size-4" />
                      Vào nhanh với tài khoản Demo (Khách hàng)
                    </Button>
                  </div>
                  <p className="text-muted-foreground text-center text-[11px]">
                    Cần tài khoản điều phối viên/quản trị? Liên hệ quản trị viên hệ thống để được cấp.
                  </p>
                </form>
              ) : (
                <form onSubmit={handleRegisterSubmit} className="space-y-5">
                  <div className="space-y-1">
                    <h2 className="text-xl font-bold tracking-tight">Tạo tài khoản</h2>
                    <p className="text-muted-foreground text-sm">
                      Đăng ký làm khách hàng (dùng được ngay) hoặc shipper (cần nhân viên duyệt).
                    </p>
                  </div>

                  {/* Miller's Law: Group 1 - Loại tài khoản */}
                  <div className="space-y-3 rounded-xl border p-3.5">
                    <p className="text-muted-foreground font-mono text-[11px] font-semibold tracking-wider uppercase">
                      1. Loại tài khoản
                    </p>
                    <div className="bg-muted grid grid-cols-2 gap-1 rounded-lg p-1">
                      <button
                        type="button"
                        onClick={() => setAccountType("customer")}
                        className={cn(
                          "flex items-center justify-center gap-1.5 rounded-md py-2 text-xs font-semibold transition-all",
                          accountType === "customer"
                            ? "bg-card text-foreground shadow-xs"
                            : "text-muted-foreground hover:text-foreground",
                        )}
                      >
                        <UserCircle className="size-3.5" /> Khách hàng
                      </button>
                      <button
                        type="button"
                        onClick={() => setAccountType("shipper")}
                        className={cn(
                          "flex items-center justify-center gap-1.5 rounded-md py-2 text-xs font-semibold transition-all",
                          accountType === "shipper"
                            ? "bg-card text-foreground shadow-xs"
                            : "text-muted-foreground hover:text-foreground",
                        )}
                      >
                        <Truck className="size-3.5" /> Shipper
                      </button>
                    </div>
                    {accountType === "shipper" && (
                      <p className="text-muted-foreground text-[11px]">
                        Tài khoản shipper cần nhân viên điều phối duyệt trước khi đăng nhập được.
                      </p>
                    )}
                  </div>

                  {/* Miller's Law: Group 2 - Thông tin cá nhân */}
                  <div className="space-y-3 rounded-xl border p-3.5">
                    <p className="text-muted-foreground font-mono text-[11px] font-semibold tracking-wider uppercase">
                      2. Thông tin cá nhân
                    </p>
                    <div className="grid gap-1.5">
                      <Label htmlFor="reg-name" className="text-xs font-medium">
                        Họ và tên
                      </Label>
                      <div className="relative">
                        <User className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
                        <Input
                          id="reg-name"
                          className="h-10 pl-9"
                          placeholder="Nguyễn Văn A"
                          value={fullName}
                          onChange={(e) => setFullName(e.target.value)}
                          required
                        />
                      </div>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="grid gap-1.5">
                        <Label htmlFor="reg-username" className="text-xs font-medium">
                          Tên đăng nhập
                        </Label>
                        <Input
                          id="reg-username"
                          className="h-10"
                          placeholder="3-32 ký tự, chữ thường/số"
                          value={regUsername}
                          onChange={(e) => setRegUsername(e.target.value)}
                          autoComplete="username"
                          required
                        />
                      </div>
                      <div className="grid gap-1.5">
                        <Label htmlFor="reg-phone" className="text-xs font-medium">
                          Số điện thoại
                        </Label>
                        <Input
                          id="reg-phone"
                          className="h-10"
                          placeholder="09xxxxxxxx"
                          value={phone}
                          onChange={(e) => setPhone(e.target.value)}
                        />
                      </div>
                    </div>
                    {accountType === "shipper" && (
                      <div className="grid gap-1.5">
                        <Label htmlFor="reg-vehicle" className="text-xs font-medium">
                          Mã xe
                        </Label>
                        <Input
                          id="reg-vehicle"
                          className="h-10"
                          placeholder="vd. TRUCK_05"
                          value={vehicleId}
                          onChange={(e) => setVehicleId(e.target.value)}
                          required
                        />
                      </div>
                    )}
                  </div>

                  {/* Miller's Law: Group 3 - Bảo mật */}
                  <div className="space-y-3 rounded-xl border p-3.5">
                    <p className="text-muted-foreground font-mono text-[11px] font-semibold tracking-wider uppercase">
                      3. Bảo mật tài khoản
                    </p>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="grid gap-1.5">
                        <Label htmlFor="reg-pass" className="text-xs font-medium">
                          Mật khẩu (≥ 8 ký tự)
                        </Label>
                        <Input
                          id="reg-pass"
                          type={showPassword ? "text" : "password"}
                          className="h-10"
                          placeholder="••••••••"
                          value={regPassword}
                          onChange={(e) => setRegPassword(e.target.value)}
                          autoComplete="new-password"
                          required
                        />
                      </div>
                      <div className="grid gap-1.5">
                        <Label htmlFor="reg-confirm" className="text-xs font-medium">
                          Xác nhận mật khẩu
                        </Label>
                        <Input
                          id="reg-confirm"
                          type={showPassword ? "text" : "password"}
                          className="h-10"
                          placeholder="••••••••"
                          value={confirmPassword}
                          onChange={(e) => setConfirmPassword(e.target.value)}
                          autoComplete="new-password"
                          required
                        />
                      </div>
                    </div>
                    {regPassword && confirmPassword && regPassword === confirmPassword && (
                      <p className="text-success flex items-center gap-1.5 text-xs">
                        <CheckCircle2 className="size-3.5" /> Mật khẩu khớp
                      </p>
                    )}
                  </div>

                  <ErrorAlert title="Không thể đăng ký">{error}</ErrorAlert>

                  {/* Fitts's Law: Large bottom submit button */}
                  <Button type="submit" size="lg" className="h-11 w-full text-sm font-semibold" disabled={submitting}>
                    {accountType === "shipper" ? "Đăng ký shipper (chờ duyệt)" : "Tạo tài khoản & Bắt đầu"}
                    <ArrowRight className="size-4" />
                  </Button>
                </form>
              )}
            </CardContent>
          </Card>

          <p className="text-muted-foreground text-center text-xs">
            {mode === "login" ? (
              <>
                Chưa có tài khoản?{" "}
                <button
                  type="button"
                  onClick={() => switchMode("register")}
                  className="text-primary font-semibold hover:underline"
                >
                  Đăng ký ngay
                </button>
              </>
            ) : (
              <>
                Đã có tài khoản?{" "}
                <button
                  type="button"
                  onClick={() => switchMode("login")}
                  className="text-primary font-semibold hover:underline"
                >
                  Đăng nhập
                </button>
              </>
            )}
          </p>
        </div>
      </div>
    </div>
  );
}
