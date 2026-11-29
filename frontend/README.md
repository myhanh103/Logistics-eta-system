# Frontend - Logistics ETA

React 19 + Vite, giao diện dùng [shadcn/ui](https://ui.shadcn.com) (Tailwind CSS v4 + Radix UI), bản đồ dùng Leaflet.

## Chạy

```bash
npm install
npm run dev          # http://localhost:5173
```

Backend mặc định ở `http://127.0.0.1:8000/api/v1`. Đổi bằng file `.env` (xem `.env.example`).

## Cấu trúc

```
src/
├── main.jsx                 # Khung ứng dụng + thanh tab 4 trang
├── index.css                # Tailwind + biến màu theme shadcn
├── Week2RoutePlanner.jsx    # So sánh tuyến (3 bước)
├── pages/                   # Giao thông, Giao nhiều điểm, Theo dõi chuyến
├── components/
│   ├── ui/                  # Component shadcn/ui (button, card, badge, select, table, tabs...)
│   ├── common.jsx           # Khối dùng chung: PageHeader, StatCard, Field, ErrorAlert, MapFrame...
│   └── *Map.jsx             # Bản đồ Leaflet
├── lib/                     # cn() và sửa icon marker Leaflet
└── services/                # Gọi API backend
```

## Thêm component shadcn

`components.json` đã cấu hình sẵn (JavaScript, style new-york, alias `@/`):

```bash
npx shadcn@latest add dialog
```

Component mới nằm ở `src/components/ui/`, import bằng `@/components/ui/<tên>`.

## Quy ước

- Dùng class Tailwind và component trong `components/ui`, không viết thêm file CSS riêng.
- Màu theo biến theme (`bg-primary`, `text-muted-foreground`, `text-success`...) để giữ thống nhất.
