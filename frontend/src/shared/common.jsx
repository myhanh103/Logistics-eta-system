import { AlertCircle, CheckCircle2 } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/shared/ui/alert";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/shared/ui/card";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";
import { cn } from "./utils";

export function PageHeader({ eyebrow, title, description, actions }) {
  return (
    <div className="flex flex-col gap-4 border-b pb-5 sm:flex-row sm:items-end sm:justify-between">
      <div className="space-y-1.5">
        {eyebrow && (
          <Badge
            variant="secondary"
            className="text-primary bg-primary/10 border-primary/15 font-mono text-[11px] font-medium tracking-wider uppercase"
          >
            {eyebrow}
          </Badge>
        )}
        <h1 className="text-2xl font-bold tracking-tight sm:text-[28px]">{title}</h1>
        {description && <p className="text-muted-foreground max-w-2xl text-sm sm:text-[15px]">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function StatCard({ label, value, hint, icon: Icon, valueClassName, tone = "default", className }) {
  const iconTone = {
    default: "bg-primary/10 text-primary",
    success: "bg-success/12 text-success",
    warning: "bg-warning/15 text-warning",
    destructive: "bg-destructive/12 text-destructive",
  }[tone];

  return (
    <Card className={cn("gap-2 py-4 shadow-xs transition-shadow hover:shadow-sm", className)}>
      <CardHeader className="px-5">
        <CardDescription className="flex items-center justify-between gap-2 text-xs font-medium tracking-wide uppercase">
          <span>{label}</span>
          {Icon && (
            <span className={cn("flex size-7 items-center justify-center rounded-lg", iconTone)}>
              <Icon className="size-3.5" />
            </span>
          )}
        </CardDescription>
        <CardTitle className={cn("mt-1 text-2xl font-bold tracking-tight tabular-nums", valueClassName)}>
          {value}
        </CardTitle>
      </CardHeader>
      {hint && <CardContent className="text-muted-foreground px-5 text-xs">{hint}</CardContent>}
    </Card>
  );
}

export function Field({ id, label, hint, className, ...inputProps }) {
  return (
    <div className={cn("grid gap-1.5", className)}>
      <Label htmlFor={id} className="text-xs font-medium">
        {label}
      </Label>
      <Input id={id} {...inputProps} />
      {hint && <p className="text-muted-foreground text-xs">{hint}</p>}
    </div>
  );
}

export function ErrorAlert({ title = "Có lỗi xảy ra", children, onRetry }) {
  if (!children) return null;
  return (
    <Alert variant="destructive">
      <AlertCircle />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        {children}
        {onRetry && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="text-foreground mt-2 w-fit"
            onClick={() => onRetry()}
          >
            Thử lại
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

export function SuccessAlert({ title, children }) {
  if (!children) return null;
  return (
    <Alert variant="success">
      <CheckCircle2 />
      {title && <AlertTitle>{title}</AlertTitle>}
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}

export function EmptyState({ icon: Icon, children }) {
  return (
    <div className="bg-logistics-grid text-muted-foreground flex flex-col items-center justify-center gap-2.5 rounded-xl border border-dashed px-6 py-12 text-center text-sm">
      {Icon && (
        <div className="bg-background flex size-11 items-center justify-center rounded-full border shadow-xs">
          <Icon className="text-muted-foreground size-5" />
        </div>
      )}
      <p className="max-w-sm">{children}</p>
    </div>
  );
}

export function MapFrame({ className, children }) {
  return (
    <div className={cn("bg-muted relative h-[380px] overflow-hidden rounded-xl border shadow-xs", className)}>
      {children}
    </div>
  );
}

export function MapInfoBar({ items, className }) {
  return (
    <div
      className={cn(
        "bg-foreground/85 text-background pointer-events-none absolute inset-x-3 bottom-16 z-[400] flex flex-wrap gap-x-5 gap-y-2 rounded-lg px-4 py-2.5 shadow-lg backdrop-blur",
        className,
      )}
    >
      {items.map((it) => (
        <div key={it.label} className="flex items-center gap-2">
          {it.icon && <it.icon className="size-4 opacity-75" />}
          <div className="leading-tight">
            <p className="text-[10px] opacity-70">{it.label}</p>
            <p className="text-sm font-semibold">{it.value}</p>
          </div>
        </div>
      ))}
    </div>
  );
}
