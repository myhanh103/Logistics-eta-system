import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { getMyProfile, updateMyProfile } from "./authService";
import { ErrorAlert, Field } from "@/shared/common";
import { Button } from "@/shared/ui/button";

export default function ProfileDialog({ user, onClose, onSaved }) {
  const ref = useRef(null);
  const [edited, setEdited] = useState({});
  const profile = useQuery({ queryKey: ["my-profile", user.id], queryFn: getMyProfile, gcTime: 0 });
  const form = { full_name: profile.data?.full_name ?? user.fullName, phone: profile.data?.phone ?? "", ...edited };
  const mutation = useMutation({ mutationFn: () => updateMyProfile(form), onSuccess: onSaved });
  useEffect(() => ref.current.showModal(), []);
  const set = (name) => (e) => setEdited({ ...edited, [name]: e.target.value });

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-labelledby="profile-title"
      className="bg-card text-card-foreground m-auto w-[min(26rem,calc(100%-2rem))] rounded-xl border p-5 shadow-lg backdrop:bg-black/50"
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <h2 id="profile-title" className="text-lg font-semibold">
          Thông tin của tôi
        </h2>
        <p className="text-muted-foreground text-sm">
          Tên đăng nhập: {user.username} · {user.roleLabel}
        </p>
        <Field
          id="profile-name"
          label="Họ và tên"
          required
          maxLength={100}
          autoComplete="name"
          value={form.full_name}
          onChange={set("full_name")}
        />
        <Field
          id="profile-phone"
          label="Số điện thoại"
          type="tel"
          maxLength={20}
          autoComplete="tel"
          value={form.phone}
          onChange={set("phone")}
        />
        <ErrorAlert title="Chưa lưu được">{(mutation.error || profile.error)?.message}</ErrorAlert>
        <div className="flex gap-2">
          <Button type="submit" disabled={mutation.isPending || !profile.data}>
            Lưu
          </Button>
          <Button type="button" variant="outline" onClick={onClose}>
            Đóng
          </Button>
        </div>
      </form>
    </dialog>
  );
}
