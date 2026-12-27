import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2, RefreshCw, Truck, UserCheck, X } from "lucide-react";

import { approveShipper, listPendingShippers, rejectShipper } from "@/services/shipperApprovalApi";
import { EmptyState, ErrorAlert, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export default function ShipperApprovalPage() {
  const queryClient = useQueryClient();

  // Server Cache: danh sách shipper tự đăng ký đang chờ duyệt.
  const {
    data: pending = [],
    isFetching: loading,
    error: queryError,
    refetch,
  } = useQuery({
    queryKey: ["shippers-pending"],
    queryFn: listPendingShippers,
  });
  const error = queryError?.message || "";

  // Duyệt/từ chối đều là thao tác do người dùng bấm -> useMutation, và làm mới danh sách sau khi xong.
  const approveMutation = useMutation({
    mutationFn: approveShipper,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["shippers-pending"] }),
  });
  const rejectMutation = useMutation({
    mutationFn: rejectShipper,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["shippers-pending"] }),
  });

  const busyId = approveMutation.variables ?? rejectMutation.variables;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quản trị tài khoản"
        title="Duyệt shipper tự đăng ký"
        description="Shipper tự đăng ký bị khoá (chưa đăng nhập được) cho tới khi nhân viên điều phối duyệt ở đây."
        actions={
          <Button variant="outline" onClick={() => refetch()} disabled={loading}>
            <RefreshCw className={loading ? "animate-spin" : ""} />
            Làm mới
          </Button>
        }
      />

      <ErrorAlert title="Không tải được danh sách">{error}</ErrorAlert>
      <ErrorAlert title="Thao tác thất bại">
        {approveMutation.error?.message || rejectMutation.error?.message || ""}
      </ErrorAlert>

      {!loading && pending.length === 0 && !error && (
        <EmptyState icon={UserCheck}>Không có shipper nào đang chờ duyệt.</EmptyState>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {pending.map((u) => {
          const isBusy = busyId === u.shipper?.shipper_id && (approveMutation.isPending || rejectMutation.isPending);
          return (
            <Card key={u.user_id} className="shadow-xs">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Truck className="text-primary size-4" /> {u.full_name}
                </CardTitle>
                <CardDescription>
                  @{u.username} {u.phone ? `· ${u.phone}` : ""}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <Badge variant="secondary" className="font-mono text-xs">
                  Mã xe: {u.shipper?.vehicle_id}
                </Badge>
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    className="flex-1"
                    disabled={isBusy}
                    onClick={() => approveMutation.mutate(u.shipper.shipper_id)}
                  >
                    {isBusy && approveMutation.isPending ? (
                      <Loader2 className="animate-spin" />
                    ) : (
                      <Check className="size-4" />
                    )}
                    Duyệt
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="flex-1"
                    disabled={isBusy}
                    onClick={() => rejectMutation.mutate(u.shipper.shipper_id)}
                  >
                    {isBusy && rejectMutation.isPending ? (
                      <Loader2 className="animate-spin" />
                    ) : (
                      <X className="size-4" />
                    )}
                    Từ chối
                  </Button>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
