import { configureStore } from "@reduxjs/toolkit";
import authReducer from "@/features/accounts/authSlice";
import uiReducer from "./uiSlice";

export const store = configureStore({
  reducer: {
    auth: authReducer,
    ui: uiReducer,
  },
});
