import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Lock, Plus, Unlock } from "lucide-react";

import { createUser, listUsers, resetPassword, setUserActive } from "./usersApi";
import { ErrorAlert, Field, PageHeader, SuccessAlert } from "@/shared/common";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

const ROLES = { admin: "Quản trị", manager: "Quản lý", shipper: "Shipper", customer: "Khách hàng" };
const STATES = { active: "Đang dùng", pending: "Chờ duyệt", locked: "Đã khoá" };
const stateOf = (u) => (u.is_active ? "active" : u.pending_approval ? "pending" : "locked");
const plain = (s) =>
  String(s || "")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replace(/đ/gi, "d")
    .toLowerCase();
const EMPTY = { username: "", full_name: "", password: "", role: "manager", vehicle_id: "" };

function NewUserForm({ onCreated }) {
  const [form, setForm] = useState(EMPTY);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const mutation = useMutation({
    mutationFn: ({ vehicle_id, ...body }) => {
      return createUser(body.role === "shipper" ? { ...body, vehicle_id } : body);
    },
    onSuccess: () => {
      setForm(EMPTY);
      onCreated();
    },
  });
  return (
    <form
      className="space-y-3 border-y py-4"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate(form);
      }}
    >
      <h2 className="text-sm font-semibold">Tạo tài khoản nhân viên</h2>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="grid gap-1.5">
          <label className="text-xs font-medium" htmlFor="u-role">
            Vai trò
          </label>
          <select
            id="u-role"
            className="border-input bg-background h-9 rounded-md border px-3 text-sm shadow-xs"
            value={form.role}
            onChange={set("role")}
          >
            {["manager", "shipper", "admin"].map((r) => (
              <option key={r} value={r}>
                {ROLES[r]}
              </option>
            ))}
          </select>
        </div>
        <Field id="u-name" label="Họ tên" required value={form.full_name} onChange={set("full_name")} />
        <Field
          id="u-username"
          label="Tên đăng nhập"
          required
          minLength={3}
          autoComplete="off"
          value={form.username}
          onChange={set("username")}
        />
        <Field
          id="u-password"
          label="Mật khẩu (từ 8 ký tự)"
          type="password"
          required
          minLength={8}
          autoComplete="new-password"
          value={form.password}
          onChange={set("password")}
        />
        {form.role === "shipper" && (
          <Field id="u-vehicle" label="Mã xe" required value={form.vehicle_id} onChange={set("vehicle_id")} />
        )}
      </div>
      <Button type="submit" size="sm" disabled={mutation.isPending}>
        <Plus className="size-4" /> Tạo tài khoản
      </Button>
      <ErrorAlert title="Chưa tạo được tài khoản">{mutation.error?.message}</ErrorAlert>
      <SuccessAlert>
        {mutation.isSuccess &&
          `Đã tạo tài khoản ${mutation.variables.username}. Gửi riêng mật khẩu cho người dùng; họ phải đổi mật khẩu ở lần đăng nhập đầu.`}
      </SuccessAlert>
    </form>
  );
}

