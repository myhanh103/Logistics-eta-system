// Global State: phiên đăng nhập hiện tại (dùng ở header, sidebar, mọi trang).
// Nguồn sự thật vẫn là localStorage (qua services/authService.js) — slice này chỉ
// giữ bản sao trong Redux store để các component không phải tự đọc localStorage.
import { createSlice } from "@reduxjs/toolkit";
import { getCurrentUser } from "../services/authService";

const authSlice = createSlice({
  name: "auth",
  initialState: {
    user: getCurrentUser(),
  },
  reducers: {
    setUser(state, action) {
      state.user = action.payload;
    },
    clearUser(state) {
      state.user = null;
    },
  },
});

export const { setUser, clearUser } = authSlice.actions;
export default authSlice.reducer;
