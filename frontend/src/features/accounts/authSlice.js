import { createSlice } from "@reduxjs/toolkit";
import { getCurrentUser } from "./authService";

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
