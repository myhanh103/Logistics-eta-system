import React, { useEffect, useState } from "react";
import { getTrafficSummary } from "../services/trafficApi";
// Giá trị khớp với data/traffic_observations.csv mà API /traffic/summary đọc
const ROUTE_OPTIONS=["R1","R2","R3"];
const TIME_SLOT_OPTIONS=[["sang_som","Sáng sớm"],["cao_diem_sang","Cao điểm sáng"],["trua","Trưa"],["cao_diem_chieu","Cao điểm chiều"],["toi","Tối"],["dem","Đêm"]];
export default function TrafficDashboard(){
 const [result,setResult]=useState(null),[loading,setLoading]=useState(true),[error,setError]=useState(""),[route,setRoute]=useState(""),[slot,setSlot]=useState("");
 async function load(){setLoading(true);setError("");try{setResult(await getTrafficSummary({route_id:route,time_slot:slot}));}catch(e){setError(e.message);}finally{setLoading(false);}}
 useEffect(()=>{load();},[]);
 const rows=result?.data||[]; const max=Math.max(1,...rows.map(x=>x.max_speed_kmh||0));
 return <section className="feature-page"><div className="feature-heading"><div><p className="eyebrow">WEEK 3 · DATA INSIGHTS</p><h1>Traffic Dashboard</h1><p>Tổng hợp tốc độ giao thông theo tuyến, đoạn đường và khung giờ.</p></div><button className="feature-button" onClick={load}>Làm mới</button></div>
 <div className="feature-filters"><label>Mã tuyến<select value={route} onChange={e=>setRoute(e.target.value)}><option value="">Tất cả tuyến</option>{ROUTE_OPTIONS.map(r=><option key={r} value={r}>{r}</option>)}</select></label><label>Khung giờ<select value={slot} onChange={e=>setSlot(e.target.value)}><option value="">Tất cả khung giờ</option>{TIME_SLOT_OPTIONS.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label><button className="feature-button" onClick={load}>Áp dụng lọc</button></div>
 {loading?<p>Đang tải dữ liệu giao thông…</p>:error?<p className="feature-error">{error}</p>:<><div className="feature-kpis"><article><span>Số bản ghi tổng hợp</span><strong>{result?.total_records??0}</strong></article><article><span>Nguồn dữ liệu</span><strong className="kpi-small">{result?.source||"—"}</strong></article><article><span>Số đoạn đường</span><strong>{rows.length}</strong></article></div><p className="feature-note">{result?.selection_reason}</p><div className="feature-table-wrap"><table className="feature-table"><thead><tr><th>Đoạn đường</th><th>Tuyến</th><th>Khung giờ</th><th>Tốc độ TB</th><th>Min–Max</th><th>Số quan sát</th></tr></thead><tbody>{rows.map((r,i)=><tr key={`${r.segment_id}-${r.time_slot}-${i}`}><td>{r.segment_name||r.segment_id||"—"}</td><td>{r.route_id}</td><td>{r.time_slot||"—"}</td><td><strong>{r.avg_speed_kmh} km/h</strong><div className="speed-track"><i style={{width:`${Math.min(100,r.avg_speed_kmh/max*100)}%`}}/></div></td><td>{r.min_speed_kmh}–{r.max_speed_kmh}</td><td>{r.observation_count}</td></tr>)}</tbody></table>{rows.length===0&&<p className="feature-empty">Không có dữ liệu phù hợp bộ lọc.</p>}</div></>}
 </section>;
}
