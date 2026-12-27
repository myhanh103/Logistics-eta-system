import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Provider, useDispatch, useSelector } from "react-redux";
import { QueryClientProvider, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Ban,
  Bell,
  Building2,
  Car,
  ChartColumn,
  CheckCheck,
  Clock,
  Gauge,
  Home,
  Loader2,
  LogOut,
  MapPinned,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Route,
  Search,
  Sparkles,
  Split,
  Sun,
  Truck,
  User,
  UserCheck,
  Users,
  Waypoints,
} from "lucide-react";

// AuthPage là màn hình đầu tiên khi chưa đăng nhập -> tải ngay, không lazy (tránh nháy màn hình chờ).
// Các trang còn lại chỉ tải khi người dùng thật sự vào (code-splitting theo route, xem lazyPages.js),
// giảm bundle chính ban đầu — đặc biệt các trang có bản đồ (maplibre-gl) hoặc biểu đồ nặng.
import AuthPage from "./pages/AuthPage";
import {
  HomeDashboardPage,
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
} from "./pages/lazyPages";
import { logoutUser } from "./services/authService";
import {
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  relativeTime,
} from "./services/notificationsApi";
import { listTrips } from "./services/trackingApi";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { store } from "./store/store";
import { queryClient } from "./lib/queryClient";
import { setUser, clearUser } from "./store/authSlice";
import {
  setPage,
  setCollapsed as setCollapsedAction,
  toggleDark,
  openTrip as openTripAction,
  openTraffic as openTrafficAction,
} from "./store/uiSlice";
import "./index.css";

const BASE_NAV_GROUPS = [
  {
    group: "Bảng điều khiển",
    items: [
      {
        id: "home",
        label: "Trang chủ",
        subtitle: "Tổng quan vận hành",
        icon: Home,
        Component: HomeDashboardPage,
      },
    ],
  },
  {
    group: "Điều phối",
    items: [
      {
        id: "routes",
        label: "So sánh tuyến",
        subtitle: "Dự báo ETA & đề xuất",
        icon: Route,
        Component: RouteComparePage,
      },
      {
        id: "multistop",
        label: "Giao nhiều điểm",
        subtitle: "Tối ưu thứ tự VRP",
        icon: Waypoints,
        Component: MultiStopPage,
      },
      {
        id: "tracking",
        label: "Theo dõi chuyến",
        subtitle: "GPS realtime & cảnh báo",
        icon: Truck,
        Component: LiveTrackingPage,
      },
    ],
  },
  {
    group: "Phân tích",
    items: [
      {
        id: "traffic",
        label: "Giao thông",
        subtitle: "Tốc độ & mật độ tuyến",
        icon: Gauge,
        Component: TrafficDashboard,
      },
      {
        id: "evaluation",
        label: "Đánh giá mô hình",
        subtitle: "MAE & Benchmark ML",
        icon: ChartColumn,
        Component: ModelEvaluationPage,
      },
    ],
  },
];

// Mục "Duyệt shipper" chỉ dành cho nhân viên/quản trị (role "staff"/"admin") — khách hàng và
// shipper không cần thấy, backend cũng chặn ở API nếu cố gọi thẳng.
const ADMIN_NAV_GROUP = {
  group: "Quản trị",
  items: [
    {
      id: "shipper-approval",
      label: "Duyệt shipper",
      subtitle: "Tài khoản shipper chờ duyệt",
      icon: UserCheck,
      Component: ShipperApprovalPage,
    },
    {
      id: "shipper-management",
      label: "Quản lý shipper",
      subtitle: "Hồ sơ, khoá/mở khoá, khối lượng việc",
      icon: Users,
      Component: ShipperManagementPage,
    },
    {
      id: "vehicle-management",
      label: "Quản lý phương tiện",
      subtitle: "Đội xe, bảo trì, gán cho shipper",
      icon: Car,
      Component: VehicleManagementPage,
    },
    {
      id: "restricted-zones",
      label: "Khu vực cấm theo loại xe",
      subtitle: "Chọn tuyến theo biển báo",
      icon: Ban,
      Component: RestrictedZonesPage,
    },
    {
      id: "multi-vehicle-routing",
      label: "Phân tuyến đa xe (VRP)",
      subtitle: "Chia đơn cho nhiều shipper cùng lúc",
      icon: Split,
      Component: MultiVehicleRoutingPage,
    },
  ],
};

