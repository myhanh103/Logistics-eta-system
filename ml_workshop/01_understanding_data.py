import pandas as pd

# 1. Doc du lieu
df = pd.read_csv(
    "data/trips_history_13_routes.csv",
    low_memory=False
)

# 2. Xem 5 dong dau tien
print("\n===== 5 DONG DU LIEU DAU TIEN =====")
print(df.head())

# 3. Kich thuoc du lieu
print("\n===== KICH THUOC DU LIEU =====")
print("So dong:", df.shape[0])
print("So cot:", df.shape[1])

# 4. Danh sach cac cot
print("\n===== DANH SACH CAC COT =====")
print(df.columns.tolist())

# 5. Kieu du lieu
print("\n===== KIEU DU LIEU =====")
print(df.dtypes)

# 6. Thong tin tuyen duong
print("\n===== THONG TIN TUYEN DUONG =====")
print("So tuyen:", df["route_id"].nunique())
print(df["route_id"].value_counts())

# 7. Nguon du lieu
print("\n===== NGUON DU LIEU =====")
print(df["data_source"].value_counts(dropna=False))

# 8. Loai nhan du lieu
print("\n===== LOAI NHAN DU LIEU =====")
print(df["label_type"].value_counts(dropna=False))

# 9. Khoang thoi gian thu thap
print("\n===== KHOANG THOI GIAN THU THAP =====")
dates = pd.to_datetime(df["date"], errors="coerce")
print("Tu ngay:", dates.min())
print("Den ngay:", dates.max())

# 10. Khao sat tat ca file CSV trong thu muc data

from pathlib import Path

print("\n===== KHAO SAT TAT CA FILE CSV =====")

for file in Path("data").rglob("*.csv"):
    try:
        temp = pd.read_csv(file, low_memory=False)

        print("\nFile:", file)
        print("So dong:", temp.shape[0])
        print("So cot:", temp.shape[1])

        if "route_id" in temp.columns:
            print("So tuyen:", temp["route_id"].nunique())

        if "label_type" in temp.columns:
            print("Loai nhan:")
            print(temp["label_type"].value_counts())

    except Exception as e:
        print("Loi doc file:", e)