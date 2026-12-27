import { describe, expect, it } from "vitest";
import authReducer, { clearUser, setUser } from "../authSlice";

describe("authSlice", () => {
  it("initial state có user là null khi chưa đăng nhập (localStorage trống)", () => {
    const state = authReducer(undefined, { type: "@@INIT" });
    expect(state.user).toBeNull();
  });

  it("setUser lưu user vào state", () => {
    const user = { id: "u1", fullName: "Minh Anh" };
    const state = authReducer(undefined, setUser(user));
    expect(state.user).toEqual(user);
  });

  it("clearUser xoá user khỏi state", () => {
    const loggedIn = authReducer(undefined, setUser({ id: "u1" }));
    const state = authReducer(loggedIn, clearUser());
    expect(state.user).toBeNull();
  });
});
