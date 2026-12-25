import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";

import { openExtPage } from "@/features/accounts/authService";
import { ErrorAlert } from "@/shared/common";
import { Button } from "@/shared/ui/button";

export default function ExtRedirect({ file, onLogout }) {
  const [error, setError] = useState("");
  useEffect(() => {
    openExtPage(file).catch((e) => setError(e.message));
  }, [file]);
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center gap-4 p-6 text-center">
      {error ? (
        <>
          <ErrorAlert title="Chưa mở được trang của bạn">{error}</ErrorAlert>
          <div className="flex gap-2">
            <Button onClick={() => window.location.reload()}>Thử lại</Button>
            <Button variant="outline" onClick={onLogout}>
              Đăng xuất
            </Button>
          </div>
        </>
      ) : (
        <p className="text-muted-foreground flex items-center gap-2 text-sm">
          <Loader2 className="size-4 animate-spin" /> Đang mở trang của bạn…
        </p>
      )}
    </main>
  );
}