export default function AccountsPage({ user: me }) {
  const queryClient = useQueryClient();
  const { data: users = [], error, isLoading } = useQuery({ queryKey: ["users"], queryFn: listUsers });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["users"] });
  const reset = useMutation({ mutationFn: resetPassword });
  const active = useMutation({ mutationFn: ({ id, on }) => setUserActive(id, on), onSuccess: refresh });
  const [filter, setFilter] = useState({ text: "", role: "", state: "" });
  const shown = users.filter(
    (u) =>
      plain(`${u.full_name} ${u.username}`).includes(plain(filter.text.trim())) &&
      (!filter.role || u.role === filter.role) &&
      (!filter.state || stateOf(u) === filter.state),
  );
  const busy = reset.isPending || active.isPending;

  const askReset = (u) => {
    if (window.confirm(`Đặt lại mật khẩu của ${u.full_name}? Người này sẽ bị đăng xuất khỏi mọi thiết bị.`))
      reset.mutate(u.user_id);
  };
  const askLock = (u) => {
    if (window.confirm(`Khoá tài khoản của ${u.full_name}?`)) active.mutate({ id: u.user_id, on: false });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quản trị"
        title="Tài khoản"
        description="Tạo tài khoản nhân viên, đặt lại mật khẩu, khoá hoặc mở khoá."
      />
      <ErrorAlert>{error?.message || reset.error?.message || active.error?.message}</ErrorAlert>
      {reset.data && (
        <div className="border-warning/40 bg-warning/10 space-y-1 rounded-lg border p-4 text-sm" role="status">
          <p>
            Mật khẩu tạm của <strong>{reset.data.username}</strong>:{" "}
            <code className="bg-background rounded border px-2 py-0.5 text-base font-semibold select-all">
              {reset.data.temporary_password}
            </code>
          </p>
          <p className="text-muted-foreground">Chỉ hiện một lần. Gửi riêng cho người dùng và nhắc họ đổi ngay.</p>
          <Button size="sm" variant="outline" onClick={() => reset.reset()}>
            Đã ghi lại, ẩn đi
          </Button>
        </div>
      )}
      <NewUserForm onCreated={refresh} />
      <div className="flex flex-wrap items-end gap-3">
        <Field
          id="u-find"
          label="Tìm tên"
          type="search"
          value={filter.text}
          onChange={(e) => setFilter({ ...filter, text: e.target.value })}
        />
        {[
          ["role", "Lọc vai trò", "Mọi vai trò", ROLES],
          ["state", "Lọc trạng thái", "Mọi trạng thái", STATES],
        ].map(([key, label, all, options]) => (
          <select
            key={key}
            aria-label={label}
            className="border-input bg-background h-9 rounded-md border px-3 text-sm shadow-xs"
            value={filter[key]}
            onChange={(e) => setFilter({ ...filter, [key]: e.target.value })}
          >
            <option value="">{all}</option>
            {Object.entries(options).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        ))}
      </div>
      {isLoading ? (
        <p className="text-muted-foreground text-sm">Đang tải…</p>
      ) : shown.length === 0 ? (
        <p className="text-muted-foreground text-sm">Không có tài khoản nào khớp bộ lọc.</p>
      ) : (
        <Table stack>
          <TableHeader>
            <TableRow>
              <TableHead>Họ tên</TableHead>
              <TableHead>Tên đăng nhập</TableHead>
              <TableHead>Vai trò</TableHead>
              <TableHead>Trạng thái</TableHead>
              <TableHead className="text-right">Thao tác</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((u) => (
              <TableRow key={u.user_id}>
                <TableCell className="font-medium">{u.full_name}</TableCell>
                <TableCell data-label="Tên đăng nhập" className="font-mono">
                  {u.username}
                </TableCell>
                <TableCell data-label="Vai trò">{ROLES[u.role] || u.role}</TableCell>
                <TableCell data-label="Trạng thái">
                  <Badge variant={stateOf(u) === "locked" ? "destructive" : "secondary"}>{STATES[stateOf(u)]}</Badge>
                </TableCell>
                <TableCell className="space-x-2 text-right">
                  {u.user_id === me.id ? (
                    <span className="text-muted-foreground text-xs">Tài khoản của bạn</span>
                  ) : (
                    <>
                      <Button size="sm" variant="outline" disabled={busy} onClick={() => askReset(u)}>
                        <KeyRound className="size-4" /> Đặt lại mật khẩu
                      </Button>
                      {u.is_active ? (
                        <Button size="sm" variant="outline" disabled={busy} onClick={() => askLock(u)}>
                          <Lock className="size-4" /> Khoá
                        </Button>
                      ) : (
                        <Button size="sm" disabled={busy} onClick={() => active.mutate({ id: u.user_id, on: true })}>
                          <Unlock className="size-4" /> {u.pending_approval ? "Duyệt" : "Mở khoá"}
                        </Button>
                      )}
                    </>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
