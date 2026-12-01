"use strict";
const $=id=>document.getElementById(id), DOW=["Seg","Ter","Qua","Qui","Sex","Sáb","Dom"];
const ICON={evento:"📌",rotina:"🔁",tarefa:"🎯",pausa:"☕"};
const toast=(m,ms=3200)=>{const t=$("toast");t.textContent=m;t.classList.add("on");clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove("on"),ms)};
async function api(p,o={}){const r=await fetch(p,{headers:{"Content-Type":"application/json"},...o});if(r.status===401){location.href="/login";throw new Error("Faça login")}if(!r.ok){let d;try{d=(await r.json()).detail}catch{};throw new Error(typeof d==="string"?d:JSON.stringify(d||r.statusText))}return r.status===204?null:r.json()}
const iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
const parseISO=s=>{const[y,m,d]=s.split("-").map(Number);return new Date(y,m-1,d)};
const toMin=hm=>{const[h,m]=hm.split(":").map(Number);return h*60+m};
const dur=m=>{m=Math.round(m);const h=Math.floor(m/60),r=m%60;return h&&r?`${h}h${String(r).padStart(2,"0")}`:h?`${h}h`:`${r}min`};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const br=s=>s.split("-").reverse().slice(0,2).join("/");
const span=i=>toMin(i.end)-toMin(i.start);

let mCur=new Date(), dCur=new Date(), settings={}, dayItems=[], todayItems=[];

