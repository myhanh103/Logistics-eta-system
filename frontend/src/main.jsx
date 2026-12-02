import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { ChartColumn, Gauge, MapPinned, Route, Truck, Waypoints } from "lucide-react";

import Week2RoutePlanner from "./Week2RoutePlanner";
import TrafficDashboard from "./pages/TrafficDashboard";
import MultiStopPage from "./pages/MultiStopPage";
import LiveTrackingPage from "./pages/LiveTrackingPage";
import ModelEvaluationPage from "./pages/ModelEvaluationPage";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import "./index.css";

const PAGES = [
  { id: "routes", label: "So sánh tuyến", icon: Route, Component: Week2RoutePlanner },
  { id: "traffic", label: "Giao thông", icon: Gauge, Component: TrafficDashboard },
  { id: "multistop", label: "Giao nhiều điểm", icon: Waypoints, Component: MultiStopPage },
  { id: "tracking", label: "Theo dõi chuyến", icon: Truck, Component: LiveTrackingPage },
  { id: "evaluation", label: "Đánh giá mô hình", icon: ChartColumn, Component: ModelEvaluationPage },
];

function App() {
  const [page, setPage] = useState("routes");
  // Chuyến vừa tạo ở "Giao nhiều điểm" -> mở ngay ở "Theo dõi chuyến"
  const [openTripId, setOpenTripId] = useState(null);
  const openTrip = (tripId) => {
    setOpenTripId(tripId);
    setPage("tracking");
  };

  return (
    <Tabs value={page} onValueChange={setPage} className="min-h-screen gap-0">
      <header className="bg-background/80 sticky top-0 z-20 border-b backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3 sm:px-6 xl:flex-row xl:items-center xl:justify-between">
          <div className="flex items-center gap-3">
            <div className="bg-primary text-primary-foreground flex size-9 items-center justify-center rounded-lg">
              <MapPinned className="size-5" />
            </div>
            <div className="leading-tight">
              <p className="font-semibold tracking-tight">Logistics ETA</p>
              <p className="text-muted-foreground text-xs">Dự báo thời gian và chọn tuyến giao hàng · TP.HCM</p>
            </div>
          </div>

          <TabsList className="h-10 w-full justify-start overflow-x-auto xl:w-auto" aria-label="Điều hướng chức năng">
            {PAGES.map(({ id, label, icon: Icon }) => (
              <TabsTrigger key={id} value={id} className="px-3">
                <Icon />
                {label}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6">
        {PAGES.map(({ id, Component }) => (
          <TabsContent key={id} value={id}>
            <Component onOpenTrip={openTrip} openTripId={openTripId} />
          </TabsContent>
        ))}
      </main>
    </Tabs>
  );
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
