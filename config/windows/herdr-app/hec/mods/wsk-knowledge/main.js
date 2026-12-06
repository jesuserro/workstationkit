import { View, div } from "gpui-kit";
import { v_flex, h_flex, TextView, Input, InputState } from "gpui-base";
import { spaces, panes, exec, theme, props, shared, setShared, checking } from "herdr";
const KEY="wsk-knowledge.selection", REFRESH="wsk-knowledge.refresh";
const context=()=>{const s=spaces().find(s=>s.active),tab=s?.tabs.find(t=>t.active);const p=panes().find(p=>p.tab===tab?.id&&p.focused&&p.cwd)??panes().find(p=>p.tab===tab?.id&&p.cwd);return {id:s?.id,on:s?.machine??null,cwd:s?.folder||p?.cwd,name:s?.name};};
const categories=[
 ["Agent instructions","Instructions","#a49be5",p=>/(^|\/)(AGENTS|CLAUDE|GEMINI)\.md$/i.test(p)],
 ["Skills","Skills","#68b9a2",p=>/(^|\/)SKILL\.md$/i.test(p)],
 ["Runbooks","Runbooks","#83a6d2",p=>/(^|\/)(runbooks?|playbooks?)(\/|[-_.])/i.test(p)&&/\.md$/i.test(p)],
 ["ADRs","ADRs","#d3ae72",p=>/(^|\/)(adrs?|decisions?)(\/|[-_.])/i.test(p)&&/\.md$/i.test(p)],
 ["Project contracts","Contracts","#cc8db0",p=>/(^|\/)(README|CONTRIBUTING|LICENSE|LICENCE|NOTICE|SECURITY|CHANGELOG)(\.[^/]+)?$/i.test(p)||p===".project.toml"],
 ["Documentation","Docs","#94b58a",p=>/(^|\/)(docs|documentation)\//i.test(p)&&/\.md$/i.test(p)]
];
const label=p=>p.endsWith("/SKILL.md")?p.split("/").slice(-2,-1)[0]:p.split("/").at(-1);
const parent=p=>p.includes("/")?p.slice(0,p.lastIndexOf("/")):"";
const quickRank=p=>["AGENTS.md","README.md","CLAUDE.md",".project.toml","CONTRIBUTING.md","LICENSE","LICENSE.md","SECURITY.md"].indexOf(p);
const markdown=p=>/\.md$/i.test(p);
const fence=s=>{const n=Math.max(3,...Array.from(s.matchAll(/`+/g),m=>m[0].length+1));const f="`".repeat(n);return f+"text\n"+s+"\n"+f;};
function headings(s){const out=[];let code=null;const lines=s.split("\n");for(let i=0;i<lines.length;i++){const f=lines[i].match(/^\s{0,3}(`{3,}|~{3,})/);if(f){if(!code)code=f[1];else if(f[1][0]===code[0]&&f[1].length>=code.length)code=null;continue;}if(code)continue;const h=lines[i].match(/^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/);if(h)out.push({line:i,level:h[1].length,title:h[2]});}return out;}
export default class Knowledge extends View {
 init(_p,cx){
  this.explorer=props()?.role==="explorer";this.groups=[];this.files=[];this.serial=0;this.requestId=0;this.expanded=new Set([0,1]);this.mode="preview";this.search=InputState.new({placeholder:"Find document…"});this.search.on("change",(_e,cx)=>cx.notify());this.selected=null;this.body=null;this.history=null;this.activity=null;
  if(checking())return;
  this.refresh(cx);cx.timer.every(1000,cx=>{const signal=shared(REFRESH);if(JSON.stringify(context())!==this.key||(signal?.id===this.ctx?.id&&signal?.at!==this.refreshAt))this.refresh(cx);else this.sync(cx);});
 }
 selection(){const s=shared(KEY);return s?.id===this.ctx?.id&&s?.rev===this.rev?s:null;}
 publish(change,cx){if(!this.rev)return;setShared(KEY,{id:this.ctx.id,rev:this.rev,...(this.selection()??{}),...change});this.sync(cx);cx.notify();}
 requestRefresh(cx){setShared(REFRESH,{id:context().id,at:Date.now()});this.refresh(cx);}
 refresh(cx){
  const c=context(),serial=++this.serial;this.refreshAt=shared(REFRESH)?.at;if(this.ctx?.id!==c.id){this.expanded=new Set([0,1]);this.lastGroup=null;}this.ctx=c;this.key=JSON.stringify(c);this.groups=[];this.files=[];this.rev=null;this.root=null;this.selected=null;this.body=null;this.history=null;this.activity=null;this.error=null;this.loading=true;this.mode="preview";this.section=null;this.search.set_value("");cx.notify();
  cx.spawn(async cx=>{try{
   if(!c.cwd)throw Error("Select a repository space.");
   const opts={cwd:c.cwd,on:c.on,timeout:6000};
   const top=await exec("git",["rev-parse","--show-toplevel"],opts);if(top.code!==0)throw Error("Not a Git repository.");
   const root=top.stdout.trim(),head=await exec("git",["rev-parse","HEAD"],{...opts,cwd:root});
   if(head.code!==0)throw Error("No committed revision.");
   const rev=head.stdout.trim(),r=await exec("git",["ls-tree","-r","--name-only","-z",rev],{...opts,cwd:root});if(r.code!==0)throw Error("Cannot list committed documents.");
   if(this.serial!==serial)return;
   const groups=categories.map(([name,short,color])=>({name,short,color,files:[]}));
   const files=[];for(const p of r.stdout.split("\0").filter(Boolean).sort()){const i=categories.findIndex(a=>a[3](p));if(i>=0){const f={p,i,index:files.length};files.push(f);groups[i].files.push(f);}}
   this.root=root;this.rev=rev;this.groups=groups;this.files=files;this.sync(cx);
  }catch(e){if(this.serial===serial)this.error=String(e?.message??e);}
  finally{if(this.serial===serial){this.loading=false;cx.notify();}}});
 }
 sync(cx){
  if(!this.rev)return;const s=this.selection(),i=Number.isInteger(s?.index)?s.index:null;
  if(s?.group!==this.lastGroup){this.lastGroup=s?.group;if(Number.isInteger(s?.group))this.expanded.add(s.group);cx.notify();}
  if(i===this.selected)return;this.selected=i;this.body=null;this.history=null;this.mode="preview";this.section=null;cx.notify();
  if(this.explorer||i===null||!this.files[i])return;
  const serial=this.serial,request=++this.requestId;const p=this.files[i].p,rev=this.rev;
  cx.spawn(async cx=>{try{const r=await exec("git",["show",rev+":"+p],{cwd:this.root,on:this.ctx.on,timeout:6000});if(this.serial===serial&&this.requestId===request&&this.selected===i)this.body=r.code===0?r.stdout.slice(0,200000):"Document unavailable in committed revision.";}catch(e){if(this.serial===serial&&this.selected===i)this.body="Read failed: "+String(e?.message??e);}finally{cx.notify();}});
 }
 quick(){return this.files.filter(f=>quickRank(f.p)>=0).sort((a,b)=>quickRank(a.p)-quickRank(b.p)).slice(0,8);}
 button(t,id,name,action){return div().id(id).px(9).py(6).rounded(5).bg(t.surface).cursor_pointer().text_color(t.foreground).hover(x=>x.bg(t.hover)).on_click(action).child(name);}
 open(f,cx){this.publish({index:f.index,group:null},cx);}
 tree(t,cx){
  const q=this.search.value().trim().toLowerCase(),group=this.selection()?.group;
  const root=v_flex().size_full().min_h(0).gap(6).p(10).border_t(1).border_color(t.border).text_color(t.foreground);
  root.child(h_flex().items_center().gap(6).child(div().flex_1().font_semibold().child("Knowledge Explorer")).child(this.button(t,"tree-refresh","↻",(_,cx)=>this.requestRefresh(cx))));
  root.child(Input.new(this.search).w_full().h(30).px(8).rounded(5).border(1).border_color(t.border).bg(t.background).text_size(12));
  if(Number.isInteger(group))root.child(this.button(t,"clear-group","Show all categories",(_,cx)=>this.publish({group:null},cx)));
  const list=v_flex().id("knowledge-tree").flex_1().min_h(0).overflow_y_scrollbar().gap(4);
  for(let i=0;i<this.groups.length;i++){const g=this.groups[i];if(Number.isInteger(group)&&group!==i&&!q)continue;const files=g.files.filter(f=>!q||f.p.toLowerCase().includes(q)||label(f.p).toLowerCase().includes(q));if(q&&!files.length)continue;const expanded=q||this.expanded.has(i);
   list.child(h_flex().id("kg-"+i).p(8).gap(6).items_center().rounded(5).bg(t.surface).cursor_pointer().on_click((_,cx)=>{this.expanded.has(i)?this.expanded.delete(i):this.expanded.add(i);cx.notify();}).child(div().text_color(g.color).child(expanded?"▾":"▸")).child(div().flex_1().font_semibold().child(g.name)).child(div().text_color(g.color).child(String(files.length))));
   if(expanded)for(const f of files.slice(0,500)){const sub=parent(f.p);list.child(v_flex().id("kf-"+f.index).px(10).py(5).gap(2).rounded(4).bg(this.selected===f.index?t.selected:t.background).hover(x=>x.bg(t.hover)).cursor_pointer().tooltip(f.p).on_click((_,cx)=>this.open(f,cx)).child(div().truncate().child(label(f.p))).when(Boolean(sub),x=>x.child(div().text_size(10).text_color(t.dim).truncate().child(sub))));}
   if(expanded&&files.length>500)list.child(div().text_size(11).text_color(t.dim).child("First 500 matches · narrow your search"));
  }
  if(!q){list.child(div().pt(10).font_semibold().text_color(t.muted).child("Quick access"));for(const f of this.quick())list.child(this.button(t,"kq-"+f.index,f.p,(_,cx)=>this.open(f,cx)));}
  if(this.loading||this.error)list.child(div().text_color(t.dim).child(this.error??"Reading Git…"));
  return root.child(list);
 }
 historyFor(cx){const f=this.files[this.selected];if(!f)return;const serial=this.serial,i=this.selected;this.mode="history";this.history=null;cx.notify();cx.spawn(async cx=>{try{const r=await exec("git",["log","-12","--format=%h  %ad  %s","--date=short",this.rev,"--",f.p],{cwd:this.root,on:this.ctx.on,timeout:6000});if(this.serial===serial&&this.selected===i)this.history=r.code===0?r.stdout:"History unavailable.";}catch{if(this.serial===serial&&this.selected===i)this.history="History unavailable.";}finally{cx.notify();}});}
 activityFor(cx){const serial=this.serial;this.activity="loading";cx.notify();cx.spawn(async cx=>{try{const r=await exec("git",["log","-n","3000","--since=1 year ago","--format=%ad","--date=short",this.rev,"--","docs","documentation",".agents","AGENTS.md","CLAUDE.md","README.md","CONTRIBUTING.md","LICENSE"],{cwd:this.root,on:this.ctx.on,timeout:10000});if(this.serial===serial)this.activity=r.code===0?r.stdout.trim().split("\n").filter(x=>/^\d{4}-\d{2}-\d{2}$/.test(x)):"unavailable";}catch{if(this.serial===serial)this.activity="unavailable";}finally{cx.notify();}});}
 activityView(t,cx){const box=v_flex().gap(10).p(14).rounded(7).bg(t.surface).child(h_flex().items_center().gap(8).child(div().flex_1().font_semibold().child("Documentation activity")).child(this.button(t,"act-load","Load history",(_,cx)=>this.activityFor(cx)))).child(div().text_size(11).text_color(t.dim).child("Commits touching selected documentation paths · last year · up to 3,000 commits"));
  if(!Array.isArray(this.activity))return box.child(div().text_color(t.dim).child(this.activity==="loading"?"Reading Git history…":this.activity==="unavailable"?"History unavailable.":"Load on demand."));
  const counts={};for(const d of this.activity)counts[d]=(counts[d]??0)+1;const end=new Date();end.setHours(12,0,0,0);const first=new Date(end);first.setDate(end.getDate()-end.getDay()-52*7);const max=Math.max(1,...Object.values(counts));
  const grid=h_flex().gap(2);for(let w=0;w<53;w++){const col=v_flex().flex_1().gap(2);for(let d=0;d<7;d++){const dt=new Date(first);dt.setDate(first.getDate()+w*7+d);const k=dt.getFullYear()+"-"+String(dt.getMonth()+1).padStart(2,"0")+"-"+String(dt.getDate()).padStart(2,"0"),n=counts[k]??0;col.child(div().h(10).w_full().rounded(1).bg(n?["#344b57","#496b83","#6a93b4","#a2c4df"][Math.min(3,Math.floor(4*n/max))]:t.border).tooltip(k+" · "+n+" commits"));}grid.child(col);}
  return box.child(grid).child(div().text_color(t.muted).child(this.activity.length+" commits · "+Object.keys(counts).length+" active days"));
 }
 reader(t,cx){
  const count=this.files.length,f=this.files[this.selected],root=v_flex().size_full().min_h(0).gap(8).p(14).text_color(t.foreground);
  root.child(h_flex().items_center().gap(10).child(div().text_size(20).font_semibold().child((this.ctx?.name??"Project")+" · Knowledge")).child(div().flex_1()).child(div().text_size(11).text_color(t.dim).child(count+" documents · "+(this.rev?.slice(0,8)??"—")+" · read-only")).child(this.button(t,"reader-refresh","Refresh",(_,cx)=>this.requestRefresh(cx))));
  for(let i=0;i<this.groups.length;i+=3){const row=h_flex().gap(8);for(const [j,g] of this.groups.slice(i,i+3).entries()){const idx=i+j;row.child(v_flex().id("summary-"+idx).flex_1().min_w(0).p(10).gap(5).rounded(6).bg(t.surface).border(1).border_color(t.border).cursor_pointer().on_click((_,cx)=>this.publish({group:idx,index:this.selected},cx)).child(div().text_size(11).text_color(g.color).child(g.short)).child(div().text_size(23).font_semibold().child(String(g.files.length))).child(div().h(4).rounded(2).bg(t.border).child(div().h_full().rounded(2).bg(g.color).w((count?100*g.files.length/count:0)+"%"))));}root.child(row);}
  if(!f){const panel=v_flex().id("knowledge-overview").flex_1().min_h(0).overflow_y_scrollbar().gap(12).pt(10);panel.child(div().text_size(18).font_semibold().child("Project knowledge")).child(div().text_color(t.dim).child(this.error??(this.loading?"Reading repository…":"Select a document in the explorer. Counts describe inventory, not quality.")));for(const q of this.quick())panel.child(this.button(t,"overview-"+q.index,q.p,(_,cx)=>this.open(q,cx)));panel.child(this.activityView(t,cx));return root.child(panel);}
  const tools=h_flex().gap(5).items_center().child(this.button(t,"back","← Overview",(_,cx)=>this.publish({index:null,group:null},cx))).child(div().flex_1().truncate().text_color(t.muted).tooltip(f.p).child(f.p));
  for(const [mode,title] of [["preview","Preview"],["source","Source"],["outline","Outline"],["history","History"]])tools.child(this.button(t,"mode-"+mode,title,(_,cx)=>{if(mode==="history")this.historyFor(cx);else{this.mode=mode;this.section=null;cx.notify();}}));
  if(this.body!==null)tools.child(this.button(t,"copy","Copy",(_,cx)=>cx.write_to_clipboard(this.body)));
  root.child(tools);
  const panel=v_flex().id("knowledge-reader-"+f.index+"-"+this.mode+"-"+(this.section??"all")).flex_1().min_h(0).w_full().overflow_y_scrollbar().p(12).gap(8);
  if(this.body===null)panel.child(div().child("Loading…"));
  else if(this.mode==="history")panel.child(TextView.markdown("history-"+f.index,fence(this.history??"Reading history…")).raw_html(false).selectable(true).scrollable(false).text_size(13));
  else if(this.mode==="outline"){const hs=headings(this.body);panel.child(div().font_semibold().child("Document outline"));if(!hs.length)panel.child(div().text_color(t.dim).child("No Markdown headings."));for(const h of hs)panel.child(div().id("heading-"+h.line).pl(8+12*(h.level-1)).py(6).cursor_pointer().text_color(t.accent).on_click((_,cx)=>{this.mode="preview";this.section=h.line;cx.notify();}).child(h.title));}
  else {let content=this.body;if(this.section!==null&&this.mode==="preview"){const hs=headings(content),at=hs.findIndex(h=>h.line===this.section),end=hs.slice(at+1).find(h=>h.level<=hs[at]?.level)?.line;content=content.split("\n").slice(this.section,end).join("\n");panel.child(this.button(t,"full-doc","Show full document",(_,cx)=>{this.section=null;cx.notify();}));}panel.child(TextView.markdown("doc-"+f.index+"-"+this.mode+"-"+(this.section??"all"),this.mode==="source"||!markdown(f.p)?fence(content):content).raw_html(false).selectable(true).scrollable(false).text_size(14));}
  return root.child(panel);
 }
 render(cx){const t=theme();return this.explorer?this.tree(t,cx):this.reader(t,cx);}
}
