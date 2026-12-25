import { useRef, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Lock,
  Moon,
  ShieldCheck,
  Sun,
  Truck,
  User,
  UserCircle,
  X,
} from "lucide-react";

import { loginUser, registerCustomer, registerShipper } from "./authService";
import { ErrorAlert, SuccessAlert } from "@/shared/common";
import LandingPage from "@/features/landing/LandingPage";
import { Button } from "@/shared/ui/button";
import { Card, CardContent } from "@/shared/ui/card";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { cn } from "@/shared/utils";

const DEMO_ACCOUNT = import.meta.env.VITE_DEMO_ACCOUNTS === "1" ? { username: "customer", password: "12345678" } : null;

export default function AuthPage({ onAuthenticated, dark, onToggleDark }) {
  const [mode, setMode] = useState("login");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [loginUsername, setLoginUsername] = useState("");
  const [loginPassword, setLoginPassword] = useState("");

  const [accountType, setAccountType] = useState("customer");
  const [fullName, setFullName] = useState("");
  const [regUsername, setRegUsername] = useState("");
  const [phone, setPhone] = useState("");
  const [vehicleId, setVehicleId] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [registeredPending, setRegisteredPending] = useState(false);

  const dialogRef = useRef(null);
  function openForm(next) {
    switchMode(next);
    dialogRef.current.showModal();
  }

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
      const user = await loginUser(DEMO_ACCOUNT);
      onAuthenticated(user);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <LandingPage onOpen={openForm} />
      <dialog
        ref={dialogRef}
        aria-label="Đăng nhập hoặc đăng ký"
        onClick={(e) => e.target === e.currentTarget && e.currentTarget.close()}
        className="landing-form bg-background text-foreground fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-[480px] overflow-y-auto shadow-2xl backdrop:bg-black/60"
      >
        <div className="flex min-h-full flex-col justify-center gap-6 px-5 py-20 sm:px-8">
          <div className="absolute inset-x-5 top-5 flex justify-between sm:inset-x-8">
            <Button type="button" variant="outline" size="sm" onClick={() => dialogRef.current.close()}>
              <X className="size-4" /> Đóng
            </Button>
            <Button
              type="button"
              variant="outline"
              size="icon-sm"
              onClick={onToggleDark}
              aria-label="Đổi giao diện sáng/tối"
            >
              {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </Button>
          </div>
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
                    <h2 className="text-xl font-bold tracking-tight">Đăng nhập</h2>
                    <p className="text-muted-foreground text-sm">Mỗi vai trò vào thẳng màn hình làm việc của mình.</p>
                  </div>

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
                      Tài khoản shipper của bạn đang chờ quản lý duyệt. Vui lòng quay lại đăng nhập sau.
                    </SuccessAlert>
                  )}
                  <ErrorAlert title="Đăng nhập thất bại">{error}</ErrorAlert>

                  <div className="space-y-2.5 pt-1">
                    <Button type="submit" size="lg" className="h-11 w-full text-sm font-semibold" disabled={submitting}>
                      Đăng nhập
                      <ArrowRight className="size-4" />
                    </Button>
                    {DEMO_ACCOUNT && (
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
                    )}
                  </div>
                  <p className="text-muted-foreground text-center text-[11px]">
                    Cần tài khoản quản lý/quản trị? Liên hệ quản trị viên hệ thống để được cấp.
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
                          minLength={8}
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

                  <Button type="submit" size="lg" className="h-11 w-full text-sm font-semibold" disabled={submitting}>
                    {accountType === "shipper" ? "Đăng ký shipper (chờ duyệt)" : "Tạo tài khoản"}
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
      </dialog>
    </>
  );
}
