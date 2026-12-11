import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity, AlertTriangle, ArrowDownRight, ArrowUpRight, BatteryCharging,
  Bot, Check, ChevronDown, CircleHelp, Cpu, Download, FileText, Gauge,
  LifeBuoy, Menu, MessageSquare, Play, Plus, Radio, RefreshCw, Send,
  Settings2, ShieldCheck, Square, Thermometer, Upload, Zap,
} from "lucide-react";
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

const API = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
type Reading = { voltage: number; current: number; temperature: number; soc: number; soh: number; simulated: boolean };
type Point = Reading & { created_at?: string; time: string };
const initial: Reading = { voltage: 356.4, current: 18.2, temperature: 29.1, soc: 78, soh: 96.8, simulated: true };
const nav = ["Overview", "Battery Monitoring", "Health Analytics", "Predictive Maintenance", "AI Assistant", "Knowledge Centre", "AI Agents", "Reports", "Settings"];
const navIcons = [Gauge, BatteryCharging, Activity, LifeBuoy, MessageSquare, FileText, Bot, Download, Settings2];
const agentIcons = [Radio, Cpu, AlertTriangle, MessageSquare, Bot, Settings2];

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const token = localStorage.getItem("neurovolt_token");
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API}${path}`, { ...init, headers });
  if (!response.ok) throw new Error((await response.json()).detail || `Request failed (${response.status})`);
  return response.json();
}

export default function App() {
  const [reading, setReading] = useState<Reading>(initial);
  const [history, setHistory] = useState<Point[]>([]);
  const [running, setRunning] = useState(false);
  const [abnormal, setAbnormal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [section, setSection] = useState("Overview");
  const [message, setMessage] = useState("");
  const [answer, setAnswer] = useState("");
  const [question, setQuestion] = useState("");
  const [ragQuestion, setRagQuestion] = useState("");
  const [ragAnswer, setRagAnswer] = useState("");
  const [documents, setDocuments] = useState<{id:string;filename:string;chunks:number}[]>([]);
  const [notice, setNotice] = useState("");
  const [agentRows, setAgentRows] = useState<{agent:string;status:string;detail:string}[]>([]);
  const [mobileNav, setMobileNav] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authMode, setAuthMode] = useState<"login"|"register">("login");
  const latest = history.at(-1) || { ...reading, time: "--:--" };

  const reload = useCallback(async () => {
    try {
      const [status, h, docs, agents] = await Promise.all([
        api<{reading:Reading}>("/api/battery/status"),
        api<{readings:(Reading & {created_at:string})[]}>("/api/battery/history"),
        api<{documents:{id:string;filename:string;chunks:number}[]}>("/api/documents"),
        api<{workflow:{agent:string;status:string;detail:string}[]}>("/api/agents/status"),
      ]);
      setReading(status.reading);
      setHistory(h.readings.map((item) => ({ ...item, time: new Date(item.created_at).toLocaleTimeString([], { hour:"2-digit", minute:"2-digit", second:"2-digit" }) })));
      setDocuments(docs.documents);
      setAgentRows(agents.workflow);
    } catch (error) { setNotice(error instanceof Error ? error.message : "API unavailable"); }
  }, []);

  useEffect(() => { void reload(); }, [reload]);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(async () => {
      const next: Reading = {
        voltage: +(356 + Math.sin(Date.now() / 4600) * 7 + (abnormal ? 38 : 0) + (Math.random() - .5) * 2).toFixed(1),
        current: +(18 + Math.sin(Date.now() / 2700) * 11 + (Math.random() - .5) * 2).toFixed(1),
        temperature: +(29 + Math.sin(Date.now() / 11000) * 2 + (abnormal ? 39 : 0) + Math.random() * 1.5).toFixed(1),
        soc: +Math.max(4, reading.soc - .035).toFixed(1), soh: reading.soh, simulated: true,
      };
      setReading(next);
      try {
        await api("/api/sensors/readings", { method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(next) });
        const time = new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",second:"2-digit"});
        setHistory((previous) => [...previous.slice(-45), { ...next, time }]);
      } catch (error) { setNotice(error instanceof Error ? error.message : "Could not save reading"); }
    }, 1800);
    return () => window.clearInterval(timer);
  }, [running, abnormal, reading.soc, reading.soh]);

  const anomaly = useMemo(() => reading.temperature >= 55 || reading.voltage > 390, [reading]);
  const sendDiagnosis = async (event: React.FormEvent) => {
    event.preventDefault(); setBusy(true); setAnswer("");
    try { const result = await api<{answer:string}>("/api/ai/diagnose", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question,reading})}); setAnswer(result.answer); }
    catch(error) { setAnswer(error instanceof Error ? error.message : "Diagnosis failed"); }
    finally { setBusy(false); }
  };
  const askKnowledge = async (event: React.FormEvent) => {
    event.preventDefault(); setBusy(true); setRagAnswer("");
    try { const result = await api<{answer:string;sources:{filename:string;page:number}[]}>("/api/rag/query", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:ragQuestion})}); setRagAnswer(`${result.answer}${result.sources.length ? `\\n\\nSources: ${result.sources.map((s)=>`${s.filename}, p. ${s.page}`).join("; ")}` : ""}`); }
    catch(error) { setRagAnswer(error instanceof Error ? error.message : "Search failed"); }
    finally { setBusy(false); }
  };
  const upload = async (file?:File) => {
    if (!file) return; setBusy(true);
    const body = new FormData(); body.append("file", file);
    try { await api("/api/documents/upload", {method:"POST",body}); await reload(); setNotice(`${file.name} indexed successfully`); }
    catch(error) { setNotice(error instanceof Error ? error.message : "Upload failed"); }
    finally { setBusy(false); }
  };
  const generateReport = async () => {
    setBusy(true);
    try { const result = await api<{title:string;content:Record<string,unknown>}>("/api/reports/generate", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:"NeuroVolt maintenance summary"})}); const blob = new Blob([JSON.stringify(result.content,null,2)],{type:"application/json"}); const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href=url; a.download="neurovolt-maintenance-report.json"; a.click(); URL.revokeObjectURL(url); setNotice("Maintenance report generated and downloaded"); }
    catch(error) { setNotice(error instanceof Error ? error.message : "Report generation failed"); }
    finally { setBusy(false); }
  };
  const submitAuth = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      if (authMode === "register") {
        await api("/api/auth/register", {
          method:"POST",
          headers:{"Content-Type":"application/json"},
          body:JSON.stringify({email,password}),
        });
        setNotice("Account created. Sign in to continue.");
        setAuthMode("login");
      } else {
        const result = await api<{access_token:string}>("/api/auth/login", {
          method:"POST",
          headers:{"Content-Type":"application/json"},
          body:JSON.stringify({email,password}),
        });
        localStorage.setItem("neurovolt_token", result.access_token);
        setAuthEmail(email);
        setPassword("");
        setNotice("Authentication successful.");
        await reload();
      }
    } catch(error) {
      setNotice(error instanceof Error ? error.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };
  const signOut = () => {
    localStorage.removeItem("neurovolt_token");
    setAuthEmail("");
    setNotice("Signed out.");
  };
  const start = () => { setRunning(true); setNotice("Live simulation started — all values are simulated"); };

  return <div className="app-shell">
    <aside className={`sidebar ${mobileNav ? "open" : ""}`}>
      <a className="brand" href="#" onClick={(e)=>{e.preventDefault();setSection("Overview")}}><span className="brand-icon"><Zap size={21} fill="currentColor"/></span><span>NEUROVOLT<small>INTELLIGENCE SYSTEMS</small></span></a>
      <div className="workspace-label">WORKSPACE</div>
      <nav>{nav.map((item,i)=>{const Icon=navIcons[i];return <button key={item} className={`nav-item ${section===item?"active":""}`} onClick={()=>{setSection(item);setMobileNav(false)}}><span><Icon size={17}/></span>{item}{item==="AI Agents"&&<i className="live-dot"/>}</button>;})}</nav>
      <div className="sidebar-bottom"><div className="pack-mini"><div className="pack-mini-icon"><BatteryCharging size={18}/></div><div><b>DEMO PACK · 01</b><small>Connected · Simulated</small></div><span className="status-dot"/></div><div className="side-foot"><span>NEUROVOLT AI</span><span>v1.0.0</span></div></div>
    </aside>
    <main className="main">
      <header className="topbar"><button className="mobile-toggle icon-btn" onClick={()=>setMobileNav(!mobileNav)}><Menu size={19}/></button><div className="crumb">Workspace <span>/</span> <b>{section}</b></div><div className="top-actions"><div className="connection"><i className="status-dot"/> API CONNECTED</div><button className="icon-btn" title="Refresh dashboard" onClick={()=>void reload()}><RefreshCw size={17}/></button><div className="avatar">NV</div></div></header>
      <div className="content">
        <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-line"/> BATTERY INTELLIGENCE PLATFORM</div><h1>{section === "Overview" ? "System overview" : section}</h1><p>Real-time battery condition monitoring and predictive maintenance.</p></div><div className="heading-actions"><span className="simulation-tag"><Radio size={13}/> SIMULATED DATA</span><button className="button button-primary" disabled={busy} onClick={generateReport}><FileText size={16}/> Generate report</button></div></div>
        {notice&&<div className="notice" role="status">{notice}<button onClick={()=>setNotice("")}>Dismiss</button></div>}
        {section==="Settings"&&<section className="panel auth-panel"><div className="panel-head"><div><div className="panel-title">Account security</div><div className="panel-subtitle">JWT bearer authentication · production mode can require sign-in</div></div><span className="tiny-pill">{authEmail?"SIGNED IN":"LOCAL ACCOUNT"}</span></div>{authEmail?<div className="auth-signed"><div><b>{authEmail}</b><small>Bearer session stored in this browser</small></div><button className="button button-outline" onClick={signOut}>Sign out</button></div>:<form className="auth-form" onSubmit={submitAuth}><div className="auth-tabs"><button type="button" className={authMode==="login"?"active":""} onClick={()=>setAuthMode("login")}>Sign in</button><button type="button" className={authMode==="register"?"active":""} onClick={()=>setAuthMode("register")}>Create account</button></div><input type="email" value={email} onChange={(e)=>setEmail(e.target.value)} placeholder="operator@example.com" required/><input type="password" value={password} onChange={(e)=>setPassword(e.target.value)} placeholder={authMode==="register"?"Minimum 12 characters":"Password"} minLength={authMode==="register"?12:1} required/><button className="button button-primary" disabled={busy}>{authMode==="register"?"Create account":"Sign in"}</button></form>}</section>}
        <section className="metric-grid">
          <Metric icon={<Zap/>} label="Pack voltage" value={reading.voltage.toFixed(1)} unit="V" trend="Nominal range 250–450 V" color="blue" />
          <Metric icon={<Activity/>} label="Pack current" value={reading.current.toFixed(1)} unit="A" trend="Live sensor stream" color="cyan" />
          <Metric icon={<Thermometer/>} label="Temperature" value={reading.temperature.toFixed(1)} unit="°C" trend={anomaly?"Above attention threshold":"Within configured range"} color={anomaly?"amber":"green"} alert={anomaly} />
          <Metric icon={<BatteryCharging/>} label="State of charge" value={reading.soc.toFixed(1)} unit="%" trend="Estimated · simulated" color="purple" />
        </section>
        <section className="main-grid">
          <div className="panel chart-panel"><div className="panel-head"><div><div className="panel-title">Battery performance</div><div className="panel-subtitle">Live voltage & temperature · last samples</div></div><div className="chart-legend"><span><i className="legend-blue"/> VOLTAGE</span><span><i className="legend-cyan"/> TEMP × 5</span><button className="range-select">LIVE <ChevronDown size={13}/></button></div></div>
            <div className="chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={history.length?history:[{...initial,time:"--:--"}]} margin={{top:12,right:4,left:-18,bottom:0}}><defs><linearGradient id="voltageFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#518cff" stopOpacity=".24"/><stop offset="100%" stopColor="#518cff" stopOpacity="0"/></linearGradient><linearGradient id="tempFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#43d5d3" stopOpacity=".12"/><stop offset="100%" stopColor="#43d5d3" stopOpacity="0"/></linearGradient></defs><CartesianGrid stroke="#1b2b3d" strokeDasharray="3 5" vertical={false}/><XAxis dataKey="time" tick={{fill:"#73869a",fontSize:10}} axisLine={false} tickLine={false} minTickGap={35}/><YAxis yAxisId="left" domain={["dataMin - 18","dataMax + 18"]} tick={{fill:"#73869a",fontSize:10}} axisLine={false} tickLine={false}/><YAxis yAxisId="right" orientation="right" hide domain={[0,100]}/><Tooltip contentStyle={{background:"#0c1928",border:"1px solid #26384b",borderRadius:8,fontSize:12}}/><Area yAxisId="left" type="monotone" dataKey="voltage" stroke="#528cff" strokeWidth={2} fill="url(#voltageFill)" isAnimationActive={false}/><Area yAxisId="right" type="monotone" dataKey={(p:Point)=>p.temperature*3.6} stroke="#40ccc7" strokeWidth={1.6} fill="url(#tempFill)" isAnimationActive={false}/></AreaChart></ResponsiveContainer></div>
            <div className="chart-footer"><span><i className="status-dot"/> STREAM {running?"ACTIVE":"PAUSED"}</span><span>Voltage · V <span className="muted">/</span> Temperature · scaled</span></div>
          </div>
          <div className="panel health-panel"><div className="panel-head"><div><div className="panel-title">Battery health</div><div className="panel-subtitle">Model estimate · demo baseline</div></div><span className="tiny-pill">SOH</span></div><div className="health-visual"><div className="health-ring" style={{"--health":`${reading.soh*3.6}deg`} as React.CSSProperties}><div className="ring-inner"><span>{reading.soh.toFixed(1)}<small>%</small></span><i>HEALTH</i></div></div></div><div className="health-meta"><span><i className="status-dot"/> Model available</span><span className="model-label"><Cpu size={13}/> Random forest</span></div><div className="health-disclaimer">Synthetic training data — not validated for real batteries.</div></div>
        </section>
        <section className="lower-grid">
          <div className="panel status-panel"><div className="panel-head"><div><div className="panel-title">System condition</div><div className="panel-subtitle">Rule thresholds + anomaly model</div></div><ShieldCheck size={18} className="green-icon"/></div><div className={`decision-card ${anomaly?"warning":""}`}><div className="decision-symbol">{anomaly?<AlertTriangle size={18}/>:<Check size={18}/>}</div><div><b>{anomaly?"ATTENTION REQUIRED":"SYSTEM NOMINAL"}</b><small>{anomaly?"Temperature exceeds 55°C demo threshold":"No configured threshold exceeded"}</small></div><span className={`decision-state ${anomaly?"warning-text":""}`}>{anomaly?"REVIEW":"NORMAL"}</span></div><div className="detail-row"><span>ML anomaly detection</span><span className="detail-value"><i className={`status-dot ${anomaly?"amber-dot":""}`}/>{anomaly?"Flagged":"No anomaly"}</span></div><div className="detail-row"><span>Charging state</span><span className="detail-value"><ArrowDownRight size={14}/> Discharging</span></div><div className="detail-row"><span>Data provenance</span><span className="detail-value">Simulated <CircleHelp size={13}/></span></div><div className="safety-note"><ShieldCheck size={14}/> Decision support only · no battery controls</div></div>
          <div className="panel controls-panel"><div className="panel-head"><div><div className="panel-title">Sensor simulator</div><div className="panel-subtitle">Demonstration stream · not hardware</div></div><span className={`stream-chip ${running?"stream-on":""}`}><i/> {running?"STREAMING":"STANDBY"}</span></div><div className="sim-status"><div className="wave-icon"><Activity size={20}/></div><div><b>{running?"Simulation running":"Simulation paused"}</b><small>{running?"New sample every 1.8 seconds":"Start the stream to populate history"}</small></div></div><div className="button-row"><button className="button button-primary flex-btn" onClick={running?()=>setRunning(false):start}>{running?<><Square size={15}/> Stop stream</>:<><Play size={15} fill="currentColor"/> Start simulation</>}</button><button className={`button ${abnormal?"button-danger":"button-outline"}`} onClick={()=>{setAbnormal(!abnormal);if(!running)setRunning(true);setNotice(abnormal?"Abnormal mode disabled":"Abnormal scenario enabled — simulated elevated temperature and voltage")}}>{abnormal?<Check size={15}/>:<AlertTriangle size={15}/>} {abnormal?"Clear fault":"Simulate fault"}</button></div><div className="sim-foot"><span><i className="status-dot"/> Sensor source</span><b>SOFTWARE SIMULATOR</b></div></div>
          <div className="panel agent-panel"><div className="panel-head"><div><div className="panel-title">Agent workflow</div><div className="panel-subtitle">Coordinated decision-support agents</div></div><button className="text-button" onClick={()=>setSection("AI Agents")}>View all <ArrowUpRight size={14}/></button></div><div className="agent-list">{agentRows.slice(0,4).map((agent,index)=>{const Icon=agentIcons[index]||Bot;return <div className="agent-row" key={agent.agent}><div className={`agent-icon ${index===2&&anomaly?"agent-alert":""}`}><Icon size={14}/></div><div className="agent-info"><b>{agent.agent}</b><small>{agent.detail}</small></div><span className="agent-check">{agent.status==="complete"?<Check size={13}/>:<span className="mini-dot"/>}</span></div>;})}</div><div className="agent-foot">AUTONOMOUS ACTIONS DISABLED <ShieldCheck size={13}/></div></div>
        </section>
        <section className="assist-grid">
          <div className="panel assistant-panel"><div className="panel-head"><div className="assistant-heading"><div className="assistant-mark"><Bot size={17}/></div><div><div className="panel-title">Diagnostic assistant</div><div className="panel-subtitle">Gemini API · backend key required</div></div></div><span className="tiny-pill cyan-pill">AI</span></div><div className="assistant-intro">Ask about this battery's current readings. Advice is informational; always follow manufacturer procedures.</div><form onSubmit={sendDiagnosis} className="ask-form"><input value={question} onChange={(e)=>setQuestion(e.target.value)} placeholder="e.g. Explain this temperature reading..." required minLength={3}/><button className="send-btn" disabled={busy}><Send size={15}/></button></form>{answer&&<div className="answer-box"><b>DIAGNOSTIC RESPONSE</b><p>{answer}</p></div>}</div>
          <div className="panel knowledge-panel"><div className="panel-head"><div><div className="panel-title">Knowledge centre</div><div className="panel-subtitle">Search uploaded battery documents</div></div><span className="tiny-pill">{documents.length} DOC{documents.length===1?"":"S"}</span></div><form className="ask-form" onSubmit={askKnowledge}><input value={ragQuestion} onChange={(e)=>setRagQuestion(e.target.value)} placeholder="Ask a question grounded in your manuals..." required minLength={3}/><button className="send-btn" disabled={busy}><Send size={15}/></button></form><label className="upload-link"><Upload size={14}/> Add PDF or TXT<input type="file" accept=".pdf,.txt,application/pdf,text/plain" onChange={(e)=>void upload(e.target.files?.[0])}/></label>{ragAnswer&&<div className="answer-box"><b>DOCUMENT RESPONSE</b><p>{ragAnswer}</p></div>}<div className="document-list">{documents.slice(0,3).map((doc)=><div className="document-row" key={doc.id}><FileText size={14}/><span>{doc.filename}</span><small>{doc.chunks} chunks</small></div>)}</div></div>
        </section>
        <footer className="footer"><span>NEUROVOLT AI <span className="muted">·</span> ENGINEERING DECISION SUPPORT</span><span>DEMO BASELINE · NOT FOR SAFETY-CRITICAL USE</span></footer>
      </div>
    </main>
    <div className="toast-slot">{message}</div>
  </div>;
}

function Metric({icon,label,value,unit,trend,color,alert}:{icon:React.ReactNode;label:string;value:string;unit:string;trend:string;color:string;alert?:boolean}) {
  return <div className="panel metric-card"><div className="metric-top"><span className={`metric-icon ${color}`}>{icon}</span><span className={`metric-trend ${alert?"trend-alert":""}`}>{alert?<AlertTriangle size={12}/>:<i/>}{alert?"ALERT":"LIVE"}</span></div><div className="metric-label">{label}</div><div className="metric-value">{value}<small>{unit}</small></div><div className="metric-caption">{trend}</div></div>;
}