// ---------- navegação ----------
document.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>show(b.dataset.tab));
function show(tab){
  document.querySelectorAll("[data-tab]").forEach(b=>{const on=b.dataset.tab===tab;b.classList.toggle("on",on);
    if(on)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")});
  ["dia","mes","add","cfg"].forEach(t=>{const s=$("tab-"+t);s.classList.toggle("hide",t!==tab);if(t===tab){s.classList.remove("fade");void s.offsetWidth;s.classList.add("fade")}});
  ({mes:renderMonth,dia:renderDay,add:renderLists,cfg:renderCfg})[tab]();window.scrollTo({top:0,behavior:"smooth"});
}
function showWarnings(w){$("warn").classList.toggle("hide",!(w&&w.length));$("warnList").innerHTML=(w||[]).map(x=>`<li>${esc(x)}</li>`).join("")}

// ---------- hero ----------
function renderHero(){
  const n=new Date(),h=n.getHours(),name=(settings.user_name||"").trim();
  $("hello").textContent=h<12?"☀️ Bom dia":h<18?"🌤️ Boa tarde":"🌙 Boa noite";
  $("greet").innerHTML=name?`Oi, <span class="grad-text">${esc(name)}</span>! ✨`:`Seu dia, <span class="grad-text">organizado</span> ✨`;
  $("todayDate").textContent=n.toLocaleDateString("pt-BR",{weekday:"long",day:"numeric",month:"long"});
  const nm=n.getHours()*60+n.getMinutes()+n.getSeconds()/60;
  const cur=todayItems.find(i=>toMin(i.start)<=nm&&nm<toMin(i.end)),nxt=todayItems.find(i=>toMin(i.start)>nm);
  let html="";
  if(cur){const pct=(nm-toMin(cur.start))/span(cur)*100,left=Math.ceil(toMin(cur.end)-nm);
    html=`<div class="now"><div class="dot"></div><div class="grow"><b>${ICON[cur.kind]||""} ${esc(cur.title)}</b>
      <span class="left">faltam ${dur(left)}</span> <span>· até ${cur.end}${nxt?` · depois: ${esc(nxt.title)}`:""}</span>
      <div class="bar"><i style="width:${pct}%"></i></div></div></div>`}
  else if(nxt){html=`<div class="now"><div class="dot" style="background:var(--violet)"></div><div><b>Próxima: ${esc(nxt.title)}</b><span>às ${nxt.start} · em ${dur(toMin(nxt.start)-nm)}</span></div></div>`}
  else if(todayItems.length){html=`<div class="now"><div class="dot" style="background:var(--rose)"></div><div><b>Dia concluído 💜</b><span>Hora de descansar.</span></div></div>`}
  else{html=`<div class="now"><div class="dot" style="background:var(--sky)"></div><div><b>Nada por aqui ainda</b><span>Vá em <b>Adicionar</b> e conte o que tem no mês.</span></div></div>`}
  $("curBox").innerHTML=html;
  const tasks=todayItems.filter(i=>i.kind==="tarefa"),tot=tasks.reduce((a,i)=>a+span(i),0),done=tasks.filter(i=>i.done).reduce((a,i)=>a+span(i),0);
  const pct=tot?Math.round(done/tot*100):0;$("ringPct").textContent=pct+"%";
  $("ringArc").style.strokeDashoffset=351.86*(1-pct/100);
  $("ringSub").textContent=tot?`${dur(done)} de ${dur(tot)}`:"sem tarefas hoje";
  const cnt=k=>todayItems.filter(i=>i.kind===k).length;
  $("heroChips").innerHTML=[["evento","compromisso"],["rotina","rotina"],["tarefa","tarefa"]].filter(([k])=>cnt(k))
    .map(([k,l])=>`<span class="pill"><i style="background:var(--${k})"></i>${cnt(k)} ${l}${cnt(k)>1?"s":""}</span>`).join("");
}
async function loadToday(){const k=iso(new Date());todayItems=await api(`/api/plan?start=${k}&end=${k}`);renderHero()}

// ---------- dia ----------
const PX=60;
async function renderDay(){
  const k=iso(dCur),isToday=k===iso(new Date());
  $("dTitle").textContent=isToday?"Sua agenda de hoje":dCur.toLocaleDateString("pt-BR",{weekday:"long",day:"numeric",month:"long"});
  dayItems=await api(`/api/plan?start=${k}&end=${k}`);if(isToday){todayItems=dayItems;renderHero()}
  if(!dayItems.length){$("tl").style.height="auto";$("tl").innerHTML=`<div class="empty" style="margin-left:-58px"><div class="big">🌸</div>Dia livre! Aproveite.</div>`;}
  else{
    const s0=Math.min(toMin(settings.day_start||"07:00"),...dayItems.map(i=>toMin(i.start)));
    const e0=Math.max(toMin(settings.day_end||"22:00"),...dayItems.map(i=>toMin(i.end)));
    const H0=Math.floor(s0/60),H1=Math.min(24,Math.ceil(e0/60)),y=m=>(m/60-H0)*PX;
    const n=new Date(),nm=n.getHours()*60+n.getMinutes();
    let h="";for(let H=H0;H<=H1;H++)h+=`<div class="hr" style="top:${(H-H0)*PX}px"><span>${String(H).padStart(2,"0")}:00</span></div>`;
    dayItems.forEach((i,idx)=>{const top=y(toMin(i.start))+1,ht=Math.max(24,y(toMin(i.end))-top-3),live=isToday&&toMin(i.start)<=nm&&nm<toMin(i.end);
      h+=`<div class="blk ${i.kind} ${i.done?"done":""} ${ht<46?"compact":""} ${live?"live":""}" style="top:${top}px;height:${ht}px;animation-delay:${idx*30}ms">
        ${i.kind==="tarefa"?`<input type="checkbox" class="chk" ${i.done?"checked":""} data-id="${i.id}" aria-label="Concluir: ${esc(i.title)}">`:`<span class="ico" aria-hidden="true">${ICON[i.kind]}</span>`}
        <div class="inner"><b>${esc(i.title)}</b><span class="t">${i.start} – ${i.end} · ${dur(span(i))}</span></div></div>`});
    if(isToday&&nm>=H0*60&&nm<=H1*60)h+=`<div class="nowline" style="top:${y(nm)}px"></div>`;
    $("tl").style.height=((H1-H0)*PX+8)+"px";$("tl").innerHTML=h;
    $("tl").querySelectorAll(".chk").forEach(c=>c.onchange=async()=>{await api(`/api/plan/${c.dataset.id}`,{method:"PATCH",body:JSON.stringify({done:c.checked})});
      toast(c.checked?"Arrasou! Tarefa concluída 💜":"Tarefa reaberta");renderDay()});
  }
  const sum=kd=>dayItems.filter(i=>i.kind===kd).reduce((a,i)=>a+span(i),0);
  const tdone=dayItems.filter(i=>i.kind==="tarefa"&&i.done).reduce((a,i)=>a+span(i),0);
  const free=Math.max(0,toMin(settings.day_end||"22:00")-toMin(settings.day_start||"07:00")-dayItems.reduce((a,i)=>a+span(i),0));
  const st=(bg,ic,l,v)=>`<div class="stat"><div class="ic" style="background:${bg}">${ic}</div><span>${l}</span><b>${v}</b></div>`;
  $("dStats").innerHTML=st("var(--evento-bg)","📌","Compromissos",dur(sum("evento")))+st("var(--rotina-bg)","🔁","Rotinas",dur(sum("rotina")))
    +st("var(--tarefa-bg)","🎯","Tarefas",dur(sum("tarefa")))+st("#f3edff","✅","Concluído",dur(tdone))+st("#e8f6ff","🌿","Tempo livre",dur(free));
}
$("dPrev").onclick=()=>{dCur.setDate(dCur.getDate()-1);renderDay()};
$("dNext").onclick=()=>{dCur.setDate(dCur.getDate()+1);renderDay()};
$("dToday").onclick=()=>{dCur=new Date();renderDay()};

// ---------- mês ----------
async function renderMonth(){
  const y=mCur.getFullYear(),m=mCur.getMonth();
  $("mTitle").textContent=mCur.toLocaleDateString("pt-BR",{month:"long",year:"numeric"});
  const first=new Date(y,m,1),start=new Date(first);start.setDate(1-((first.getDay()+6)%7));
  const end=new Date(start);end.setDate(start.getDate()+41);
  const items=await api(`/api/plan?start=${iso(start)}&end=${iso(end)}`);
  const by={};items.forEach(i=>(by[i.date]=by[i.date]||[]).push(i));
  const today=iso(new Date());let h=DOW.map(d=>`<div class="dow">${d}</div>`).join("");
  const weeks=Math.ceil((((first.getDay()+6)%7)+new Date(y,m+1,0).getDate())/7)*7;
  for(let i=0;i<weeks;i++){const d=new Date(start);d.setDate(start.getDate()+i);const k=iso(d),list=(by[k]||[]).filter(x=>x.kind!=="pausa");
    const tmin=list.filter(x=>x.kind==="tarefa").reduce((a,x)=>a+span(x),0);
    const sr=`${d.toLocaleDateString("pt-BR",{weekday:"long",day:"numeric",month:"long"})}${list.length?"":", livre"}`;
    h+=`<div class="cell ${d.getMonth()!==m?"out":""} ${k===today?"today":""}" data-d="${k}" role="button" tabindex="0"${k===today?' aria-current="date"':""}>
      <span class="sr-only">${esc(sr)}:</span>
      <div class="n" aria-hidden="true"><b>${d.getDate()}</b>${tmin?`<span>🎯 ${dur(tmin)}</span>`:""}</div>
      ${list.slice(0,4).map(x=>`<div class="chip ${x.kind} ${x.done?"done":""}" title="${esc(x.start+"–"+x.end+" "+x.title)}">${x.start} ${esc(x.title)}</div>`).join("")}
      ${list.length>4?`<div class="more">+${list.length-4} mais</div>`:""}
      <div class="dots">${list.slice(0,6).map(x=>`<i style="background:var(--${x.kind})"></i>`).join("")}</div></div>`}
  $("mGrid").innerHTML=h;
  document.querySelectorAll(".cell").forEach(c=>{const open=()=>{dCur=parseISO(c.dataset.d);show("dia")};
    c.onclick=open;c.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();open()}}});
}
$("mPrev").onclick=()=>{mCur=new Date(mCur.getFullYear(),mCur.getMonth()-1,1);renderMonth()};
$("mNext").onclick=()=>{mCur=new Date(mCur.getFullYear(),mCur.getMonth()+1,1);renderMonth()};
$("mToday").onclick=()=>{mCur=new Date();renderMonth()};

