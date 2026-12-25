import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { changePassword } from "./authService";
import { ErrorAlert, Field } from "@/shared/common";
import { Button } from "@/shared/ui/button";

export default function PasswordDialog({ onClose, onChanged, forced }) {
  const ref = useRef(null);
  const [form, setForm] = useState({ current: "", next: "", again: "" });
  const mismatch = form.again !== "" && form.next !== form.again;
  const mutation = useMutation({ mutationFn: () => changePassword(form.current, form.next), onSuccess: onChanged });
  useEffect(() => ref.current.showModal(), []);

  const field = (name, label, autoComplete) => (
    <Field
      id={`pw-${name}`}
      label={label}
      type="password"
      required
      minLength={name === "next" ? 8 : undefined}
      autoComplete={autoComplete}
      value={form[name]}
      onChange={(e) => setForm({ ...form, [name]: e.target.value })}
    />
  );

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-labelledby="pw-title"
      className="bg-card text-card-foreground m-auto w-[min(26rem,calc(100%-2rem))] rounded-xl border p-5 shadow-lg backdrop:bg-black/50"
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (form.next === form.again) mutation.mutate();
        }}
      >
        <h2 id="pw-title" className="text-lg font-semibold">
          Đổi mật khẩu
        </h2>
        <p className="text-muted-foreground text-sm">
          {forced
            ? "Bạn đang dùng mật khẩu tạm. Đổi mật khẩu rồi mới dùng tiếp được."
            : "Các thiết bị khác đang đăng nhập tài khoản này sẽ bị đăng xuất."}
        </p>
        {field("current", "Mật khẩu hiện tại", "current-password")}
        {field("next", "Mật khẩu mới (từ 8 ký tự)", "new-password")}
        {field("again", "Nhập lại mật khẩu mới", "new-password")}
        {mismatch && <p className="text-destructive text-sm">Hai lần nhập chưa giống nhau.</p>}
        <ErrorAlert title="Chưa đổi được">{mutation.error?.message}</ErrorAlert>
        <div className="flex gap-2">
          <Button type="submit" disabled={mutation.isPending || mismatch}>
            Đổi mật khẩu
          </Button>
          <Button type="button" variant="outline" onClick={onClose}>
            {forced ? "Đăng xuất" : "Đóng"}
          </Button>
        </div>
      </form>
    </dialog>
  );
}
