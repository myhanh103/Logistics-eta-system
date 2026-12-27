import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const dirname = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(dirname, "./src"),
    },
  },
  build: {
    // Các trang (trừ AuthPage) được tải theo nhu cầu qua React.lazy (code-splitting theo route).
    // Chunk bản đồ (maplibre-gl + OpenGisMap) vẫn lớn hơn mặc định 500kB nhưng chỉ tải khi người
    // dùng thực sự mở trang có bản đồ, không chặn lần tải trang đầu tiên -> nới ngưỡng cảnh báo.
    chunkSizeWarningLimit: 1200,
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.js"],
    css: true,
  },
});
