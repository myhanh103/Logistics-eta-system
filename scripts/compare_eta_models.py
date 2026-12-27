"""So sánh các thuật toán cho hệ số kẹt xe (ETA = OSRM x hệ số) trên đúng dữ liệu huấn luyện của nhóm.
Chạy từ gốc repo: python scripts/compare_eta_models.py  (không sửa dữ liệu/mô hình gốc; cần pandas, scikit-learn).
In MAE (phút) theo chia thời gian của nhóm và leave-one-route-out, cùng kiểm tra khoảng tin cậy.
"""
import sys, warnings, json
warnings.filterwarnings("ignore")
from pathlib import Path as _P
R = sys.argv[1] if len(sys.argv) > 1 else str(_P(__file__).resolve().parents[1]); sys.path.insert(0, R)
import numpy as np, pandas as pd
from pathlib import Path
import eta_model.training.train_route_eta_model as T
from eta_model.inference.eta_features import build_feature_frame, FEATURES
from sklearn.ensemble import RandomForestRegressor, ExtraTreesRegressor, HistGradientBoostingRegressor, GradientBoostingRegressor
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
import os; os.chdir(R)
paths = [Path("data/trips_history.csv"), Path("data/tomtom_trips.csv"), Path("data/tomtom_live.csv")]
df = pd.concat([T.load_trips(p) for p in paths], ignore_index=True)
if (df["trip_id"] != "").all(): df = df.drop_duplicates(subset=["trip_id"], keep="last").reset_index(drop=True)
else: df = df.drop_duplicates(subset=["route_id","departure","source"], keep="last").reset_index(drop=True)
print("sources", df["source"].value_counts().to_dict(), "TRAIN_ONLY", T.TRAIN_ONLY_SOURCES)
df = T.attach_reference(df, use_network=False)
df = df[df["ref_time_min"] > 0].reset_index(drop=True)
print("rows", len(df), df["route_id"].nunique(), "routes;", df["ref_source"].value_counts().to_dict())
print(df.groupby("data_source" if "data_source" in df else "ref_source").size().to_dict())
X = build_feature_frame(df["departure"], df["distance_km"], df["ref_time_min"])[FEATURES]
y = (df["actual_travel_time"]/df["ref_time_min"]).to_numpy(); ref = df["ref_time_min"].to_numpy(); act = df["actual_travel_time"].to_numpy()
print("ratio quantiles", np.round(np.quantile(y,[0,.05,.5,.95,1]),2))
models = {
 "RF (hien tai)": lambda: RandomForestRegressor(n_estimators=300,min_samples_leaf=3,random_state=42,n_jobs=-1),
 "ExtraTrees": lambda: ExtraTreesRegressor(n_estimators=300,min_samples_leaf=3,random_state=42,n_jobs=-1),
 "HistGB": lambda: HistGradientBoostingRegressor(max_depth=4,learning_rate=0.05,max_iter=250,min_samples_leaf=10,random_state=42),
 "GBM": lambda: GradientBoostingRegressor(n_estimators=200,max_depth=3,learning_rate=0.05,subsample=0.8,random_state=42),
 "MLP (deep, 2x32)": lambda: make_pipeline(StandardScaler(),MLPRegressor(hidden_layer_sizes=(32,32),max_iter=2000,early_stopping=True,random_state=42)),
 "Ridge": lambda: make_pipeline(StandardScaler(),Ridge(1.0)),
}

train_df, test_df = T.split_by_time(df)
df = pd.concat([train_df, test_df]).reset_index(drop=True)
Xa = build_feature_frame(df["departure"], df["distance_km"], df["ref_time_min"])[FEATURES]
ya=(df["actual_travel_time"]/df["ref_time_min"]).to_numpy(); refa=df["ref_time_min"].to_numpy(); acta=df["actual_travel_time"].to_numpy()
tr=np.arange(len(train_df)); te=np.arange(len(train_df),len(df))
evalmask=~df["source"].isin(T.TRAIN_ONLY_SOURCES).to_numpy()
te=te[evalmask[te]]
routes=df["route_id"].to_numpy(); print("routes", sorted(set(routes)), "test n", len(te))
out={}
def run(name, mk):
    m=mk().fit(Xa.iloc[tr], ya[tr]); p=np.clip(m.predict(Xa.iloc[te]),0.5,8)
    mt=np.abs(p*refa[te]-acta[te]).mean(); errs=[]
    for r in sorted(set(routes)):
        trn=routes!=r; tst=(routes==r)&evalmask
        if tst.sum()==0: continue
        mm=mk().fit(Xa[trn], ya[trn]); pp=np.clip(mm.predict(Xa[tst]),0.5,8); errs.append(np.abs(pp*refa[tst]-acta[tst]).mean())
    out[name]=(round(float(mt),2), [round(float(e),2) for e in errs])
