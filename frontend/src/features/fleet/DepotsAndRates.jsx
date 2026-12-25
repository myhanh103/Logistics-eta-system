import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";

import { createDepot, deleteDepot, getCostRates, listDepots, setCostRate } from "./settingsApi";
import { ErrorAlert, Field } from "@/shared/common";
import LocationField from "@/features/places/LocationField";
import { Button } from "@/shared/ui/button";

const EMPTY = { name: "", place: null };

function Depots() {
  const queryClient = useQueryClient();
  const { data: depots = [], error } = useQuery({ queryKey: ["depots"], queryFn: listDepots });
  const [form, setForm] = useState(EMPTY);
  const refresh = () => ["depots", "vehicles"].forEach((k) => queryClient.invalidateQueries({ queryKey: [k] }));
  const add = useMutation({
    mutationFn: () => createDepot({ name: form.name, lat: form.place.lat, lng: form.place.lng }),
    onSuccess: () => {
      setForm(EMPTY);
      refresh();
    },
  });
  const remove = useMutation({ mutationFn: deleteDepot, onSuccess: refresh });
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  return (
    <section className="space-y-3">
      <div>
        <h2 className="text-sm font-semibold">Kho hàng</h2>
        <p className="text-muted-foreground text-xs">
          Khi chia đơn tự động, mỗi đơn lấy ở kho gần nhất. Hệ thống coi như kho nào cũng có đủ hàng.
        </p>
      </div>
      <ErrorAlert>{error?.message || add.error?.message || remove.error?.message}</ErrorAlert>
      <ul className="divide-y border-y text-sm">
        {depots.length === 0 && <li className="text-muted-foreground py-2">Chưa khai kho nào.</li>}
        {depots.map((d) => (
          <li key={d.depot_id} className="flex items-center justify-between gap-3 py-2">
            <span>
              <strong>{d.name}</strong> <span className="text-muted-foreground">{d.commune}</span>
            </span>
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label={`Xoá ${d.name}`}
              disabled={remove.isPending}
              onClick={() => window.confirm(`Xoá ${d.name}? Tuyến cũ không bị ảnh hưởng.`) && remove.mutate(d.depot_id)}
            >
              <Trash2 className="size-4" />
            </Button>
          </li>
        ))}
      </ul>
      <form
        className="grid items-end gap-3 sm:grid-cols-[1fr_2fr_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        <Field id="depot-name" label="Tên kho" required value={form.name} onChange={set("name")} />
        <LocationField
          id="new-depot-place"
          label="Vị trí"
          value={form.place}
          onChange={(place) => setForm({ ...form, place })}
        />
        <Button type="submit" disabled={add.isPending || !form.place}>
          <Plus className="size-4" /> Thêm kho
        </Button>
      </form>
    </section>
  );
}

function RateRow({ type, label, rate }) {
  const queryClient = useQueryClient();
  const [perKm, setPerKm] = useState(rate?.per_km ?? "");
  const [perHour, setPerHour] = useState(rate?.per_hour ?? "");
  const save = useMutation({
    mutationFn: () => setCostRate({ vehicle_type: type, per_km: Number(perKm), per_hour: Number(perHour) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["cost-rates"] }),
  });
  return (
    <form
      className="grid items-end gap-3 py-3 sm:grid-cols-[2fr_1fr_1fr_auto]"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <p className="pb-2 text-sm font-medium">
        {label}
        {!rate && <span className="text-muted-foreground font-normal"> · chưa nhập</span>}
        {save.isSuccess && <span className="text-success font-normal"> · đã lưu</span>}
        {save.error && <span className="text-destructive font-normal"> · {save.error.message}</span>}
      </p>
      <Field
        id={`km-${type}`}
        label="Đồng mỗi km"
        type="number"
        min="0"
        required
        value={perKm}
        onChange={(e) => setPerKm(e.target.value)}
      />
      <Field
        id={`hour-${type}`}
        label="Đồng mỗi giờ"
        type="number"
        min="0"
        required
        value={perHour}
        onChange={(e) => setPerHour(e.target.value)}
      />
      <Button type="submit" variant="outline" disabled={save.isPending}>
        Lưu
      </Button>
    </form>
  );
}

export default function DepotsAndRates({ typeLabels }) {
  const { data: rates, error } = useQuery({ queryKey: ["cost-rates"], queryFn: getCostRates });
  return (
    <div className="grid gap-8 lg:grid-cols-2">
      <Depots />
      <section className="space-y-3">
        <div>
          <h2 className="text-sm font-semibold">Đơn giá theo loại xe</h2>
          <p className="text-muted-foreground text-xs">
            Mỗi km gồm xăng, hao mòn; mỗi giờ là tiền công. Chưa nhập thì đề xuất chia đơn không hiện chi phí.
          </p>
        </div>
        <ErrorAlert>{error?.message}</ErrorAlert>
        <div className="divide-y border-y">
          {rates &&
            Object.entries(typeLabels).map(([type, label]) => (
              <RateRow key={type} type={type} label={label} rate={rates[type]} />
            ))}
        </div>
      </section>
    </div>
  );
}
