import { createSlice } from "@reduxjs/toolkit";

function readStoredTheme() {
  if (typeof window === "undefined") return false;
  return localStorage.getItem("logistics-theme-v2") === "dark";
}

export const pageFromAddress = () => window.location.hash.match(/^#\/([\w-]+)$/)?.[1] || "home";

const uiSlice = createSlice({
  name: "ui",
  initialState: {
    page: pageFromAddress(),
    collapsed: false,
    dark: readStoredTheme(),
    trafficFilter: null,
    openTripId: null,
    openTripTurn: 0,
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
      state.openTripTurn += 1;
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
