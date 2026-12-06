import { View, div } from "gpui-kit";
import { v_flex, h_flex, TextView } from "gpui-base";
import { exec, readTextFile, theme, window, props, shared, setShared, checking } from "herdr";
import { SystemLoad, memoryPercent, uptime } from "./system.js";
const ROOT=@WSL_APP_ROOT@ + "/mods/wsk-health";
const MACHINE = @WSL_MACHINE@;
const REPO = @WSL_REPO@;
const STATE="wsk-health.sidebar", ACTION="wsk-health.action";
const C={cpu:"#9bbd89",ram:"#8aafe0",io:"#b4a1db",net:"#68b9a2",warm:"#d5ae79"};
const gb=n=>Number.isFinite(n)?(n/2**30).toFixed(1):"—";
const cap=n=>Math.max(0,Math.min(100,n));
const fmt=(n,d=0)=>Number.isFinite(n)?n.toFixed(d):"—";
const svc=[["Windows connector","Windows connector task"],["WSL Core","WSL Core"],["Docker Engine","WSL Docker local engine"],["WSL connector","WSL connector service"]];
const good=s=>["running","ready","responding","active"].includes(s);
const hostScript=`
$ErrorActionPreference='Stop'
$os=Get-CimInstance Win32_OperatingSystem
$cpu=Get-CimInstance Win32_Processor
$b=Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue
$temp=Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue
[pscustomobject]@{cpu=($cpu|Measure-Object LoadPercentage -Average).Average; name=$cpu[0].Name; logical=($cpu|Measure-Object NumberOfLogicalProcessors -Sum).Sum; total=[int64]$os.TotalVisibleMemorySize*1024; free=[int64]$os.FreePhysicalMemory*1024; os=$os.Caption; battery=$b.EstimatedChargeRemaining; batteryStatus=$b.BatteryStatus; thermalZones=@($temp|ForEach-Object {[math]::Round($_.CurrentTemperature/10-273.15,1)}); model=(Get-CimInstance Win32_ComputerSystem).Model}|ConvertTo-Json -Compress
`;
function counters(disk,net,device){
 const a=disk?.split("\n").map(l=>l.trim().split(/\s+/)).find(l=>l[2]===device);
 const links=net?.split("\n").filter(l=>l.includes(":")).map(l=>{const [id,data]=l.split(":");return [id.trim(),data.trim().split(/\s+/).map(Number)];}).filter(([id])=>id!=="lo");
 return {disk:a?[+a[5]*512,+a[9]*512]:null,net:links?.length?links.reduce((n,[,v])=>[n[0]+v[0],n[1]+v[8]],[0,0]):null};
}
function rates(now,old,dt){return now&&old&&dt>0&&now.every((v,i)=>v>=old[i])?now.map((v,i)=>(v-old[i])/dt/1024**2):[null,null];}
export default class Health extends View {
 init(_p,cx){
  this.sidebar=props()?.role==="sidebar";this.samples=[];this.hostSamples=[];this.events=[];this.report=[];this.services={};this.actionAt=shared(ACTION)?.at;
  if(checking()||this.sidebar)return;
  this.system=new SystemLoad(path=>readTextFile(path,{on:MACHINE}));this.publish();
  this.live(cx);this.snapshot(cx);this.host(cx);this.consumers(cx);
  cx.timer.every(3000,cx=>{if(window()?.visible===false)return;this.live(cx);const a=shared(ACTION);if(a?.at&&a.at!==this.actionAt){this.actionAt=a.at;this.dispatch(a.kind,cx);}});
  cx.timer.every(30000,cx=>{if(window()?.visible!==false)this.host(cx);});
 }
 dispatch(kind,cx){if(kind==="snapshot")this.snapshot(cx);else if(kind==="consumers")this.consumers(cx);else if(kind==="host")this.host(cx);else if(["maintenance-status","maintenance-report"].includes(kind))this.diagnostic(kind,cx);}
 publish(){setShared(STATE,{at:this.checkedAt??null,hostAt:this.hostAt??null,host:this.hostData??null,services:this.services,errors:[this.error,this.hostError].filter(Boolean)});}
 async read(path){try{return await readTextFile(path,{on:MACHINE});}catch{return null;}}
 live(cx){
  if(this.liveBusy||window()?.visible===false)return;this.liveBusy=true;cx.spawn(async cx=>{try{
   if(!this.deviceChecked){const r=await exec("findmnt",["-n","-o","SOURCE","/"],{on:MACHINE,timeout:2500});this.device=r.code===0?r.stdout.trim().split("/").at(-1):null;this.deviceChecked=true;}
   const [ok,disk,net,mem]=await Promise.all([this.system.sample(),this.read("/proc/diskstats"),this.read("/proc/net/dev"),this.read("/proc/meminfo")]);if(!ok)throw Error("WSL telemetry unavailable");
   const m=this.system.latest,now=Date.now(),c=counters(disk,net,this.device),dt=(now-(this.previous?.at??now))/1000;
   const [rd,wr]=rates(c.disk,this.previous?.disk,dt),[rx,tx]=rates(c.net,this.previous?.net,dt);
   const kb=k=>Number(mem?.match(new RegExp("^"+k+":\\s+(\\d+)","m"))?.[1])*1024;
   this.previous={...c,at:now};this.metrics=m;this.swap={total:kb("SwapTotal"),free:kb("SwapFree")};
   this.samples=[...this.samples,{cpu:m.cpu,ram:m.memory?memoryPercent(m.memory):null,rd,wr,rx,tx,at:now}].slice(-60);this.liveAt=now;this.liveError=null;
  }catch{this.liveError="WSL telemetry unavailable";}finally{this.liveBusy=false;cx.notify();}});
 }
 host(cx){
  if(this.hostBusy||window()?.visible===false)return;this.hostBusy=true;cx.spawn(async cx=>{try{
   const r=await exec("powershell.exe",["-NoProfile","-NonInteractive","-Command",hostScript],{on:null,timeout:12000});
   if(r.code!==0)throw Error("Host query failed");
   const x=JSON.parse(r.stdout.trim().replace(/^\uFEFF/,""));if(!(x.total>0&&x.free>=0&&x.free<=x.total))throw Error("Invalid host memory");
   this.hostData=x;this.hostAt=Date.now();this.hostError=null;
   this.hostSamples=[...this.hostSamples,{cpu:Number.isFinite(x.cpu)?x.cpu:null,ram:100*(x.total-x.free)/x.total,at:this.hostAt}].slice(-20);
  }catch{this.hostError="Windows telemetry unavailable · retry";}finally{this.hostBusy=false;this.publish();cx.notify();}});
 }
 snapshot(cx){
  if(this.busy||window()?.visible===false)return;this.busy=true;cx.notify();cx.spawn(async cx=>{try{
   const [r, core] = await Promise.all([
    exec("python3", [ROOT + "/storage_health.py"], {on:MACHINE,timeout:24000}),
    exec("hc", ["server", "status"], {on:MACHINE,timeout:4000}).catch(() => null),
   ]);
   if(r.code!==0||!r.stdout.trim())throw Error("Snapshot failed");
   this.report=r.stdout.trim().split("\n");this.checkedAt=Date.now();this.error=null;
   for(const [label,key] of svc){const state=label==="WSL Core"?(core?.code===0&&core.stdout.trim()?"responding":"unknown"):(this.line(key)??"unknown");if(this.services[label]!==state)this.events=[{at:this.checkedAt,label,state},...this.events].slice(0,12);this.services[label]=state;}
  }catch{this.error="Storage/service snapshot unavailable · retry.";}finally{this.busy=false;this.publish();cx.notify();}});
 }
 consumers(cx){
  if(this.consumerBusy||window()?.visible===false)return;this.consumerBusy=true;cx.notify();cx.spawn(async cx=>{try{
   const [p,d]=await Promise.all([exec("ps",["-eo","pid,comm,pcpu,rss","--sort=-pcpu"],{on:MACHINE,timeout:4000}),exec("curl",["--disable","--noproxy","*","--silent","--fail","--max-time","4","--unix-socket","/var/run/docker.sock","http://localhost/containers/json"],{on:MACHINE,timeout:6000})]);
   this.processes=p.code===0?p.stdout.split("\n").slice(1).map(l=>l.trim().match(/^(\d+)\s+(.*?)\s+(\d+(?:\.\d+)?)\s+(\d+)$/)).filter(Boolean).map(a=>({pid:a[1],name:a[2],cpu:+a[3],rss:+a[4]*1024})):null;
   this.containers=d.code===0?JSON.parse(d.stdout).map(c=>({name:c.Names?.[0]?.replace(/^\//,"")??c.Id?.slice(0,12),status:c.State})):null;
   this.dockerStats=null;
   if(this.containers?.length){const s=await exec("docker",["--host","unix:///var/run/docker.sock","stats","--no-stream","--format","{{json .}}"],{on:MACHINE,timeout:10000});if(s.code===0)this.dockerStats=s.stdout.trim().split("\n").filter(Boolean).map(l=>JSON.parse(l));}
   this.consumerAt=Date.now();this.consumerError=null;
  }catch{this.consumerError="Resource snapshot incomplete · retry.";}finally{this.consumerBusy=false;cx.notify();}});
 }
 diagnostic(kind,cx){if(this.diagBusy)return;this.diagBusy=true;this.diag={kind,text:"Reading…"};cx.notify();cx.spawn(async cx=>{try{const r=await exec("make",["-s",kind],{cwd:REPO,on:MACHINE,timeout:20000});this.diag={kind,text:r.code===0?r.stdout.slice(0,30000):"Diagnostic unavailable (exit "+r.code+")."};}catch{this.diag={kind,text:"Diagnostic unavailable."};}finally{this.diagBusy=false;cx.notify();}});}
 line(k){return this.report.find(s=>s.startsWith(k+" · "))?.split(" · ")[1];}
 render(){
  const t=theme(),tone=n=>n>=90?t.ansi1:n>=75?t.ansi3:C.cpu;
  const card=()=>v_flex().flex_1().min_w(0).gap(8).p(14).rounded(7).bg(t.surface).border(1).border_color(t.border);
  const title=s=>div().font_semibold().text_size(14).child(s);
  const small=s=>div().text_size(11).text_color(t.dim).child(s);
  const section=s=>div().pt(9).text_size(12).font_semibold().text_color(t.muted).child(s.toUpperCase());
  const button=(id,label,fn)=>div().id(id).px(10).py(7).rounded(5).bg(t.surface).cursor_pointer().text_color(t.accent).hover(x=>x.bg(t.hover)).on_click(fn).child(label);
  const signal=kind=>()=>setShared(ACTION,{kind,at:Date.now()});
  const bar=(n,color)=>div().w_full().h(7).rounded(3).bg(t.border).child(div().h_full().rounded(3).bg(color).w(cap(n??0)+"%"));
  const status=(name,s)=>h_flex().items_center().gap(7).child(div().size(8).rounded(4).bg(good(s)?C.cpu:t.ansi3)).child(div().flex_1().child(name)).child(small(s??"unknown"));
  const age=at=>at?new Date(at).toLocaleTimeString():"Not sampled";
  const batteryLabel=n=>({1:"Discharging",2:"AC available",3:"Fully charged",4:"Low",5:"Critical",6:"Charging",7:"Charging · high",8:"Charging · low",9:"Charging · critical",10:"Undefined",11:"Partially charged"}[n]??"Unavailable");
  if(this.sidebar){
   const state=shared(STATE)??{};
   const h=Date.now()-(state.hostAt??0)<=60000 && !state.errors?.length ? state.host??{} : {};
   const body=v_flex().size_full().min_h(0).overflow_y_scrollbar().p(10).gap(9).border_t(1).border_color(t.border).text_color(t.foreground)
    .child(section("Workstation")).child(card().flex_none().child(title(h.model ?? "Windows host")).child(small(h.name??"CPU unavailable")).child(small(h.os??"Windows host")).child(small("Host RAM · "+gb(h.total)+" GiB visible")).child(small("WSL2 · Docker")))
    .child(section("Infrastructure status"));
   for(const [name] of svc)body.child(status(name,state.errors?.length?"unknown":state.services?.[name]));
   body.child(small("Snapshot · "+age(state.at)));
   body.child(section("Quick diagnostics"));
   for(const [kind,label] of [["snapshot","Storage & connectors"],["host","Windows hardware"],["consumers","Processes & Docker"],["maintenance-status","Maintenance status"],["maintenance-report","Last maintenance report"]])body.child(button("diag-"+kind,label,signal(kind)));
   body.child(small("Read-only · on demand"));
   return body;
  }
  const current = (at, maxAge) => Number.isFinite(at) && Date.now() - at <= maxAge;
  const liveFresh = !this.liveError && current(this.liveAt, 9000);
  const hostFresh = !this.hostError && current(this.hostAt, 60000);
  const m=liveFresh?this.metrics:null,h=hostFresh?this.hostData:null;
  const ram=m?.memory?memoryPercent(m.memory):null,last=liveFresh?(this.samples.at(-1)??{}):{};
  const row=(...items)=>h_flex().gap(10).children(items);
  const graph=(data,key,color,max,height=75,n=60)=>{
   const values=[...Array(Math.max(0,n-data.length)).fill({}),...data].slice(-n);
   return h_flex().h(height).items_end().gap(2).children(values.map(v=>div().flex_1().h(Number.isFinite(v[key])?Math.max(1,Math.min(height,v[key]/max*height)):0).rounded(2).bg(color).tooltip(Number.isFinite(v[key])?fmt(v[key],2):"No sample")));
  };
  const metric=(label,n,detail,color,data,key,count=60)=>card().child(small(label)).child(div().text_size(32).font_semibold().text_color(Number.isFinite(n)?color:t.dim).child(Number.isFinite(n)?fmt(n)+"%":"—")).child(bar(n,color)).child(graph(data,key,color,100,92,count)).child(small(detail));
  const rateCard=(label,a,b,c1,c2)=>{const max=Math.max(.1,...this.samples.flatMap(s=>[s[a]??0,s[b]??0]));return card().child(title(label)).child(row(v_flex().flex_1().child(small(a==="rd"?"Read":"Receive")).child(div().text_color(c1).text_size(23).child(fmt(last[a],2)+" MiB/s")),v_flex().flex_1().child(small(b==="wr"?"Write":"Transmit")).child(div().text_color(c2).text_size(23).child(fmt(last[b],2)+" MiB/s")))).child(graph(this.samples,a,c1,max,48)).child(graph(this.samples,b,c2,max,48)).child(small("Shared scale · 0–"+fmt(max,2)+" MiB/s · last 60 samples"));};
  const volume=(label,raw,free)=>{const a=raw?.match(/^(\d+(?:\.\d+)?) GiB \/ (\d+(?:\.\d+)?) GiB$/),c=card().child(small(label));if(!a||+a[2]<=0)return c.child(title("Unavailable"));const total=+a[2],used=free?total-+a[1]:+a[1],pct=cap(100*used/total);return c.child(div().text_size(29).font_semibold().child(fmt(pct,1)+"%")).child(bar(pct,tone(pct))).child(small(fmt(used,1)+" / "+fmt(total,1)+" GiB used · "+fmt(total-used,1)+" free"));};
  const core=card().child(title("CPU core activity · WSL")).child(small("Logical CPUs · 0–100% · interval utilization"));
  const meterRow=h_flex().gap(10).items_end();
  for(const a of m?.coreUsage??[]){const col=v_flex().flex_1().min_w(0).gap(3).child(div().text_size(12).font_semibold().text_color(a.value==null?t.dim:tone(a.value)).child(a.value==null?"—":fmt(a.value)+"%"));for(let i=19;i>=0;i--)col.child(div().h(5).w_full().rounded(1).bg(a.value!=null&&a.value>i*5?(i>=17?t.ansi1:i>=14?C.warm:i>=8?C.ram:C.cpu):t.border));col.child(small(a.id.toUpperCase()));meterRow.child(col);}core.child(meterRow);
  const report=v_flex().id("health-scroll").flex_1().min_h(0).overflow_y_scrollbar().p(18).gap(10).text_color(t.foreground)
   .child(section("01 · Live performance"))
   .child(row(metric("WSL CPU",m?.cpu,m?.cores?m.cores+" logical CPUs · load "+fmt(m.load?.[0],2):"Collecting…",C.cpu,this.samples,"cpu"),metric("WSL memory",ram,m?.memory?gb(m.memory.used)+" / "+gb(m.memory.total)+" GiB · uptime "+uptime(m.uptime??0):"Collecting…",C.ram,this.samples,"ram")))
   .child(core).child(small(this.liveError??"WSL · 3 s sampling · latest "+age(this.liveAt)+" · 60 samples maximum"))
   .child(row(metric("Windows CPU",h?.cpu,h?.logical?h.logical+" logical CPUs · CIM snapshot":"Collecting…",C.cpu,this.hostSamples,"cpu",20),metric("Windows memory",h?100*(h.total-h.free)/h.total:null,h?gb(h.total-h.free)+" / "+gb(h.total)+" GiB visible":"Collecting…",C.ram,this.hostSamples,"ram",20)))
   .child(small(this.hostError??"Windows host · 30 s snapshots · latest "+age(this.hostAt)+" · separate from WSL"))
   .child(row(rateCard("WSL root disk I/O · "+(this.device??"—"),"rd","wr",C.io,C.warm),rateCard("WSL network · non-loopback","rx","tx",C.net,C.ram)))
   .child(row(card().child(small("Battery charge")).child(div().text_size(26).font_semibold().child(Number.isFinite(h?.battery)?h.battery+"%":"Unavailable")).child(bar(h?.battery,C.cpu)).child(small("Windows · "+batteryLabel(h?.batteryStatus))),card().child(small("ACPI thermal zone")).child(div().text_size(26).text_color(C.warm).font_semibold().child(h?.thermalZones?.length?fmt(Math.max(...h.thermalZones),1)+" °C":"Unavailable")).child(small("Zone sensor · not CPU package temperature")),card().child(small("WSL swap")).child(div().text_size(26).font_semibold().child(liveFresh&&Number.isFinite(this.swap?.total)?gb(this.swap.total-this.swap.free)+" GiB":"—")).child(small(gb(this.swap?.total)+" GiB total"))))
   .child(section("02 · Storage & capacity"))
   .child(row(volume("Windows system SSD",this.error?null:this.line("Windows system volume free"),true),volume("WSL root filesystem",this.error?null:this.line("WSL root filesystem used"),false)))
   .child(row(card().child(small("WSL VHDX · file size")).child(div().text_size(26).font_semibold().child(this.line("Windows Ubuntu VHDX file")??"—")),card().child(small("Docker VHDX · file size")).child(div().text_size(26).font_semibold().child(this.line("Windows Docker Desktop data VHDX file")??"—"))))
   .child(section("03 · Resource consumers"))
   .child(h_flex().items_center().gap(8).child(div().flex_1().child(small(this.consumerError??"Snapshot · "+age(this.consumerAt)))).child(button("consumer-refresh",this.consumerBusy?"Reading…":"Refresh processes & Docker",(_,cx)=>this.consumers(cx))));
  const processCard=(label,items,key,format,color)=>{const c=card().child(title(label));if(!items)return c.child(small("Unavailable"));const max=Math.max(1,...items.map(x=>x[key]));for(const p of items)c.child(h_flex().gap(8).items_center().child(div().w(122).truncate().tooltip(p.name+" · PID "+p.pid).child(p.name)).child(div().flex_1().child(bar(100*p[key]/max,color))).child(div().w(70).text_color(t.muted).child(format(p[key]))));return c;};
  report.child(row(processCard("WSL CPU · lifetime average",this.processes?.slice(0,7),"cpu",n=>fmt(n,1)+"%",C.cpu),processCard("WSL memory · RSS",this.processes?[...this.processes].sort((a,b)=>b.rss-a.rss).slice(0,7):null,"rss",n=>fmt(n/2**20,0)+" MiB",C.ram)));
  const dock=card().child(title("Docker · local socket")).child(div().text_size(28).font_semibold().child(this.containers==null?"—":String(this.containers.length))).child(small(this.containers==null?"Unavailable":"Running containers · "+age(this.consumerAt)));
  for(const d of this.containers??[]){const s=this.dockerStats?.find(x=>x.Name===d.name);dock.child(status(d.name,d.status)).child(small(s?"CPU "+s.CPUPerc+" · memory "+s.MemUsage:"Resource sample unavailable"));}
  if(this.containers?.length===0)dock.child(small("No running containers."));
  report.child(small("Process bars scaled to the largest shown value in each ranking. CPU is lifetime average; RSS is resident memory."));
  report.child(dock).child(section("04 · Infrastructure & events"));
  const node=(name,sub,state)=>card().child(title(name)).child(small(sub)).child(status("Status",state));
  const arrow=()=>div().flex_none().w(18).text_color(t.dim).child("→");
  report.child(v_flex().gap(8).child(row(node("Windows host","Physical workstation",h?"responding":"unknown"),arrow(),node("WSL2","Linux runtime",this.error?"unknown":this.services["WSL Core"]),arrow(),node("Docker","Local socket access",this.error?"unknown":this.services["Docker Engine"])))
    .child(row(node("Windows connector","Desktop Commander",this.error?"unknown":this.services["Windows connector"]),node("WSL connector","MCP tunnel",this.error?"unknown":this.services["WSL connector"])))
    .child(small("Logical access path · Docker state probed from WSL; not a physical deployment map.")));
  const ev=card().child(title("Health events · this view session"));for(const e of this.events)ev.child(h_flex().gap(8).child(small(age(e.at))).child(div().flex_1().child(e.label)).child(small(e.state)));report.child(ev);
  report.child(small(this.error??this.report[0]??"Waiting for storage snapshot…"));
  for(const l of this.report.filter(x=>x.startsWith("Low free space")))report.child(div().text_color(t.ansi3).child(l));
  if(this.diag){const f="\x60\x60\x60";report.child(card().child(row(title(this.diag.kind),button("diag-close","Close",(_,cx)=>{this.diag=null;cx.notify();}))).child(TextView.markdown("health-diagnostic",f+"text\n"+this.diag.text.replace(/\x60\x60\x60/g,"\x60 \x60 \x60")+"\n"+f).raw_html(false).selectable(true).scrollable(false).text_size(12)));}
  return v_flex().size_full().min_h(0).child(h_flex().h(50).px(18).gap(12).items_center().border_b(1).border_color(t.border).child(div().text_size(20).font_semibold().child("Workstation Operations Center")).child(div().flex_1()).child(small("Snapshot · "+age(this.checkedAt))).child(button("health-refresh",this.busy?"Checking…":"↻ Refresh snapshot",(_,cx)=>{this.snapshot(cx);this.host(cx);}))).child(report);
 }
}
