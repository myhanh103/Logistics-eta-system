import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2, Link2Off, Plus, RefreshCw, Trash2, Truck } from "lucide-react";

import { listDepots } from "./settingsApi";
import { listShippers } from "@/features/accounts/shipperManagementApi";
import {
  assignVehicle,
  createVehicle,
  deleteVehicle,
  listVehicles,
  setVehicleDepot,
  unassignVehicle,
  updateVehicle,
} from "./vehiclesApi";
import { EmptyState, ErrorAlert, Field, PageHeader } from "@/shared/common";
import DepotsAndRates from "./DepotsAndRates";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/shared/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

const TYPE_LABEL = { MOTORBIKE: "Xe máy", VAN: "Xe tải nhỏ (van)", TRUCK: "Xe tải" };
const STATUS_LABEL = { ACTIVE: "Hoạt động", MAINTENANCE: "Bảo trì", INACTIVE: "Ngưng dùng" };
const STATUS_TONE = { ACTIVE: "secondary", MAINTENANCE: "outline", INACTIVE: "destructive" };

function NewVehicleForm({ onCreated }) {
  const [plateNumber, setPlateNumber] = useState("");
  const [vehicleType, setVehicleType] = useState("MOTORBIKE");
  const [capacityKg, setCapacityKg] = useState("");

  const createMutation = useMutation({
    mutationFn: () =>
      createVehicle({
        plate_number: plateNumber,
        vehicle_type: vehicleType,
        capacity_kg: capacityKg ? Number(capacityKg) : null,
      }),
    onSuccess: () => {
      setPlateNumber("");
      setCapacityKg("");
      onCreated();
    },
  });

  return (
    <div className="bg-secondary flex flex-col gap-3 rounded-xl p-4 sm:flex-row sm:items-end">
      <Field
        id="new-plate"
        label="Biển số"
        placeholder="59A1-12345"
        value={plateNumber}
        onChange={(e) => setPlateNumber(e.target.value)}
      />
      <div className="grid gap-1.5">
        <label className="text-xs font-medium" htmlFor="new-type">
          Loại xe
        </label>
        <Select value={vehicleType} onValueChange={setVehicleType}>
          <SelectTrigger id="new-type" className="w-[160px]">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(TYPE_LABEL).map(([v, label]) => (
              <SelectItem key={v} value={v}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <Field
        id="new-capacity"
        label="Tải trọng (kg)"
        type="number"
        min="0"
        value={capacityKg}
        onChange={(e) => setCapacityKg(e.target.value)}
      />
      <Button disabled={!plateNumber.trim() || createMutation.isPending} onClick={() => createMutation.mutate()}>
        <Plus className="size-4" /> Thêm xe
      </Button>
      {createMutation.error && <p className="text-destructive text-xs">{createMutation.error.message}</p>}
    </div>
  );
}

function AssignCell({ vehicle, shippers, onChanged }) {
  const assignMutation = useMutation({
    mutationFn: (shipperId) => assignVehicle(vehicle.vehicle_id, shipperId),
    onSuccess: onChanged,
  });
  const unassignMutation = useMutation({
    mutationFn: () => unassignVehicle(vehicle.vehicle_id),
    onSuccess: onChanged,
  });
  const busy = assignMutation.isPending || unassignMutation.isPending;
  const failure = assignMutation.error || unassignMutation.error;
  const problem = failure && (
    <p role="alert" className="text-destructive mt-1 text-xs">
      {failure.message}
    </p>
  );

  if (vehicle.assigned_shipper_id) {
    const shipper = shippers.find((s) => s.shipper_id === vehicle.assigned_shipper_id);
    return (
      <div className="flex items-center gap-2">
        <Badge variant="secondary">{shipper?.full_name || `Shipper #${vehicle.assigned_shipper_id}`}</Badge>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => unassignMutation.mutate()}>
          <Link2Off className="size-4" /> Gỡ gán
        </Button>
        {problem}
      </div>
    );
  }
  return (
    <>
      <Select
        value=""
        disabled={busy || vehicle.status !== "ACTIVE"}
        onValueChange={(id) => id && assignMutation.mutate(Number(id))}
      >
        <SelectTrigger className="w-[180px]" aria-label={`Gán shipper cho xe ${vehicle.plate_number}`}>
          <SelectValue placeholder={vehicle.status !== "ACTIVE" ? "Chỉ gán khi ACTIVE" : "Gán cho shipper…"} />
        </SelectTrigger>
        <SelectContent>
          {shippers.map((s) => (
            <SelectItem key={s.shipper_id} value={String(s.shipper_id)}>
              <Link2 className="size-3.5" /> {s.full_name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {problem}
    </>
  );
}

export default function VehicleManagementPage() {
  const queryClient = useQueryClient();

  const {
    data: vehicles = [],
    isFetching: loading,
    error: queryError,
    refetch,
  } = useQuery({ queryKey: ["vehicles"], queryFn: () => listVehicles() });

  const { data: shippers = [] } = useQuery({
    queryKey: ["shippers-management", false],
    queryFn: () => listShippers(false),
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["vehicles"] });

  const statusMutation = useMutation({
    mutationFn: ({ vehicleId, status }) => updateVehicle(vehicleId, { status }),
    onSuccess: invalidate,
  });
  const deleteMutation = useMutation({
    mutationFn: (vehicleId) => deleteVehicle(vehicleId),
    onSuccess: invalidate,
  });

  const { data: depots = [] } = useQuery({ queryKey: ["depots"], queryFn: listDepots });
  const depotMutation = useMutation({
    mutationFn: ({ vehicleId, depotId }) => setVehicleDepot(vehicleId, depotId),
    onSuccess: invalidate,
  });

  const error =
    queryError?.message ||
    depotMutation.error?.message ||
    statusMutation.error?.message ||
    deleteMutation.error?.message ||
    "";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quản trị đội xe"
        title="Quản lý phương tiện"
        description="Thêm xe, cập nhật bảo trì, gán xe cho shipper; khai kho hàng và đơn giá."
        actions={
          <Button variant="outline" onClick={() => refetch()} disabled={loading}>
            <RefreshCw className={loading ? "animate-spin" : ""} /> Làm mới
          </Button>
        }
      />

      <NewVehicleForm onCreated={invalidate} />

      <ErrorAlert title="Có lỗi xảy ra" onRetry={queryError ? refetch : undefined}>
        {error}
      </ErrorAlert>

      {!loading && vehicles.length === 0 && !error && (
        <EmptyState icon={Truck}>Chưa có xe nào. Thêm xe ở trên rồi gán cho shipper để họ nhận được đơn.</EmptyState>
      )}

      {vehicles.length > 0 && (
        <Table stack>
          <TableHeader>
            <TableRow>
              <TableHead>Biển số</TableHead>
              <TableHead>Loại xe</TableHead>
              <TableHead>Tải trọng</TableHead>
              <TableHead>Trạng thái</TableHead>
              {depots.length > 0 && <TableHead>Kho</TableHead>}
              <TableHead>Gán cho shipper</TableHead>
              <TableHead className="text-right">Thao tác</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {vehicles.map((v) => (
              <TableRow key={v.vehicle_id}>
                <TableCell className="font-mono font-medium">{v.plate_number}</TableCell>
                <TableCell data-label="Loại xe">{TYPE_LABEL[v.vehicle_type] || v.vehicle_type}</TableCell>
                <TableCell data-label="Tải trọng">{v.capacity_kg != null ? `${v.capacity_kg} kg` : "—"}</TableCell>
                <TableCell data-label="Trạng thái">
                  <Select
                    value={v.status}
                    onValueChange={(status) => statusMutation.mutate({ vehicleId: v.vehicle_id, status })}
                  >
                    <SelectTrigger className="w-[150px]" aria-label={`Trạng thái xe ${v.plate_number}`}>
                      <Badge variant={STATUS_TONE[v.status]} className="mr-1">
                        {STATUS_LABEL[v.status]}
                      </Badge>
                    </SelectTrigger>
                    <SelectContent>
                      {Object.entries(STATUS_LABEL).map(([s, label]) => (
                        <SelectItem key={s} value={s}>
                          {label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </TableCell>
                {depots.length > 0 && (
                  <TableCell data-label="Kho">
                    <select
                      aria-label={`Kho của xe ${v.plate_number}`}
                      className="border-input bg-background h-9 rounded-md border px-2 text-sm"
                      value={v.depot_id ?? ""}
                      onChange={(e) =>
                        depotMutation.mutate({ vehicleId: v.vehicle_id, depotId: Number(e.target.value) || null })
                      }
                    >
                      <option value="">Kho nào cũng được</option>
                      {depots.map((d) => (
                        <option key={d.depot_id} value={d.depot_id}>
                          {d.name}
                        </option>
                      ))}
                    </select>
                  </TableCell>
                )}
                <TableCell data-label="Shipper">
                  <AssignCell vehicle={v} shippers={shippers} onChanged={invalidate} />
                </TableCell>
                <TableCell className="text-right">
                  <Button
                    size="sm"
                    variant="destructive"
                    disabled={v.assigned_shipper_id != null || deleteMutation.isPending}
                    title={v.assigned_shipper_id != null ? "Gỡ gán trước khi xoá" : undefined}
                    onClick={() => deleteMutation.mutate(v.vehicle_id)}
                  >
                    <Trash2 className="size-4" /> Xoá
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      <DepotsAndRates typeLabels={TYPE_LABEL} />
    </div>
  );
}
