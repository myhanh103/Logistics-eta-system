import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Provider, useDispatch, useSelector } from "react-redux";
import { QueryClientProvider, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Ban,
  Bell,
  Building2,
  Car,
  ClipboardList,
  ChartColumn,
  CheckCheck,
  Clock,
  Gauge,
  Goal,
  Home,
  KeyRound,
  Loader2,
  LogOut,
  Menu,
  MapPinned,
  Package,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Route,
  Search,
  Split,
  Sun,
  Truck,
  User,
  UserCheck,
  Users,
  Waypoints,
  X,
} from "lucide-react";

import AuthPage from "@/features/accounts/AuthPage";
import {
  AccountsPage,
  DispatchPage,
  HomeDashboardPage,
  KpiPage,
  LiveTrackingPage,
  ModelEvaluationPage,
  MultiStopPage,
  MultiVehicleRoutingPage,
  RestrictedZonesPage,
  RouteComparePage,
  ShipperApprovalPage,
  ShipperManagementPage,
  TrafficDashboard,
  VehicleManagementPage,
} from "@/app/lazyPages";
import { HAS_EXT_PAGES, logoutUser, openExtPage } from "@/features/accounts/authService";
import {
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  relativeTime,
} from "@/features/notifications/notificationsApi";
import { listTrips } from "@/features/tracking/trackingApi";
import ExtRedirect from "@/features/portal/ExtRedirect";
import MapPicker from "@/features/places/MapPicker";
import PasswordDialog from "@/features/accounts/PasswordDialog";
import ProfileDialog from "@/features/accounts/ProfileDialog";
import RouteMap from "@/features/routing/RouteMap";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/utils";
import { store } from "@/app/store";
import { queryClient } from "@/app/queryClient";
import { setUser, clearUser } from "@/features/accounts/authSlice";
import {
  setPage,
  setCollapsed as setCollapsedAction,
  toggleDark,
  openTrip as openTripAction,
  openTraffic as openTrafficAction,
  pageFromAddress,
} from "@/app/uiSlice";
import "./index.css";

const PAGES = {
  home: { label: "Trang chủ", subtitle: "Tổng quan vận hành", icon: Home, Component: HomeDashboardPage },
  orders: { label: "Đơn hàng", subtitle: "Xác nhận, hủy, giao lại", icon: Package, extFile: "staff.html" },
  "multi-vehicle-routing": {
    label: "Chia đơn cho shipper",
    subtitle: "Đề xuất, lý do, duyệt",
    icon: Split,
    Component: MultiVehicleRoutingPage,
  },
  dispatch: {
    label: "Điều phối",
    subtitle: "Đề xuất, sự cố, nhật ký, lịch sử ETA",
    icon: ClipboardList,
    Component: DispatchPage,
  },
  tracking: { label: "Theo dõi chuyến", subtitle: "GPS & cảnh báo trễ", icon: Truck, Component: LiveTrackingPage },
  "shipper-approval": {
    label: "Duyệt shipper",
    subtitle: "Tài khoản shipper chờ duyệt",
    icon: UserCheck,
    Component: ShipperApprovalPage,
  },
  "shipper-management": {
    label: "Quản lý shipper",
    subtitle: "Hồ sơ, khoá/mở khoá, khối lượng việc",
    icon: Users,
    Component: ShipperManagementPage,
  },
  "vehicle-management": {
    label: "Phương tiện và kho",
    subtitle: "Đội xe, kho hàng, đơn giá",
    icon: Car,
    Component: VehicleManagementPage,
  },
  "restricted-zones": {
    label: "Khu vực cấm theo loại xe",
    subtitle: "Chọn tuyến theo biển báo",
    icon: Ban,
    Component: RestrictedZonesPage,
  },
  kpi: { label: "Chỉ số vận hành", subtitle: "Đúng hạn, vì sao trễ, sai số ETA", icon: Goal, Component: KpiPage },
  traffic: { label: "Giao thông", subtitle: "Tốc độ & mật độ tuyến", icon: Gauge, Component: TrafficDashboard },
  evaluation: {
    label: "Đánh giá mô hình",
    subtitle: "MAE & Benchmark ML",
    icon: ChartColumn,
    Component: ModelEvaluationPage,
  },
  routes: { label: "So sánh tuyến", subtitle: "Dự báo ETA & đề xuất", icon: Route, Component: RouteComparePage },
  multistop: {
    label: "Giao nhiều điểm",
    subtitle: "Thử thứ tự giao một xe",
    icon: Waypoints,
    Component: MultiStopPage,
  },
  accounts: { label: "Tài khoản", subtitle: "Tạo, đặt lại mật khẩu, khoá", icon: Users, Component: AccountsPage },
};

