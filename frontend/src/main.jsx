import React,{useState} from "react";
import {createRoot} from "react-dom/client";
import Week2RoutePlanner from "./Week2RoutePlanner";
import TrafficDashboard from "./pages/TrafficDashboard";
import MultiStopPage from "./pages/MultiStopPage";
import LiveTrackingPage from "./pages/LiveTrackingPage";
import "./style.css";
import "./features.css";

function App(){
 const [page,setPage]=useState("routes");
 const tabs=[{id:"routes",label:"Route Comparison"},{id:"traffic",label:"Traffic Dashboard"},{id:"multistop",label:"Multi-stop"},{id:"tracking",label:"Live Tracking"}];
 return <div className="integrated-app"><nav className="module-nav" aria-label="Điều hướng chức năng">{tabs.map(t=><button key={t.id} className={page===t.id?"active":""} onClick={()=>setPage(t.id)}>{t.label}</button>)}</nav>{page==="routes"&&<Week2RoutePlanner/>}{page==="traffic"&&<TrafficDashboard/>}{page==="multistop"&&<MultiStopPage/>}{page==="tracking"&&<LiveTrackingPage/>}</div>;
}
createRoot(document.getElementById("root")).render(<React.StrictMode><App/></React.StrictMode>);
