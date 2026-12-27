// Server Cache (xem sơ đồ kiến trúc state) — mọi dữ liệu lấy từ backend API đi qua
// React Query thay vì fetch() + useState thủ công: tự cache theo queryKey, dedupe
// request trùng, tự refetch khi quay lại tab/mạng, có trạng thái loading/error chuẩn.
import { QueryClient } from "@tanstack/react-query";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Dữ liệu vận hành (ETA, giao thông, GPS...) đổi liên tục nhưng không cần
      // realtime-tới-mili-giây: cache 30s là đủ để không gọi lại API dư thừa khi
      // người dùng chuyển qua lại giữa các trang.
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});
