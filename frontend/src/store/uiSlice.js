// Global State: điều hướng & tuỳ chọn giao diện dùng chung nhiều component
// (sidebar, header, và trang đang hiển thị trong main.jsx).
import { createSlice } from "@reduxjs/toolkit";

function readStoredTheme() {
  if (typeof window === "undefined") return false;
  return localStorage.getItem("logistics-theme") === "dark";
}

const uiSlice = createSlice({
  name: "ui",
  initialState: {
    page: "home",
    collapsed: false,
    dark: readStoredTheme(),
    // Payload điều hướng: trang đích đọc các giá trị này khi được mở từ nơi khác
    // (vd. bấm 1 thông báo giao thông sẽ mở trang Giao thông với filter tương ứng).
    trafficFilter: null,
    openTripId: null,
  },
  reducers: {
    setPage(state, action) {
      state.page = action.payload;
    },
    toggleCollapsed(state) {
      state.collapsed = !state.collapsed;
    },
    setCollapsed(state, action) {
      state.collapsed = action.payload;
    },
    toggleDark(state) {
      state.dark = !state.dark;
    },
    openTrip(state, action) {
      state.openTripId = action.payload;
      state.page = "tracking";
    },
    openTraffic(state, action) {
      const { route = "all", slot = "all" } = action.payload || {};
      state.trafficFilter = { route, slot, ts: Date.now() };
      state.page = "traffic";
    },
  },
});

export const { setPage, toggleCollapsed, setCollapsed, toggleDark, openTrip, openTraffic } = uiSlice.actions;
export default uiSlice.reducer;
