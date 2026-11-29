// Các khối giao diện dùng chung cho mọi trang, dựng từ component shadcn/ui.
import React from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

// Tiêu đề trang: nhãn tuần, tên trang, mô tả và nút hành động bên phải
export function PageHeader({ eyebrow, title, description, actions }) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="space-y-1.5">
        {eyebrow && (
          <Badge variant="secondary" className="font-mono text-[11px] tracking-wide uppercase">
            {eyebrow}
          </Badge>
        )}
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h1>
        {description && <p className="text-muted-foreground text-sm sm:text-base">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 gap-2">{actions}</div>}
    </div>
  );
}

// Ô số liệu (KPI)
export function StatCard({ label, value, hint, icon: Icon, valueClassName }) {
  return (
    <Card className="gap-2 py-5">
      <CardHeader className="px-5">
        <CardDescription className="flex items-center justify-between gap-2">
          {label}
          {Icon && <Icon className="text-muted-foreground size-4" />}
        </CardDescription>
        <CardTitle className={cn("text-2xl font-semibold tabular-nums", valueClassName)}>{value}</CardTitle>
      </CardHeader>
      {hint && <CardContent className="text-muted-foreground px-5 text-xs">{hint}</CardContent>}
    </Card>
  );
}

// Ô nhập có nhãn
export function Field({ id, label, hint, className, ...inputProps }) {
  return (
    <div className={cn("grid gap-2", className)}>
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} {...inputProps} />
      {hint && <p className="text-muted-foreground text-xs">{hint}</p>}
    </div>
  );
}

export function ErrorAlert({ title = "Có lỗi xảy ra", children }) {
  if (!children) return null;
  return (
    <Alert variant="destructive">
      <AlertCircle />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}

export function SuccessAlert({ children }) {
  if (!children) return null;
  return (
    <Alert variant="success">
      <CheckCircle2 />
      <AlertTitle>{children}</AlertTitle>
    </Alert>
  );
}

export function EmptyState({ icon: Icon, children }) {
  return (
    <div className="text-muted-foreground flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed px-6 py-10 text-center text-sm">
      {Icon && <Icon className="size-6" />}
      {children}
    </div>
  );
}

// Khung chứa bản đồ Leaflet với chiều cao cố định
export function MapFrame({ className, children }) {
  return (
    <div className={cn("bg-muted relative h-[360px] overflow-hidden rounded-lg border", className)}>{children}</div>
  );
}
