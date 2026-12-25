import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Plus, RefreshCw, Trash2 } from "lucide-react";

import { createZone, deleteZone, listZones } from "./zonesApi";
import { EmptyState, ErrorAlert, Field, PageHeader } from "@/shared/common";
import LocationField from "@/features/places/LocationField";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

const TYPE_LABEL = { MOTORBIKE: "Xe máy", VAN: "Xe tải nhỏ (van)", TRUCK: "Xe tải" };
const ALL_TYPES = Object.keys(TYPE_LABEL);

function VehicleTypePicker({ selected, onToggle }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {ALL_TYPES.map((t) => (
        <button
          key={t}
          type="button"
          onClick={() => onToggle(t)}
          className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
            selected.includes(t)
              ? "bg-primary text-primary-foreground border-primary"
              : "bg-background text-muted-foreground hover:bg-muted"
          }`}
        >
          {TYPE_LABEL[t]}
        </button>
      ))}
    </div>
  );
}

function NewZoneForm({ onCreated }) {
  const [name, setName] = useState("");
  const [vehicleTypes, setVehicleTypes] = useState(["TRUCK"]);
  const [place, setPlace] = useState(null);
  const [radiusM, setRadiusM] = useState("500");
  const [note, setNote] = useState("");

  const toggleType = (t) => setVehicleTypes((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]));

  const createMutation = useMutation({
    mutationFn: () =>
      createZone({
        name,
        vehicle_types: vehicleTypes,
        center_lat: place.lat,
        center_lng: place.lng,
        radius_m: Number(radiusM),
        note: note.trim() || null,
      }),
    onSuccess: () => {
      setName("");
      setPlace(null);
      setRadiusM("500");
      setNote("");
      onCreated();
    },
  });

  const canSubmit = name.trim() && vehicleTypes.length > 0 && place && radiusM !== "";

  return (
    <div className="bg-secondary flex flex-col gap-3 rounded-xl p-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Field
          id="zone-name"
          label="Tên khu vực"
          placeholder="Khu cấm xe tải Q1"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="lg:col-span-2"
        />
        <div className="sm:col-span-2">
          <LocationField id="zone-place" label="Tâm khu vực" value={place} onChange={setPlace} />
        </div>
        <Field
          id="zone-radius"
          label="Bán kính (m)"
          type="number"
          min="1"
          value={radiusM}
          onChange={(e) => setRadiusM(e.target.value)}
        />
      </div>
      <div className="grid gap-1.5">
        <span className="text-xs font-medium">Áp dụng cho loại xe</span>
        <VehicleTypePicker selected={vehicleTypes} onToggle={toggleType} />
      </div>
      <Field
        id="zone-note"
        label="Ghi chú (tuỳ chọn)"
        placeholder="Biển cấm tải giờ cao điểm 6-9h, 16-20h"
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <div>
        <Button disabled={!canSubmit || createMutation.isPending} onClick={() => createMutation.mutate()}>
          <Plus className="size-4" /> Thêm khu vực
        </Button>
        {createMutation.error && <p className="text-destructive mt-2 text-xs">{createMutation.error.message}</p>}
      </div>
    </div>
  );
}

export default function RestrictedZonesPage() {
  const queryClient = useQueryClient();

  const {
    data: zones = [],
    isFetching: loading,
    error: queryError,
    refetch,
  } = useQuery({ queryKey: ["restricted-zones"], queryFn: listZones });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["restricted-zones"] });

  const deleteMutation = useMutation({
    mutationFn: (zoneId) => deleteZone(zoneId),
    onSuccess: invalidate,
  });

  const error = queryError?.message || deleteMutation.error?.message || "";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Chọn tuyến theo biển báo"
        title="Khu vực cấm/giới hạn theo loại xe"
        description="Khai báo khu vực có biển cấm tải/giới hạn loại xe thực tế — hệ thống tự chặn tạo tuyến nếu kho hoặc điểm giao nằm trong khu vực áp dụng cho loại xe đang gán."
        actions={
          <Button variant="outline" onClick={() => refetch()} disabled={loading}>
            <RefreshCw className={loading ? "animate-spin" : ""} /> Làm mới
          </Button>
        }
      />

      <NewZoneForm onCreated={invalidate} />

      <ErrorAlert title="Có lỗi xảy ra" onRetry={queryError ? refetch : undefined}>
        {error}
      </ErrorAlert>

      {!loading && zones.length === 0 && !error && (
        <EmptyState icon={Ban}>Chưa khai báo khu vực cấm/giới hạn nào.</EmptyState>
      )}

      {zones.length > 0 && (
        <Table stack>
          <TableHeader>
            <TableRow>
              <TableHead>Tên khu vực</TableHead>
              <TableHead>Loại xe áp dụng</TableHead>
              <TableHead>Phường</TableHead>
              <TableHead>Bán kính</TableHead>
              <TableHead>Ghi chú</TableHead>
              <TableHead className="text-right">Thao tác</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {zones.map((z) => (
              <TableRow key={z.zone_id}>
                <TableCell className="font-medium">{z.name}</TableCell>
                <TableCell data-label="Loại xe">
                  <div className="flex flex-wrap gap-1">
                    {z.vehicle_types.map((t) => (
                      <Badge key={t} variant="secondary">
                        {TYPE_LABEL[t] || t}
                      </Badge>
                    ))}
                  </div>
                </TableCell>
                <TableCell data-label="Phường">{z.commune || "—"}</TableCell>
                <TableCell data-label="Bán kính">{z.radius_m} m</TableCell>
                <TableCell data-label="Ghi chú" className="text-muted-foreground text-sm">
                  {z.note || "—"}
                </TableCell>
                <TableCell className="text-right">
                  <Button
                    size="sm"
                    variant="destructive"
                    disabled={deleteMutation.isPending}
                    onClick={() => {
                      if (window.confirm(`Xoá khu vực cấm ${z.name}?`)) deleteMutation.mutate(z.zone_id);
                    }}
                  >
                    <Trash2 className="size-4" /> Xoá
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
