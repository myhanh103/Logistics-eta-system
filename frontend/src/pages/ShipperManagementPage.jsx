import { Fragment, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Package, RefreshCw, Save, Truck, Unlock, Users, X } from "lucide-react";

import {
  getShipperWorkload,
  lockShipper,
  listShippers,
  unlockShipper,
  updateShipper,
} from "@/services/shipperManagementApi";
import { EmptyState, ErrorAlert, Field, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const ROUTE_STATUS_LABEL = {
  PLANNED: "Đã lên kế hoạch",
  IN_PROGRESS: "Đang chạy",
  COMPLETED: "Hoàn thành",
  CANCELLED: "Đã huỷ",
};

function WorkloadCell({ shipperId }) {
  // Chỉ tải khối lượng công việc khi dòng được mở rộng (không gọi API cho mọi shipper cùng lúc).
  const { data, isFetching } = useQuery({
    queryKey: ["shipper-workload", shipperId],
    queryFn: () => getShipperWorkload(shipperId),
  });
  if (isFetching && !data) return <span className="text-muted-foreground text-xs">Đang tải…</span>;
  if (!data) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      {data.current_route ? (
        <Badge variant="secondary">Đang chạy tuyến #{data.current_route.route_id}</Badge>
      ) : (
        <Badge variant="outline">Không có tuyến đang chạy</Badge>
      )}
      {Object.entries(data.route_counts).map(([status, n]) => (
        <Badge key={status} variant="outline" className="font-normal">
          {ROUTE_STATUS_LABEL[status] || status}: {n}
        </Badge>
      ))}
    </div>
  );
}

function EditForm({ shipper, onCancel, onSaved }) {
  const [fullName, setFullName] = useState(shipper.full_name);
  const [phone, setPhone] = useState(shipper.phone || "");
  const [vehicleId, setVehicleId] = useState(shipper.shipper?.vehicle_id || "");

  const saveMutation = useMutation({
    mutationFn: () =>
      updateShipper(shipper.shipper.shipper_id, { full_name: fullName, phone: phone || null, vehicle_id: vehicleId }),
    onSuccess: onSaved,
  });

  return (
    <div className="bg-muted/40 flex flex-col gap-3 rounded-lg border p-3 sm:flex-row sm:items-end">
      <Field
        id={`name-${shipper.user_id}`}
        label="Họ tên"
        value={fullName}
        onChange={(e) => setFullName(e.target.value)}
      />
      <Field id={`phone-${shipper.user_id}`} label="SĐT" value={phone} onChange={(e) => setPhone(e.target.value)} />
      <Field
        id={`vehicle-${shipper.user_id}`}
        label="Mã xe tự khai"
        value={vehicleId}
        onChange={(e) => setVehicleId(e.target.value)}
      />
      <div className="flex gap-2">
        <Button size="sm" disabled={saveMutation.isPending} onClick={() => saveMutation.mutate()}>
          <Save className="size-4" /> Lưu
        </Button>
        <Button size="sm" variant="outline" onClick={onCancel}>
          <X className="size-4" /> Huỷ
        </Button>
      </div>
      {saveMutation.error && <p className="text-destructive text-xs">{saveMutation.error.message}</p>}
    </div>
  );
}

export default function ShipperManagementPage() {
  const queryClient = useQueryClient();
  const [includeLocked, setIncludeLocked] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [expandedId, setExpandedId] = useState(null);

  const {
    data: shippers = [],
    isFetching: loading,
    error: queryError,
    refetch,
  } = useQuery({
    queryKey: ["shippers-management", includeLocked],
    queryFn: () => listShippers(includeLocked),
  });

  const lockMutation = useMutation({
    mutationFn: (id) => lockShipper(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["shippers-management"] }),
  });
  const unlockMutation = useMutation({
    mutationFn: (id) => unlockShipper(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["shippers-management"] }),
  });

  const error = queryError?.message || lockMutation.error?.message || unlockMutation.error?.message || "";
  const busyId = lockMutation.variables ?? unlockMutation.variables;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quản trị tài khoản"
        title="Quản lý shipper"
        description="Sửa hồ sơ, khoá/mở khoá tài khoản shipper đang hoạt động và xem tuyến đang phụ trách."
        actions={
          <>
            <Button variant={includeLocked ? "default" : "outline"} onClick={() => setIncludeLocked((v) => !v)}>
              <Users className="size-4" /> {includeLocked ? "Đang hiện cả tài khoản bị khoá" : "Chỉ đang hoạt động"}
            </Button>
            <Button variant="outline" onClick={() => refetch()} disabled={loading}>
              <RefreshCw className={loading ? "animate-spin" : ""} /> Làm mới
            </Button>
          </>
        }
      />

      <ErrorAlert title="Có lỗi xảy ra">{error}</ErrorAlert>

      {!loading && shippers.length === 0 && !error && <EmptyState icon={Truck}>Không có shipper nào.</EmptyState>}

      {shippers.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Shipper</TableHead>
              <TableHead>SĐT</TableHead>
              <TableHead>Mã xe tự khai</TableHead>
              <TableHead>Trạng thái</TableHead>
              <TableHead className="text-right">Thao tác</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shippers.map((s) => {
              const isEditing = editingId === s.shipper_id;
              const isExpanded = expandedId === s.shipper_id;
              const isBusy = busyId === s.shipper_id && (lockMutation.isPending || unlockMutation.isPending);
              return (
                <Fragment key={s.shipper_id}>
                  <TableRow>
                    <TableCell className="font-medium">
                      <button
                        className="hover:text-primary flex items-center gap-1.5 text-left"
                        onClick={() => setExpandedId(isExpanded ? null : s.shipper_id)}
                      >
                        <Package className="text-muted-foreground size-3.5" /> {s.full_name}
                      </button>
                    </TableCell>
                    <TableCell>{s.phone || "—"}</TableCell>
                    <TableCell className="font-mono text-xs">{s.vehicle_id}</TableCell>
                    <TableCell>
                      <Badge variant={s.is_active ? "secondary" : "destructive"}>
                        {s.is_active ? s.status : "Đã khoá"}
                      </Badge>
                    </TableCell>
                    <TableCell className="space-x-2 text-right">
                      <Button size="sm" variant="outline" onClick={() => setEditingId(isEditing ? null : s.shipper_id)}>
                        Sửa
                      </Button>
                      {s.is_active ? (
                        <Button
                          size="sm"
                          variant="destructive"
                          disabled={isBusy}
                          onClick={() => lockMutation.mutate(s.shipper_id)}
                        >
                          <Lock className="size-4" /> Khoá
                        </Button>
                      ) : (
                        <Button size="sm" disabled={isBusy} onClick={() => unlockMutation.mutate(s.shipper_id)}>
                          <Unlock className="size-4" /> Mở khoá
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                  {isEditing && (
                    <TableRow>
                      <TableCell colSpan={5}>
                        <EditForm
                          shipper={{ user_id: s.shipper_id, full_name: s.full_name, phone: s.phone, shipper: s }}
                          onCancel={() => setEditingId(null)}
                          onSaved={() => {
                            setEditingId(null);
                            queryClient.invalidateQueries({ queryKey: ["shippers-management"] });
                          }}
                        />
                      </TableCell>
                    </TableRow>
                  )}
                  {isExpanded && (
                    <TableRow>
                      <TableCell colSpan={5}>
                        <WorkloadCell shipperId={s.shipper_id} />
                      </TableCell>
                    </TableRow>
                  )}
                </Fragment>
              );
            })}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