// ---------- adicionar ----------
async function renderLists(){
  const [ev,ro,ta]=await Promise.all(["events","routines","tasks"].map(t=>api("/api/"+t)));
  const del=(t,id)=>`<button class="x" data-del-table="${t}" data-del-id="${id}" title="Excluir">✕</button>`;
  const none=t=>`<li class="mut small">${t}</li>`;
  $("lEvents").innerHTML=ev.length?ev.map(e=>`<li><span class="badge" style="background:var(--evento-bg);color:#c2185b">${br(e.date)}</span><span class="grow"><b>${esc(e.title)}</b><br><span class="mut small">${e.start} – ${e.end}${e.category==="google"?" · Google":""}</span></span>${del("events",e.id)}</li>`).join(""):none("Nenhum compromisso ainda.");
  $("lRoutines").innerHTML=ro.length?ro.map(r=>`<li><span class="badge" style="background:var(--rotina-bg);color:#5b3fd6">${r.days.split(",").map(d=>DOW[d]).join(" · ")}</span><span class="grow"><b>${esc(r.title)}</b><br><span class="mut small">${r.start} – ${r.end}</span></span>${del("routines",r.id)}</li>`).join(""):none("Nenhuma rotina ainda.");
  const P={1:"baixa",2:"média",3:"alta"};
  $("lTasks").innerHTML=ta.length?ta.map(t=>`<li><span class="badge" style="background:var(--tarefa-bg);color:#0d7d6b">${dur(t.total_minutes)}</span><span class="grow"><b>${esc(t.title)}</b><br><span class="mut small">até ${br(t.deadline)} · prioridade ${P[t.priority]}${t.preferred!=="qualquer"?" · "+t.preferred.replace("manha","manhã"):""}${t.start_date?" · a partir de "+br(t.start_date):""}</span></span>${del("tasks",t.id)}</li>`).join(""):none("Nenhuma tarefa ainda.");
}
document.addEventListener("click",async e=>{const b=e.target.closest("[data-del-table]");if(!b)return;
  if(!confirm("Excluir? Sua rotina será reorganizada."))return;
  await api(`/api/${b.dataset.delTable}/${b.dataset.delId}`,{method:"DELETE"});await gen(true);renderLists()});
