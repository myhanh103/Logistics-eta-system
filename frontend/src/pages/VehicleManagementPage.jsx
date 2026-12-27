import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2, Link2Off, Plus, RefreshCw, Trash2, Truck } from "lucide-react";

import { listShippers } from "@/services/shipperManagementApi";
import {
  assignVehicle,
  createVehicle,
  deleteVehicle,
  listVehicles,
  unassignVehicle,
  updateVehicle,
} from "@/services/vehiclesApi";
import { EmptyState, ErrorAlert, Field, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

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
    <div className="bg-muted/40 flex flex-col gap-3 rounded-lg border p-4 sm:flex-row sm:items-end">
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

  if (vehicle.assigned_shipper_id) {
    const shipper = shippers.find((s) => s.shipper_id === vehicle.assigned_shipper_id);
    return (
      <div className="flex items-center gap-2">
        <Badge variant="secondary">{shipper?.full_name || `Shipper #${vehicle.assigned_shipper_id}`}</Badge>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => unassignMutation.mutate()}>
          <Link2Off className="size-4" /> Gỡ gán
        </Button>
      </div>
    );
  }
  return (
    <Select disabled={busy || vehicle.status !== "ACTIVE"} onValueChange={(id) => assignMutation.mutate(Number(id))}>
      <SelectTrigger className="w-[180px]">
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

  const error = queryError?.message || statusMutation.error?.message || deleteMutation.error?.message || "";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quản trị đội xe"
        title="Quản lý phương tiện"
        description="Thêm xe, cập nhật tình trạng bảo trì và gán/gỡ xe cho shipper."
        actions={
          <Button variant="outline" onClick={() => refetch()} disabled={loading}>
            <RefreshCw className={loading ? "animate-spin" : ""} /> Làm mới
          </Button>
        }
      />

      <NewVehicleForm onCreated={invalidate} />

      <ErrorAlert title="Có lỗi xảy ra">{error}</ErrorAlert>

      {!loading && vehicles.length === 0 && !error && (
        <EmptyState icon={Truck}>Chưa có xe nào trong đội xe.</EmptyState>
      )}

      {vehicles.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Biển số</TableHead>
              <TableHead>Loại xe</TableHead>
              <TableHead>Tải trọng</TableHead>
              <TableHead>Trạng thái</TableHead>
              <TableHead>Gán cho shipper</TableHead>
              <TableHead className="text-right">Thao tác</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {vehicles.map((v) => (
              <TableRow key={v.vehicle_id}>
                <TableCell className="font-mono font-medium">{v.plate_number}</TableCell>
                <TableCell>{TYPE_LABEL[v.vehicle_type] || v.vehicle_type}</TableCell>
                <TableCell>{v.capacity_kg != null ? `${v.capacity_kg} kg` : "—"}</TableCell>
                <TableCell>
                  <Select
                    value={v.status}
                    onValueChange={(status) => statusMutation.mutate({ vehicleId: v.vehicle_id, status })}
                  >
                    <SelectTrigger className="w-[150px]">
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
                <TableCell>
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
    </div>
  );
}