function getNavGroups(role) {
  return role === "staff" || role === "admin" ? [...BASE_NAV_GROUPS, ADMIN_NAV_GROUP] : BASE_NAV_GROUPS;
}
// Danh sách thông báo khởi tạo giờ nằm trong store/notificationsSlice.js (Global State).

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
  // Global State (Redux store) — xem src/store/*.js
  const user = useSelector((s) => s.auth.user);
  const page = useSelector((s) => s.ui.page);
  const collapsed = useSelector((s) => s.ui.collapsed);
  const dark = useSelector((s) => s.ui.dark);
  const trafficFilter = useSelector((s) => s.ui.trafficFilter);
  const openTripId = useSelector((s) => s.ui.openTripId);

  // Thông báo (dữ liệu thật từ API, không còn hardcode) — xem services/notificationsApi.js.
  const queryClient = useQueryClient();
  const { data: rawNotifications = [] } = useQuery({
    queryKey: ["notifications"],
    queryFn: () => listNotifications(),
    refetchInterval: 30_000,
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

  // Menu điều hướng phụ thuộc vai trò (mục "Duyệt shipper" chỉ staff/admin mới thấy).
  const navGroups = useMemo(() => getNavGroups(user?.role), [user?.role]);
  const allPages = useMemo(() => navGroups.flatMap((g) => g.items), [navGroups]);

  // Local State: chỉ dùng trong component header này, không ai khác cần biết.
  const [showNotif, setShowNotif] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [quickTrips, setQuickTrips] = useState([]);
  const [rerouteSeed, setRerouteSeed] = useState(null);
  const hcmcTime = useHcmcClock();
  const headerRef = useRef(null);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", dark);
    localStorage.setItem("logistics-theme", dark ? "dark" : "light");
  }, [dark]);

  useEffect(() => {
    const handleOutside = (e) => {
      if (headerRef.current && !headerRef.current.contains(e.target)) {
        setShowNotif(false);
        setShowProfile(false);
        setSearchOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen(true);
        listTrips()
          .then((d) => setQuickTrips(Array.isArray(d) ? d : []))
          .catch(() => {});
      } else if (e.key === "Escape") {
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

  // Token hết hạn/không hợp lệ (api.js phát sự kiện này khi 1 request bất kỳ nhận HTTP 401):
  // đưa người dùng về lại màn hình đăng nhập thay vì để trang hiện tại tiếp tục hiển thị dữ liệu cũ.
  useEffect(() => {
    const handleUnauthorized = () => {
      logoutUser();
      dispatch(clearUser());
    };
    window.addEventListener("auth:unauthorized", handleUnauthorized);
    return () => window.removeEventListener("auth:unauthorized", handleUnauthorized);
  }, [dispatch]);

  const setPageAction = (id) => dispatch(setPage(id));
  const openTrip = (tripId) => dispatch(openTripAction(tripId));
  const openTraffic = (payload) => dispatch(openTrafficAction(payload));

  const handleReroute = ({ origin, destination }) => {
    setRerouteSeed({ origin, destination, ts: Date.now() });
    setPage("routes");
  };

  const handleLogout = () => {
    logoutUser();
    dispatch(clearUser());
    setShowProfile(false);
    setShowNotif(false);
    dispatch(setPage("home"));
  };

  const unreadCount = notifications.filter((n) => n.unread).length;

  const handleNotifClick = (notif) => {
    if (notif.unread) markReadMutation.mutate(notif.id);
    setShowNotif(false);
  };

  const markAllRead = () => {
    markAllReadMutation.mutate();
  };

  if (!user) {
    return (
      <AuthPage
        onAuthenticated={(authedUser) => {
          dispatch(setUser(authedUser));
          setPageAction("home");
        }}
        dark={dark}
        onToggleDark={() => dispatch(toggleDark())}
      />
    );
  }

  const activePage = allPages.find((p) => p.id === page) || allPages[0];
  const ActiveComponent = activePage.Component;

  return (
    <div className="bg-background text-foreground flex min-h-screen">
      {/* Desktop Control Tower Sidebar */}
      <aside
        className={cn(
          "bg-card sticky top-0 hidden h-screen shrink-0 flex-col border-r transition-all duration-200 lg:flex",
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

        <nav className="flex-1 space-y-5 overflow-y-auto p-3" aria-label="Điều hướng chức năng">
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
            <div key={section.group} className="space-y-1">
              {!collapsed && (
                <p className="text-muted-foreground px-2.5 pb-1 font-mono text-[10px] font-semibold tracking-wider uppercase">
                  {section.group}
                </p>
              )}
              {section.items.map(({ id, label, subtitle, icon: Icon }) => {
                const active = page === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setPageAction(id)}
                    title={collapsed ? label : undefined}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "group relative flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition-all",
                      active
                        ? "bg-primary/10 text-primary font-semibold"
                        : "text-muted-foreground hover:bg-muted/70 hover:text-foreground",
                      collapsed && "justify-center px-0",
                    )}
                  >
                    {active && (
                      <span aria-hidden className="bg-primary absolute top-2 bottom-2 left-0 w-1 rounded-r-full" />
                    )}
                    <Icon
                      className={cn(
                        "size-[18px] shrink-0",
                        active ? "text-primary" : "text-muted-foreground group-hover:text-foreground",
                      )}
                    />
                    {!collapsed && (
                      <div className="min-w-0 flex-1 leading-tight">
                        <p className="truncate text-sm">{label}</p>
                        <p className={cn("truncate text-[11px]", active ? "text-primary/80" : "text-muted-foreground")}>
                          {subtitle}
                        </p>
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="space-y-2.5 border-t p-3">
          {!collapsed && (
            <div className="bg-muted/60 space-y-2 rounded-xl border p-3">
              <div className="flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5 font-semibold">
                  <Sparkles className="text-primary size-3.5" />
                  ML Engine
                </span>
                <span className="bg-success/15 text-success rounded-full px-2 py-0.5 font-mono text-[10px] font-medium">
                  ONLINE
                </span>
              </div>
              <p className="text-muted-foreground text-[11px] leading-relaxed">
                Random Forest + OSRM đang dự báo ETA theo thời gian thực.
              </p>
              <Button
                size="sm"
                variant="outline"
                className="h-7 w-full text-xs"
                onClick={() => setPageAction("evaluation")}
              >
                Xem độ chính xác
              </Button>
            </div>
          )}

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

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header ref={headerRef} className="bg-card/85 sticky top-0 z-30 border-b backdrop-blur-md">
          <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-2.5 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-center justify-between gap-3">
              {/* Mobile Brand */}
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

              {/* Desktop Breadcrumb */}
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

              {/* Mobile Right Actions */}
              <div className="flex items-center gap-1.5 lg:hidden">
                <Button
                  variant="outline"
                  size="icon-sm"
                  onClick={() => dispatch(toggleDark())}
                  aria-label="Đổi giao diện sáng/tối"
                >
                  {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
                </Button>
                <Button variant="outline" size="icon-sm" onClick={handleLogout} aria-label="Đăng xuất">
                  <LogOut className="size-4" />
                </Button>
              </div>
            </div>

            {/* Mobile Horizontal Navigation */}
            <nav className="flex gap-1.5 overflow-x-auto pb-0.5 lg:hidden" aria-label="Điều hướng nhanh">
              {allPages.map(({ id, label, icon: Icon }) => {
                const active = page === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setPageAction(id)}
                    className={cn(
                      "flex shrink-0 items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
                      active
                        ? "border-primary bg-primary text-primary-foreground"
                        : "bg-background text-muted-foreground hover:text-foreground",
                    )}
                  >
                    <Icon className="size-3.5" />
                    {label}
                  </button>
                );
              })}
            </nav>

            {/* Desktop Right Utility Controls */}
            <div className="hidden items-center gap-2 lg:flex">
              {/* Quick Search (Ctrl+K) */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => {
                    setSearchOpen((v) => !v);
                    setShowNotif(false);
                    setShowProfile(false);
                    listTrips()
                      .then((d) => setQuickTrips(Array.isArray(d) ? d : []))
                      .catch(() => {});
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
                    <input
                      autoFocus
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Gõ tên trang, mã chuyến hoặc R1/R2/R3…"
                      className="bg-background mb-2 h-8 w-full rounded-lg border px-2.5 text-xs outline-none focus:ring-2 focus:ring-primary/30"
                    />
                    <div className="max-h-60 space-y-1 overflow-y-auto text-xs">
                      {allPages
                        .filter((p) => p.label.toLowerCase().includes(searchQuery.trim().toLowerCase()))
                        .map((p) => (
                          <button
                            key={p.id}
                            type="button"
                            onClick={() => {
                              setPageAction(p.id);
                              setSearchOpen(false);
                              setSearchQuery("");
                            }}
                            className="hover:bg-accent flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left"
                          >
                            <span className="flex items-center gap-2 font-medium">
                              <p.icon className="text-primary size-3.5" />
                              {p.label}
                            </span>
                            <span className="text-muted-foreground text-[10px]">Trang</span>
                          </button>
                        ))}
                      {["R1", "R2", "R3"]
                        .filter((r) => r.toLowerCase().includes(searchQuery.trim().toLowerCase()))
                        .map((r) => (
                          <button
                            key={r}
                            type="button"
                            onClick={() => {
                              openTraffic({ route: r, slot: "all" });
                              setSearchOpen(false);
                              setSearchQuery("");
                            }}
                            className="hover:bg-accent flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left"
                          >
                            <span className="font-mono font-medium">Tuyến {r}</span>
                            <span className="text-muted-foreground text-[10px]">Giao thông</span>
                          </button>
                        ))}
                      {quickTrips
                        .filter((t) => t.trip_id.toLowerCase().includes(searchQuery.trim().toLowerCase()))
                        .slice(0, 5)
                        .map((t) => (
                          <button
                            key={t.trip_id}
                            type="button"
                            onClick={() => {
                              openTrip(t.trip_id);
                              setSearchOpen(false);
                              setSearchQuery("");
                            }}
                            className="hover:bg-accent flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left"
                          >
                            <span className="font-mono font-medium">{t.trip_id}</span>
                            <span className="text-muted-foreground text-[10px]">Chuyến giao</span>
                          </button>
                        ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Notifications */}
              <div className="relative">
                <Button
                  variant="outline"
                  size="icon-sm"
                  onClick={() => {
                    setShowNotif((v) => !v);
                    setShowProfile(false);
                  }}
                  aria-label="Thông báo"
                  className="relative"
                >
                  <Bell className="size-4" />
                  {unreadCount > 0 && (
                    <span className="bg-primary absolute -top-0.5 -right-0.5 size-2.5 rounded-full ring-2 ring-card" />
                  )}
                </Button>
                {showNotif && (
                  <div className="bg-popover text-popover-foreground absolute right-0 mt-2 w-80 rounded-xl border p-3 shadow-lg">
                    <div className="mb-2 flex items-center justify-between">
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
                      {notifications.map((n) => (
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
                            <span className="text-muted-foreground text-[10px]">{n.time}</span>
                          </div>
                          <p className="text-muted-foreground mt-0.5">{n.desc}</p>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <Button
                variant="outline"
                size="icon-sm"
                onClick={() => dispatch(toggleDark())}
                aria-label={dark ? "Chuyển sang giao diện sáng" : "Chuyển sang giao diện tối"}
              >
                {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
              </Button>

              <div className="bg-border mx-1 h-5 w-px" />

              {/* Clickable User Profile Popover */}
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
                    <div className="pt-2.5">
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

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:py-8">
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
            />
          </Suspense>
        </main>
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <Provider store={store}>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </Provider>
  </React.StrictMode>,
);