const TOOLS = ["Công cụ ETA", ["routes", "multistop", "traffic", "evaluation"]];
const ROLE_NAV = {
  manager: [
    ["Bảng điều khiển", ["home"]],
    ["Giao hàng", ["orders", "multi-vehicle-routing", "dispatch", "tracking", "kpi"]],
    ["Đội xe", ["shipper-approval", "shipper-management", "vehicle-management", "restricted-zones"]],
    TOOLS,
  ],
};
ROLE_NAV.admin = [["Quản trị", ["accounts"]], ...ROLE_NAV.manager];
const DEFAULT_NAV = [["Bảng điều khiển", ["home", "tracking"]], TOOLS];
const ROLE_PAGE = { customer: "customer.html", shipper: "shipper.html" };

function getNavGroups(role) {
  return (ROLE_NAV[role] || DEFAULT_NAV).map(([group, ids]) => ({
    group,
    items: ids.filter((id) => HAS_EXT_PAGES || !PAGES[id].extFile).map((id) => ({ id, ...PAGES[id] })),
  }));
}

const plainText = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/gi, "d").toLowerCase();

function useHcmcClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 30000);
    return () => clearInterval(id);
  }, []);
  return now.toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Ho_Chi_Minh",
  });
}

function App() {
  const dispatch = useDispatch();
  const user = useSelector((s) => s.auth.user);
  const page = useSelector((s) => s.ui.page);
  const collapsed = useSelector((s) => s.ui.collapsed);
  const dark = useSelector((s) => s.ui.dark);
  const trafficFilter = useSelector((s) => s.ui.trafficFilter);
  const openTripId = useSelector((s) => s.ui.openTripId);
  const openTripTurn = useSelector((s) => s.ui.openTripTurn);

  const queryClient = useQueryClient();
  const { data: rawNotifications = [] } = useQuery({
    queryKey: ["notifications"],
    queryFn: () => listNotifications(),
    refetchInterval: 10_000,
    enabled: !!user,
  });
  const notifications = useMemo(
    () =>
      rawNotifications.map((n) => ({
        id: n.notification_id,
        title: n.title,
        desc: n.message,
        time: relativeTime(n.created_at),
        unread: !n.is_read,
      })),
    [rawNotifications],
  );
  const markReadMutation = useMutation({
    mutationFn: (notificationId) => markNotificationRead(notificationId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const markAllReadMutation = useMutation({
    mutationFn: () => markAllNotificationsRead(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  });

  const navGroups = useMemo(() => getNavGroups(user?.role), [user?.role]);
  const allPages = useMemo(() => navGroups.flatMap((g) => g.items), [navGroups]);

  const [showNotif, setShowNotif] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [editProfile, setEditProfile] = useState(false);
  const [remindPassword, setRemindPassword] = useState(true);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [quickTrips, setQuickTrips] = useState([]);
  const [rerouteSeed, setRerouteSeed] = useState(null);
  const hcmcTime = useHcmcClock();
  const headerRef = useRef(null);
  const activeNavRef = useRef(null);
  const menuButtonRef = useRef(null);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    activeNavRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [page, user]);

  useEffect(() => {
    if (!user) return undefined;
    if (!allPages.some((p) => p.id === page)) {
      window.history.replaceState(null, "", `#/${allPages[0].id}`);
      dispatch(setPage(allPages[0].id));
      return undefined;
    }
    const address = `#/${page}`;
    if (!window.location.hash.startsWith("#/")) window.history.replaceState(null, "", address);
    else if (window.location.hash !== address) window.history.pushState(null, "", address);
    const goBack = () => dispatch(setPage(pageFromAddress()));
    window.addEventListener("popstate", goBack);
    return () => window.removeEventListener("popstate", goBack);
  }, [page, user, allPages, dispatch]);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", dark);
    localStorage.setItem("logistics-theme-v2", dark ? "dark" : "light");
  }, [dark]);

  useEffect(() => {
    const handleOutside = (e) => {
      if (headerRef.current && !headerRef.current.contains(e.target)) {
        setShowNotif(false);
        setShowProfile(false);
        setSearchOpen(false);
        setMenuOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen(true);
        listTrips()
          .then((d) => setQuickTrips(Array.isArray(d) ? d : []))
          .catch((e) => console.warn("Tìm nhanh: không tải được danh sách chuyến", e));
      } else if (e.key === "Escape") {
        setMenuOpen((open) => {
          if (open) menuButtonRef.current?.focus();
          return false;
        });
        setSearchOpen(false);
        setShowNotif(false);
        setShowProfile(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const [kickReason, setKickReason] = useState(() => sessionStorage.getItem("logout_reason") || "");
  useEffect(() => sessionStorage.removeItem("logout_reason"), []);

  useEffect(() => {
    const handleUnauthorized = (e) => {
      setKickReason(e.detail || "Phiên đăng nhập đã hết hạn, hãy đăng nhập lại.");
      logoutUser();
      dispatch(clearUser());
    };
    window.addEventListener("auth:unauthorized", handleUnauthorized);
    return () => window.removeEventListener("auth:unauthorized", handleUnauthorized);
  }, [dispatch]);

  const setPageAction = (id) => {
    setMenuOpen(false);
    const target = allPages.find((p) => p.id === id);
    if (target?.extFile) openExtPage(target.extFile).catch((e) => window.alert(e.message));
    else dispatch(setPage(id));
  };
  const openTrip = (tripId) => dispatch(openTripAction(tripId));
  const openTraffic = (payload) => dispatch(openTrafficAction(payload));

  const handleReroute = ({ origin, destination }) => {
    setRerouteSeed({ origin, destination, ts: Date.now() });
    setPageAction("routes");
  };

  const handleLogout = () => {
    logoutUser();
    dispatch(clearUser());
    setShowProfile(false);
    setShowNotif(false);
    dispatch(setPage("home"));
    window.history.replaceState(null, "", window.location.pathname);
  };

  const closeSearchAnd = (action) => () => {
    action();
    setSearchOpen(false);
    setSearchQuery("");
  };
  const matches = (text) => plainText(text).includes(plainText(searchQuery.trim()));
  const quickResults = [
    ...allPages
      .filter((p) => matches(p.label))
      .map((p) => ({
        key: p.id,
        label: p.label,
        kind: "Trang",
        icon: p.icon,
        open: closeSearchAnd(() => setPageAction(p.id)),
      })),
    ...["R1", "R2", "R3"].filter(matches).map((r) => ({
      key: r,
      label: `Tuyến ${r}`,
      kind: "Giao thông",
      open: closeSearchAnd(() => openTraffic({ route: r, slot: "all" })),
    })),
    ...quickTrips
      .filter((t) => matches(t.trip_id))
      .slice(0, 5)
      .map((t) => ({
        key: t.trip_id,
        label: t.trip_id,
        kind: t.is_simulation ? "Mô phỏng" : "Chuyến giao",
        open: closeSearchAnd(() => openTrip(t.trip_id)),
      })),
  ];

  const unreadCount = notifications.filter((n) => n.unread).length;

  const renderNotifBell = (mobile = false) => (
    <div className="relative">
      <Button
        variant="outline"
        size="icon-sm"
        onClick={() => {
          setShowNotif((v) => !v);
          setShowProfile(false);
          setMenuOpen(false);
        }}
        aria-label={unreadCount > 0 ? `Thông báo (${unreadCount} chưa đọc)` : "Thông báo"}
        aria-expanded={showNotif}
        className="relative"
      >
        <Bell className="size-4" />
        {unreadCount > 0 && (
          <span
            aria-hidden="true"
            className="bg-primary text-primary-foreground absolute -top-1.5 -right-1.5 flex min-w-4 items-center justify-center rounded-full px-1 text-[10px] leading-4 font-bold ring-2 ring-card"
          >
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </Button>
      {showNotif && (
        <div
          className={cn(
            "bg-popover text-popover-foreground z-40 rounded-xl border p-3 shadow-lg",
            mobile
              ? "fixed inset-x-3 top-14 max-h-[70vh] overflow-y-auto"
              : "absolute right-0 mt-2 max-h-[75vh] w-80 overflow-y-auto",
          )}
        >
          <div className="mb-2 flex items-center justify-between gap-2">
            <p className="text-xs font-semibold">Thông báo ({unreadCount} mới)</p>
            {unreadCount > 0 && (
              <button
                type="button"
                onClick={markAllRead}
                className="text-primary flex items-center gap-1 text-[11px] font-medium hover:underline"
              >
                <CheckCheck className="size-3" /> Đánh dấu đã đọc
              </button>
            )}
          </div>
          <div className="space-y-2">
            {notifications.length === 0 ? (
              <p className="text-muted-foreground py-4 text-center text-xs">Chưa có thông báo nào.</p>
            ) : (
              notifications.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => handleNotifClick(n)}
                  className={cn(
                    "w-full rounded-lg p-2.5 text-left text-xs transition-colors hover:bg-accent",
                    n.unread ? "bg-primary/8 border border-primary/20" : "bg-muted/40",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{n.title}</span>
                    <span className="text-muted-foreground shrink-0 text-[10px]">{n.time}</span>
                  </div>
                  <p className="text-muted-foreground mt-0.5">{n.desc}</p>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );

  const handleNotifClick = (notif) => {
    if (notif.unread) markReadMutation.mutate(notif.id);
    setShowNotif(false);
  };

  const markAllRead = () => {
    markAllReadMutation.mutate();
  };

  if (!user) {
    return (
      <>
        {kickReason && (
          <div
            role="alert"
            className="bg-destructive text-destructive-foreground fixed inset-x-3 bottom-3 z-50 mx-auto flex max-w-xl items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm shadow-lg"
          >
            <span>Bạn đã bị đăng xuất. {kickReason}</span>
            <Button size="sm" variant="outline" className="text-foreground" onClick={() => setKickReason("")}>
              Đã hiểu
            </Button>
          </div>
        )}
        <AuthPage
          onAuthenticated={(authedUser) => {
            setKickReason("");
            dispatch(setUser(authedUser));
            setPageAction("home");
          }}
          dark={dark}
          onToggleDark={() => dispatch(toggleDark())}
        />
      </>
    );
  }

  if (user.temporaryPassword) {
    return <PasswordDialog forced onClose={handleLogout} onChanged={(updated) => dispatch(setUser(updated))} />;
  }

  if (HAS_EXT_PAGES && ROLE_PAGE[user.role]) {
    return <ExtRedirect file={ROLE_PAGE[user.role]} onLogout={handleLogout} />;
  }

  const activePage = allPages.find((p) => p.id === page) || allPages[0];
  const ActiveComponent = activePage.Component;

  return (
    <div className="bg-background text-foreground flex min-h-screen">
      <aside
        className={cn(
          "app-sidebar bg-card sticky top-0 hidden h-screen shrink-0 flex-col border-r transition-all duration-200 lg:flex",
          collapsed ? "w-[74px]" : "w-[264px]",
        )}
      >
        <div className="flex h-16 items-center justify-between border-b px-4">
          <button
            type="button"
            onClick={() => setPageAction("home")}
            className={cn("flex items-center gap-3 overflow-hidden text-left", collapsed && "justify-center")}
          >
            <div className="bg-primary text-primary-foreground flex size-9 shrink-0 items-center justify-center rounded-xl shadow-xs">
              <MapPinned className="size-5" />
            </div>
            {!collapsed && (
              <div className="min-w-0 leading-tight">
                <p className="truncate text-sm font-bold tracking-tight">Logistics ETA</p>
                <p className="text-muted-foreground truncate font-mono text-[10px]">CONTROL TOWER · HCMC</p>
              </div>
            )}
          </button>
          {!collapsed && (
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={() => dispatch(setCollapsedAction(true))}
              aria-label="Thu gọn thanh bên"
              className="text-muted-foreground shrink-0"
            >
              <PanelLeftClose className="size-4" />
            </Button>
          )}
        </div>

        <nav className="flex-1 space-y-3 overflow-y-auto p-3" aria-label="Điều hướng chức năng">
          {collapsed && (
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={() => dispatch(setCollapsedAction(false))}
              aria-label="Mở rộng thanh bên"
              className="text-muted-foreground w-full"
            >
              <PanelLeftOpen className="size-4" />
            </Button>
          )}

          {navGroups.map((section) => (
            <div key={section.group} className="space-y-0.5">
              {!collapsed && (
                <p className="text-muted-foreground px-2.5 pb-1 font-mono text-[10px] font-semibold tracking-wider uppercase">
                  {section.group}
                </p>
              )}
              {section.items.map(({ id, label, subtitle, icon: Icon }) => {
                const active = activePage.id === id;
                return (
                  <button
                    key={id}
                    ref={active ? activeNavRef : undefined}
                    type="button"
                    onClick={() => setPageAction(id)}
                    title={collapsed ? label : subtitle}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "group relative flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left transition-colors",
                      active
                        ? "bg-accent text-accent-foreground font-semibold"
                        : "text-foreground hover:bg-accent hover:text-accent-foreground",
                      collapsed && "justify-center px-0",
                    )}
                  >
                    <Icon
                      className={cn(
                        "size-[18px] shrink-0",
                        !active && "text-muted-foreground group-hover:text-accent-foreground",
                      )}
                    />
                    {!collapsed && <span className="min-w-0 flex-1 truncate text-sm">{label}</span>}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="border-t p-3">
          {!collapsed && (
            <div className="bg-muted/40 flex items-center justify-between rounded-lg px-3 py-1.5 text-xs">
              <span className="flex items-center gap-2 font-medium">
                <span className="relative flex size-2">
                  <span className="bg-success absolute inline-flex size-full animate-ping rounded-full opacity-75" />
                  <span className="bg-success relative inline-flex size-2 rounded-full" />
                </span>
                TP.HCM
              </span>
              <span className="text-muted-foreground flex items-center gap-1 font-mono tabular-nums">
                <Clock className="size-3" />
                {hcmcTime}
              </span>
            </div>
          )}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header ref={headerRef} className="bg-card/85 sticky top-0 z-30 border-b backdrop-blur-md">
          <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-2.5 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => setPageAction("home")}
                className="flex items-center gap-2.5 text-left lg:hidden"
              >
                <div className="bg-primary text-primary-foreground flex size-8 items-center justify-center rounded-lg">
                  <MapPinned className="size-4" />
                </div>
                <div className="leading-tight">
                  <p className="text-sm font-bold tracking-tight">Logistics ETA</p>
                  <p className="text-muted-foreground font-mono text-[10px]">CONTROL TOWER</p>
                </div>
              </button>

              <div className="hidden items-center gap-2 text-sm lg:flex">
                <button
                  type="button"
                  onClick={() => setPageAction("home")}
                  className="text-muted-foreground hover:text-foreground transition-colors"
                >
                  Bảng điều khiển
                </button>
                <span className="text-muted-foreground/50">/</span>
                <span className="font-semibold">{activePage.label}</span>
              </div>

              <div className="flex items-center gap-1.5 lg:hidden">
                {renderNotifBell(true)}
                <Button
                  ref={menuButtonRef}
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setMenuOpen((v) => !v);
                    setShowNotif(false);
                  }}
                  aria-expanded={menuOpen}
                  aria-controls="mobile-menu"
                >
                  {menuOpen ? <X className="size-4" /> : <Menu className="size-4" />}
                  Menu
                </Button>
              </div>
            </div>

            {menuOpen && (
              <div
                id="mobile-menu"
                className="bg-popover absolute inset-x-0 top-full max-h-[calc(100dvh-4rem)] overflow-y-auto border-b p-4 shadow-lg lg:hidden"
              >
                <nav className="space-y-4" aria-label="Điều hướng nhanh">
                  {navGroups.map((section) => (
                    <div key={section.group}>
                      <p className="text-muted-foreground mb-1.5 text-xs font-semibold">{section.group}</p>
                      <div className="grid grid-cols-2 gap-1.5">
                        {section.items.map(({ id, label, icon: Icon }) => (
                          <button
                            key={id}
                            type="button"
                            onClick={() => setPageAction(id)}
                            aria-current={activePage.id === id ? "page" : undefined}
                            className={cn(
                              "flex min-h-11 items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm",
                              activePage.id === id ? "border-primary bg-row-selected font-semibold" : "bg-card",
                            )}
                          >
                            <Icon className={cn("size-4 shrink-0", activePage.id === id && "text-primary")} />
                            {label}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </nav>
                <div className="mt-4 flex flex-wrap gap-1.5 border-t pt-4">
                  <Button variant="outline" onClick={() => dispatch(toggleDark())}>
                    {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
                    {dark ? "Giao diện sáng" : "Giao diện tối"}
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => {
                      setMenuOpen(false);
                      setEditProfile(true);
                    }}
                  >
                    <User className="size-4" /> Sửa thông tin
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => {
                      setMenuOpen(false);
                      setShowPassword(true);
                    }}
                  >
                    <KeyRound className="size-4" /> Đổi mật khẩu
                  </Button>
                  <Button variant="outline" onClick={handleLogout}>
                    <LogOut className="size-4" /> Đăng xuất
                  </Button>
                </div>
              </div>
            )}

            <div className="hidden items-center gap-2 lg:flex">
              <div className="relative">
                <button
                  type="button"
                  onClick={() => {
                    setSearchOpen((v) => !v);
                    setShowNotif(false);
                    setShowProfile(false);
                    listTrips()
                      .then((d) => setQuickTrips(Array.isArray(d) ? d : []))
                      .catch((e) => console.warn("Tìm nhanh: không tải được danh sách chuyến", e));
                  }}
                  className="bg-muted/60 hover:bg-muted text-muted-foreground flex h-8 w-52 items-center justify-between rounded-lg border px-2.5 text-xs transition-colors"
                >
                  <span className="flex items-center gap-1.5">
                    <Search className="size-3.5" />
                    Tìm nhanh…
                  </span>
                  <kbd className="bg-background rounded border px-1.5 py-0.5 font-mono text-[10px]">Ctrl K</kbd>
                </button>
                {searchOpen && (
                  <div className="bg-popover text-popover-foreground absolute right-0 mt-2 w-80 rounded-xl border p-2.5 shadow-lg">
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        quickResults[0]?.open();
                      }}
                    >
                      <input
                        autoFocus
                        aria-label="Tìm nhanh"
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                        placeholder="Gõ tên trang, mã chuyến hoặc R1/R2/R3…"
                        className="bg-background mb-2 h-8 w-full rounded-lg border px-2.5 text-xs outline-none focus:ring-2 focus:ring-primary/30"
                      />
                    </form>
                    <div className="max-h-60 space-y-1 overflow-y-auto text-xs">
                      {quickResults.map(({ key, label, kind, icon: Icon, open }) => (
                        <button
                          key={key}
                          type="button"
                          onClick={open}
                          className="hover:bg-accent flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left"
                        >
                          <span className={cn("flex items-center gap-2 font-medium", !Icon && "font-mono")}>
                            {Icon && <Icon className="text-primary size-3.5" />}
                            {label}
                          </span>
                          <span className="text-muted-foreground text-[10px]">{kind}</span>
                        </button>
                      ))}
                      {quickResults.length === 0 && (
                        <p className="text-muted-foreground px-2.5 py-3 text-center">Không có kết quả phù hợp.</p>
                      )}
                    </div>
                  </div>
                )}
              </div>

              {renderNotifBell(false)}

              <Button
                variant="outline"
                size="icon-sm"
                onClick={() => dispatch(toggleDark())}
                aria-label={dark ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối"}
              >
                {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
              </Button>

              <div className="bg-border mx-1 h-5 w-px" />

              <div className="relative">
                <button
                  type="button"
                  onClick={() => {
                    setShowProfile((v) => !v);
                    setShowNotif(false);
                  }}
                  className="hover:bg-muted flex items-center gap-2.5 rounded-xl px-2 py-1 text-left transition-colors"
                >
                  <div className="bg-primary text-primary-foreground flex size-8 items-center justify-center rounded-full font-mono text-xs font-bold">
                    {user.avatarInitials}
                  </div>
                  <div className="leading-tight">
                    <p className="text-xs font-semibold">{user.fullName}</p>
                    <p className="text-muted-foreground text-[10px]">{user.roleLabel}</p>
                  </div>
                </button>

                {showProfile && (
                  <div className="bg-popover text-popover-foreground absolute right-0 mt-2 w-64 rounded-xl border p-3 shadow-lg">
                    <div className="space-y-1.5 border-b pb-3">
                      <p className="text-sm font-bold">{user.fullName}</p>
                      <p className="text-muted-foreground flex items-center gap-1.5 text-xs">
                        <User className="size-3.5" /> {user.username}
                      </p>
                      <p className="text-muted-foreground flex items-center gap-1.5 text-xs">
                        <Building2 className="size-3.5" /> {user.roleLabel}
                      </p>
                    </div>
                    <div className="space-y-1.5 pt-2.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="w-full justify-start"
                        onClick={() => {
                          setEditProfile(true);
                          setShowProfile(false);
                        }}
                      >
                        <User className="size-3.5" />
                        Sửa thông tin
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="w-full justify-start"
                        onClick={() => {
                          setShowPassword(true);
                          setShowProfile(false);
                        }}
                      >
                        <KeyRound className="size-3.5" />
                        Đổi mật khẩu
                      </Button>
                      <Button
                        type="button"
                        variant="destructive"
                        size="sm"
                        className="w-full justify-start"
                        onClick={handleLogout}
                      >
                        <LogOut className="size-3.5" />
                        Đăng xuất tài khoản
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </header>

        {editProfile && (
          <ProfileDialog
            user={user}
            onClose={() => setEditProfile(false)}
            onSaved={(updated) => {
              dispatch(setUser(updated));
              setEditProfile(false);
            }}
          />
        )}
        {showPassword && (
          <PasswordDialog
            onClose={() => setShowPassword(false)}
            onChanged={(updated) => {
              dispatch(setUser(updated));
              setShowPassword(false);
            }}
          />
        )}

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:py-8">
          {user.mustChangePassword && remindPassword && (
            <div
              className="border-warning/40 bg-warning/10 mb-6 flex flex-wrap items-center gap-3 rounded-lg border px-4 py-3 text-sm"
              role="alert"
            >
              <span className="basis-full sm:flex-1 sm:basis-0">
                Mật khẩu đang dùng là mật khẩu mẫu. Người khác có thể đoán được.
              </span>
              <Button size="sm" onClick={() => setShowPassword(true)}>
                Đổi mật khẩu
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setRemindPassword(false)}>
                Để sau
              </Button>
            </div>
          )}
          <Suspense
            fallback={
              <div className="text-muted-foreground flex h-64 items-center justify-center gap-2 text-sm">
                <Loader2 className="size-4 animate-spin" />
                Đang tải trang…
              </div>
            }
          >
            <ActiveComponent
              user={user}
              onNavigate={setPageAction}
              onOpenTrip={openTrip}
              onOpenTraffic={openTraffic}
              onReroute={handleReroute}
              rerouteSeed={rerouteSeed}
              trafficFilter={trafficFilter}
              openTripId={openTripId}
              openTripTurn={openTripTurn}
            />
          </Suspense>
        </main>
      </div>
    </div>
  );
}

function PickerFrame() {
  const send = (place) => window.parent.postMessage({ type: "place-picked", place }, window.location.origin);
  const params = new URLSearchParams(window.location.search);
  const at = params.get("lat") && {
    lat: Number(params.get("lat")),
    lng: Number(params.get("lng")),
    name: params.get("ten"),
    ok: true,
  };
  return (
    <div className="h-dvh">
      <MapPicker initial={at || null} onConfirm={send} onCancel={() => send(null)} />
    </div>
  );
}

function RoadsFrame() {
  const [data, setData] = useState(null);
  useEffect(() => {
    const onMessage = (e) => {
      if (e.origin === window.location.origin && e.data?.type === "roads") setData(e.data);
    };
    window.addEventListener("message", onMessage);
    window.parent.postMessage({ type: "roads-ready" }, window.location.origin);
    return () => window.removeEventListener("message", onMessage);
  }, []);
  if (!data) return null;
  return (
    <div className="h-dvh">
      <RouteMap
        routes={data.options}
        recommendedRouteId={data.options.find((o) => o.recommended)?.route_id}
        selectedRouteId={data.chosen}
        onSelectRoute={(id) => window.parent.postMessage({ type: "road-picked", route_id: id }, window.location.origin)}
        origin={data.origin}
        destination={data.destination}
      />
    </div>
  );
}
const frame = new URLSearchParams(window.location.search);

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <Provider store={store}>
      <QueryClientProvider client={queryClient}>
        {frame.has("chon-vi-tri") ? <PickerFrame /> : frame.has("xem-duong") ? <RoadsFrame /> : <App />}
      </QueryClientProvider>
    </Provider>
  </React.StrictMode>,
);