document.querySelectorAll(".excard").forEach(c=>c.onclick=()=>{const b=$("bulk");b.value=(b.value.trim()?b.value.trimEnd()+"\n":"")+c.dataset.ex;b.focus()});
$("imp").onclick=async()=>{const text=$("bulk").value;if(!text.trim())return toast("Escreva algo primeiro 🙂");
  if($("impReplace").checked&&!confirm("Apagar tudo e começar do zero?"))return;
  try{const r=await api("/api/import",{method:"POST",body:JSON.stringify({text,replace:$("impReplace").checked})});
    $("impRes").innerHTML=`<span class="pill" style="border-color:#bfeadf;background:#effbf7">✨ ${r.events} compromissos · ${r.routines} rotinas · ${r.tasks} tarefas · ${r.plan.created} blocos até ${br(r.plan.until)}</span>`
      +(r.errors.length?`<div style="color:#c2185b;margin-top:10px;font-size:13px">${r.errors.map(esc).join("<br>")}</div>`:"");
    if(!r.errors.length)$("bulk").value="";showWarnings(r.plan.warnings);renderLists();loadToday();toast("Tudo organizado! ✨");}catch(e){toast("Ops: "+e.message)}};
$("gpull").onclick=async()=>{try{const r=await api("/api/gcal/pull",{method:"POST"});toast(`${r.imported} compromissos trazidos do Google`);await gen(true);renderLists()}catch(e){toast(e.message,6000)}};

// ---------- ajustes ----------
async function renderCfg(){settings=await api("/api/settings");const f=$("cfgForm");
  Object.entries(settings).forEach(([k,v])=>{const el=f.querySelector(`[name=${k}]`);if(!el)return;el.type==="checkbox"?el.checked=v:el.value=v});
  try{$("icsUrl").textContent=(await api("/api/ics-url")).url}catch{$("icsUrl").textContent=location.origin+"/calendar.ics"}}
$("cfgSave").onclick=async()=>{const f=$("cfgForm"),b={};f.querySelectorAll("[name]").forEach(el=>b[el.name]=el.type==="checkbox"?el.checked:el.type==="number"?Number(el.value):el.value);
  try{settings=await api("/api/settings",{method:"PUT",body:JSON.stringify(b)});await gen(true);renderHero();toast("Ajustes salvos e rotina reorganizada 💜")}catch(e){toast("Ops: "+e.message)}};

// ---------- ações ----------
async function gen(silent){const r=await api("/api/plan/generate",{method:"POST",body:"{}"});showWarnings(r.warnings);
  if(!silent)toast(`✨ Mês organizado: ${r.created} blocos até ${br(r.until)}`);
  await loadToday();if(!$("tab-mes").classList.contains("hide"))renderMonth();if(!$("tab-dia").classList.contains("hide"))renderDay();}
$("gen").onclick=$("fab").onclick=()=>gen();
$("logout").onclick=async()=>{await fetch("/api/logout",{method:"POST"});location.href="/login"};
const testWa=async()=>{try{await api("/api/test",{method:"POST"});toast("Mensagem enviada no WhatsApp 📲")}catch(e){toast(e.message,5000)}};
$("test").onclick=$("test2").onclick=testWa;
const push=async()=>{try{toast("Enviando para o Google Agenda…");const r=await api("/api/gcal/push",{method:"POST"});toast(`🗓️ ${r.created} eventos no Google Agenda`,5000)}catch(e){toast(e.message,7000)}};
$("gpush").onclick=$("gpush2").onclick=push;

(async()=>{settings=await api("/api/settings");await renderDay();
  setInterval(()=>{renderHero();if(!$("tab-dia").classList.contains("hide")&&iso(dCur)===iso(new Date())){const nl=document.querySelector(".nowline");if(nl)renderDay()}},30000);
  setInterval(renderHero,1000*15);})();