for k,mk in models.items(): run(k,mk)
class Const:
    def fit(self,X,y): self.c=np.median(y); return self
    def predict(self,X): return np.full(len(X),self.c)
run("Hang so (ratio trung vi)", Const)
print("\nMAE phut: (time-split | LORO tung tuyen)")
for k,v in out.items(): print(f"{k:28s}", v)

# ---- Do bat dinh: khoang tin cay (conformal) cho ETA ----
print("\n=== Khoang tin cay ETA ===")
n=len(tr); cal=tr[int(n*0.75):]; fit=tr[:int(n*0.75)]
m=RandomForestRegressor(n_estimators=300,min_samples_leaf=3,random_state=42,n_jobs=-1).fit(Xa.iloc[fit],ya[fit])
def pred(idx): return np.clip(m.predict(Xa.iloc[idx]),0.5,8)*refa[idx]
pc=pred(cal); rel=(acta[cal]-pc)/pc          # sai so tuong doi co dau
pt=pred(te); ea=(acta[te]-pt)
mae=np.abs(ea).mean()
for cov in (0.8,0.9):
    lo,hi=np.quantile(rel,[(1-cov)/2,1-(1-cov)/2])
    inside=((acta[te]>=pt*(1+lo))&(acta[te]<=pt*(1+hi))).mean()
    print(f"conformal {int(cov*100)}%: ty le thuc te nam trong khoang = {inside:.3f} (muc tieu {cov}); sai so tuong doi [{lo:.2f},{hi:.2f}]")
    k=np.quantile(np.abs(acta[cal]-pc),cov); ins=(np.abs(ea)<=k).mean()
    print(f"  khoang +-hang so {k:.1f} phut (phan vi cua |sai so|): coverage {ins:.3f}")
print("MAE model tren calib/test:", round(np.abs(acta[cal]-pc).mean(),2), round(mae,2))
# xac suat tre voi deadline phan thuc: deadline = actual + k
rng=np.random.default_rng(0)
for k in (-3,-1,1,3,5):
    d=acta[te]+k                       # ETA thuc 'thua' deadline neu k<0 -> tre
    late=(acta[te]>d)                  # luon False voi k>=0
print("(danh gia canh bao tre chi lam duoc tren GPS replay, xem eval_delay_warning.py)")
print("rel err stats cal:", np.round(np.quantile(rel,[.05,.25,.5,.75,.95]),3))
print("test err/pred by ratio bucket:")
b=pd.cut(pt, [0,5,10,20,40,200]); print(pd.DataFrame({"b":b,"abs":np.abs(ea),"rel":np.abs(ea)/pt}).groupby("b",observed=True).agg(n=("abs","size"),mae=("abs","mean"),rel=("rel","mean")).round(3))

print("\n=== Hieu chuan theo thoi gian (rolling-origin) ===")
mk=models["RF (hien tai)"]
# residual ngoai-mau: chia train thanh 6 khoi theo thoi gian; du doan khoi k bang model huan luyen tren khoi <k
blocks=np.array_split(tr,6); rel_oot=[]
for k in range(2,6):
    fi=np.concatenate(blocks[:k]); mm=mk().fit(Xa.iloc[fi],ya[fi]); idx=blocks[k]
    idx=idx[evalmask[idx]] if evalmask[idx].any() else idx
    p=np.clip(mm.predict(Xa.iloc[idx]),0.5,8)*refa[idx]; rel_oot+=list((acta[idx]-p)/p)
rel_oot=np.array(rel_oot); print("n residual OOT", len(rel_oot))
mf=mk().fit(Xa.iloc[tr],ya[tr]); pt=np.clip(mf.predict(Xa.iloc[te]),0.5,8)*refa[te]; 
for cov in (0.8,0.9,0.95):
    lo,hi=np.quantile(rel_oot,[(1-cov)/2,1-(1-cov)/2])
    ins=((acta[te]>=pt*(1+lo))&(acta[te]<=pt*(1+hi))).mean()
    print(f"{int(cov*100)}%: coverage test = {ins:.3f}; khoang tuong doi [{lo:+.2f},{hi:+.2f}]")
hi90=np.quantile(rel_oot,0.9); print("q90 sai so tuong doi (ETA thuc te vuot ETA tối đa):", round(hi90,3))
# xac suat 'se tre' voi deadline: P(actual > deadline) bang phan phoi kinh nghiem
def p_late(eta, slack_min):
    # slack = deadline - now - eta (phut). Tre neu sai so > slack
    return float((rel_oot*eta > slack_min).mean())
errs=[];
for s in (-2,0,2,5,10): print("eta=15, slack",s,"-> P(tre)=",round(p_late(15,s),3))
