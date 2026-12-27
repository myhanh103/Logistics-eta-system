// Global State Store (Redux Toolkit) — xem sơ đồ kiến trúc state:
//   Local State    -> useState trong từng component (form input, popover mở/đóng...)
//   Global State   -> store này (đăng nhập, điều hướng — dùng chung nhiều nơi, không đến từ API)
//   Server Cache   -> React Query (xem src/lib/queryClient.js) — dữ liệu từ API, có cache
//                     (thông báo header trước đây hardcode trong store này; giờ là dữ liệu thật
//                     từ API nên chuyển qua React Query — xem main.jsx + services/notificationsApi.js)
import { configureStore } from "@reduxjs/toolkit";
import authReducer from "./authSlice";
import uiReducer from "./uiSlice";

export const store = configureStore({
  reducer: {
    auth: authReducer,
    ui: uiReducer,
  },
});
