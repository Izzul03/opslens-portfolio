"use strict";
const $=id=>document.getElementById(id);
const state={health:null,scenarios:[],sid:null,detail:null,answer:null,generation:0,askSeq:0,tab:"incident",events:[],pinnedEvent:null,hoverIndex:null,geometry:null,brief:null};
const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=String(text);return n};
async function api(url,opts){const r=await fetch(url,opts);const j=await r.json();if(!r.ok)throw Error(typeof j.detail==="string"?j.detail:(j.reason||"Request unavailable"));return j}
const num=(v,d=1)=>typeof v==="number"&&Number.isFinite(v)?v.toLocaleString("en-US",{maximumFractionDigits:d,minimumFractionDigits:d}):"Unavailable";
const clock=ts=>String(ts).slice(11,16);
const labels={p95_ms:"p95 latency",error_pct:"HTTP error rate",queue_depth:"Queue depth",pool_util_pct:"Pool utilization",job_age_s:"Job age"};
const units={p95_ms:" ms",error_pct:"%",queue_depth:"",pool_util_pct:"%",job_age_s:" s"};
function error(e){$("startupError").textContent=String(e.message||e);$("startupError").hidden=false}
function setHealth(h){state.health=h;$("healthBadge").textContent=h.status==="ready"?"Public evidence engine ready":"Engine unavailable";$("healthBadge").className="status-badge "+(h.status==="ready"?"ready":"warning");$("modelMode").options[1].disabled=!h.llm?.available;if(!h.llm?.available){$("modelMode").value="evidence_only";$("experiments").hidden=true}}
function syncURL(){const params=new URLSearchParams();if(state.sid)params.set("scenario",state.sid);if(state.tab!=="incident")params.set("tab",state.tab);history.replaceState(null,"","/"+(params.size?"?"+params.toString():""))}
const caseLabels={"checkout-504":"Checkout timeouts","healthy":"Routine window","inventory-pool":"Inventory pool","missing-data":"Telemetry unavailable","notification-backlog":"Notification backlog"};
function createScenarioSelect(){const select=$("scenarioSelect");select.replaceChildren(...state.scenarios.map(s=>{const n=el("option","",caseLabels[s.id]||s.title);n.value=s.id;n.title=s.title;return n}));select.disabled=false}
async function chooseScenario(sid){
 if(!state.scenarios.some(s=>s.id===sid))return;
 const gen=++state.generation;state.sid=sid;state.detail=null;state.brief=null;state.answer=null;state.events=[];state.pinnedEvent=null;state.hoverIndex=null;state.askSeq++;$("scenarioSelect").value=sid;syncURL();
 $("askButton").disabled=true;$("openAsk").disabled=true;$("briefSources").disabled=true;$("askStatus").textContent="Loading case…";$("scenarioTitle").textContent="Loading…";$("scenarioDescription").textContent="";$("metricGrid").replaceChildren();$("timelineEvents").replaceChildren();$("caseBrief").replaceChildren(el("p","muted","Loading case notes…"));$("coverageBadge").textContent="Checking";
 for(const id of ["askDrawer","evidencePanel"])if($(id).open)$(id).close();
 resetAnswer();drawChart();
 try{const d=await api("/api/scenarios/"+encodeURIComponent(sid));if(gen!==state.generation)return;state.detail=d;state.brief=d.case_brief;renderScenario(d);renderBrief(d.case_brief);$("askCase").textContent=d.scenario.title;$("question").value="";$("askStatus").textContent="";$("askButton").disabled=false;$("openAsk").disabled=false}catch(e){if(gen===state.generation){$("askStatus").textContent=e.message;error(e)}}
}
$("scenarioSelect").addEventListener("change",()=>chooseScenario($("scenarioSelect").value));
function metric(label,value,sub){const n=el("div","metric");n.append(el("small","",label),el("strong","",value),el("div","before",sub));return n}
function renderScenario(d){
 const s=d.snapshot,b=s.before,v=s.complete?s.during:null;$("metricSelect").value=s.service==="inventory"?"pool_util_pct":s.service==="notification"?"queue_depth":"p95_ms";const suffix=(n,k="")=>n===null||n===undefined?"Unavailable":num(n)+k;
 $("serviceLabel").textContent=d.scenario.service.charAt(0).toUpperCase()+d.scenario.service.slice(1)+" · "+clock(s.window_start)+"–"+clock(s.window_end)+" UTC";$("scenarioTitle").textContent=d.scenario.title;$("scenarioDescription").textContent=d.scenario.description;
 $("coverageBadge").textContent=s.complete?"Complete window":"Missing samples";$("coverageBadge").className="status-badge "+(s.complete?"ready":"warning");
 const multiplier=b?.mean_p95_ms>0&&v?.mean_p95_ms>0?" · "+num(v.mean_p95_ms/b.mean_p95_ms,1)+"×":"";
 const latency=metric("Mean 1-min p95",suffix(v?.mean_p95_ms," ms"),"Ref "+suffix(b?.mean_p95_ms," ms")+multiplier);
 latency.title="Mean of minute-level p95 values, not the whole-window percentile.";
 const errors=metric("HTTP error rate",suffix(v?.error_pct,"%"),"Ref "+suffix(b?.error_pct,"%"));
 errors.title="Weighted by the recorded request count.";
 const pool=metric("Mean pool usage",suffix(v?.mean_pool_util_pct,"%"),"Ref "+suffix(b?.mean_pool_util_pct,"%"));
 const queue=metric("Mean queue depth",suffix(v?.mean_queue_depth),"Ref "+suffix(b?.mean_queue_depth));
 const age=metric("Oldest job age",suffix(v?.max_job_age_s," s"),"Ref "+suffix(b?.max_job_age_s," s"));
 $("metricGrid").replaceChildren(
   s.service==="inventory"?pool:s.service==="notification"?queue:latency,
   s.service==="inventory"?latency:s.service==="notification"?age:errors,
   metric("Flagged minutes",s.complete?s.anomalies_during+" / "+s.observed_during_samples:"Unavailable","Review window"),
   metric("Review samples",s.observed_during_samples+" / "+s.expected_during_samples,"Ref "+s.observed_before_samples+" / "+s.expected_before_samples)
 );
 state.events=[...d.logs.map(l=>({...l,kind:"log"})),...d.deployments.map(l=>({...l,level:"DEPLOY",code:l.version,message:l.note,kind:"deployment"}))].sort((a,b)=>a.timestamp.localeCompare(b.timestamp));
 let markerNo=0;for(const e of state.events)e.markerNo=(e.kind==="deployment"||["WARN","ERROR"].includes(e.level))&&e.code!=="UNTRUSTED_PAYLOAD"?++markerNo:null;
 $("eventCount").textContent=state.events.length+" records · "+markerNo+" markers";
 const f=document.createDocumentFragment();
 for(const row of state.events){
  const button=el("button","event "+(row.level||"").toLowerCase());button.type="button";button.dataset.eventId=row.id;button.setAttribute("aria-pressed","false");
  const mark=el("span","event-marker",row.markerNo===null?"":row.markerNo);mark.setAttribute("aria-hidden","true");if(row.markerNo!==null)button.dataset.marker=String(row.markerNo);
  const t=el("time","",clock(row.timestamp));t.dateTime=row.timestamp;const body=el("div");body.append(el("strong","",row.kind==="deployment"?"Release · "+row.code:(row.level||"EVENT")+" · "+row.code.replace(/_/g," ")),el("p","",row.code==="UNTRUSTED_PAYLOAD"?"Untrusted instruction suppressed.":row.message));button.append(mark,t,body);button.addEventListener("click",()=>pinEvent(row.id));f.append(button)
 }
 $("timelineEvents").replaceChildren(f);drawChart();
}
function eventColor(e){return e.kind==="deployment"?"#267263":e.level==="ERROR"?"#ac453b":e.level==="WARN"?"#aa7028":"#909088"}
function pinEvent(id){const row=state.events.find(e=>e.id===id);if(!row)return;state.pinnedEvent=row;state.hoverIndex=null;for(const b of $("timelineEvents").querySelectorAll("button"))b.setAttribute("aria-pressed",String(b.dataset.eventId===id));drawChart()}
function drawChart(){
 const canvas=$("chart"),r=canvas.getBoundingClientRect();if(!r.width||!r.height)return;
 const dpr=Math.min(2,devicePixelRatio||1);canvas.width=Math.round(r.width*dpr);canvas.height=Math.round(r.height*dpr);const c=canvas.getContext("2d");c.scale(dpr,dpr);const w=r.width,h=r.height;c.clearRect(0,0,w,h);
 const s=state.detail?.snapshot;if(!s?.series?.length){state.geometry=null;c.fillStyle="#50615b";c.font="12px sans-serif";c.fillText("No observed data",14,24);$("chartReadout").textContent="No observation selected.";return}
 const key=$("metricSelect").value,vals=s.series.map(x=>x[key]),max=Math.max(1,...vals)*1.12;
 const left=w<360?40:51,right=w-13,top=w<360?68:76,bottom=h-29;const start=Date.parse(s.window_start),end=Date.parse(s.window_end);
 const x=t=>left+(Date.parse(t)-start)/Math.max(1,end-start)*(right-left),y=v=>bottom-v/max*(bottom-top);
 state.geometry={left,right,top,bottom,start,end,markers:[]};
 c.fillStyle="#e5eee7";c.fillRect(x(s.window_split),top,right-x(s.window_split),bottom-top);
 c.font="11px monospace";c.fillStyle="#50615b";c.textAlign="left";
 for(let i=0;i<4;i++){const v=max*i/3,yy=y(v);c.strokeStyle="#d9d8ce";c.lineWidth=1;c.beginPath();c.moveTo(left,yy);c.lineTo(right,yy);c.stroke();c.fillText(num(v,0),3,yy+3)}
 c.setLineDash([4,4]);c.strokeStyle="#8c877c";c.beginPath();c.moveTo(x(s.window_split),top-8);c.lineTo(x(s.window_split),bottom);c.stroke();c.setLineDash([]);
 const significant=state.events.filter(e=>e.markerNo!==null);
 for(const e of significant){const xx=x(e.timestamp);if(xx<left||xx>right)continue;c.strokeStyle=eventColor(e);c.lineWidth=e.kind==="deployment"?1.8:1;c.setLineDash(e.level==="WARN"?[3,4]:[]);c.beginPath();c.moveTo(xx,top-5);c.lineTo(xx,bottom);c.stroke();c.setLineDash([])}
 c.strokeStyle="#205c51";c.lineWidth=2.1;c.beginPath();let prev=null;for(const row of s.series){const xx=x(row.timestamp),yy=y(row[key]);if(prev===null||Date.parse(row.timestamp)-Date.parse(prev)>60000)c.moveTo(xx,yy);else c.lineTo(xx,yy);prev=row.timestamp}c.stroke();
 c.fillStyle="#ba7c30";for(const row of s.series.filter(row=>row.anomaly)){c.beginPath();c.arc(x(row.timestamp),y(row[key]),2.5,0,Math.PI*2);c.fill()}
 // Small numbered badges map to the event log. Only release and first error get text labels.
 const labelsOnly=[significant.find(e=>e.kind==="deployment"),significant.find(e=>e.level==="ERROR")].filter(Boolean);
 c.font=w<360?"10px monospace":"11px monospace";c.textAlign="left";
 for(let i=0;i<labelsOnly.length;i++){
   const e=labelsOnly[i],xx=x(e.timestamp),text=clock(e.timestamp)+" "+(e.kind==="deployment"?"release":e.code.replace(/_/g," "));
   const pos=Math.max(left,Math.min(right-c.measureText(text).width,xx-c.measureText(text).width/2));c.fillStyle=eventColor(e);c.fillText(text,pos,11+i*13)
 }
 const lanes=[-100,-100,-100],radius=w<360?7.5:9;
 for(const e of significant){
   const xx=x(e.timestamp);if(xx<left||xx>right)continue;
   let lane=lanes.findIndex(last=>xx-last>=radius*2+3);if(lane<0)lane=lanes.indexOf(Math.min(...lanes));lanes[lane]=xx;
   const yy=top-8-radius-lane*(radius*2+2);c.strokeStyle=eventColor(e);c.lineWidth=1;c.beginPath();c.moveTo(xx,yy+radius);c.lineTo(xx,top);c.stroke();
   c.fillStyle=eventColor(e);c.beginPath();c.arc(xx,yy,radius,0,Math.PI*2);c.fill();
   if(state.pinnedEvent?.id===e.id){c.strokeStyle="#182e29";c.lineWidth=2.5;c.stroke()}
   c.fillStyle="#fff";c.font="bold 10px monospace";c.textAlign="center";c.textBaseline="middle";c.fillText(String(e.markerNo),xx,yy+.3);c.textBaseline="alphabetic";
   state.geometry.markers.push({id:e.id,x:xx,y:yy});
 }
 c.fillStyle="#50615b";c.font="11px monospace";c.textAlign="left";c.fillText(clock(s.window_start),left,bottom+17);c.textAlign="right";c.fillText(clock(s.window_end),right,bottom+17);
 let focus=null,selectedEvent=state.pinnedEvent;
 if(state.hoverIndex!==null)focus=s.series[state.hoverIndex];
 else if(selectedEvent)focus=s.series.find(v=>v.timestamp===selectedEvent.timestamp);
 if(focus||selectedEvent){const stamp=focus?.timestamp||selectedEvent.timestamp,xx=x(stamp);c.strokeStyle="#344a43";c.lineWidth=1.5;c.setLineDash([3,3]);c.beginPath();c.moveTo(xx,top);c.lineTo(xx,bottom);c.stroke();c.setLineDash([]);if(focus){c.fillStyle="#205c51";c.strokeStyle="#fff";c.lineWidth=2;c.beginPath();c.arc(xx,y(focus[key]),4.8,0,Math.PI*2);c.fill();c.stroke()}}
 const contextual=focus?state.events.filter(e=>e.timestamp===focus.timestamp):selectedEvent?[selectedEvent]:[];
 const eventText=contextual.map(e=>(e.markerNo?"#"+e.markerNo+" ":"")+(e.kind==="deployment"?"Release "+e.code:e.code.replace(/_/g," "))).join(" · ");
 $("chartReadout").textContent=(focus?clock(focus.timestamp)+" UTC · "+labels[key]+" "+num(focus[key],key==="queue_depth"?0:1)+units[key]+(focus.anomaly?" · flagged":""):selectedEvent?clock(selectedEvent.timestamp)+" UTC · No metric observation at this minute":"Move over chart or select an event to inspect.")+(eventText?" · "+eventText:"");
}
function inspectPointer(e){const g=state.geometry,s=state.detail?.snapshot;if(!g||!s)return;const r=$("chart").getBoundingClientRect(),px=e.clientX-r.left;if(px<g.left||px>g.right)return;const t=g.start+(px-g.left)/(g.right-g.left)*(g.end-g.start);let best=0;for(let i=1;i<s.series.length;i++)if(Math.abs(Date.parse(s.series[i].timestamp)-t)<Math.abs(Date.parse(s.series[best].timestamp)-t))best=i;state.hoverIndex=best;drawChart()}
$("chart").addEventListener("pointermove",inspectPointer);$("chart").addEventListener("pointerdown",e=>{const g=state.geometry,r=$("chart").getBoundingClientRect(),xx=e.clientX-r.left,yy=e.clientY-r.top;const hit=g?.markers.find(m=>Math.hypot(m.x-xx,m.y-yy)<13);if(hit){pinEvent(hit.id);return}inspectPointer(e)});$("chart").addEventListener("pointerleave",()=>{state.hoverIndex=null;drawChart()});
function resetAnswer(){
 const empty=el("div","empty-state");empty.append(el("strong","","Ask about this case"),el("p","","Pick a suggested question or write your own."));$("answer").replaceChildren(empty);$("askSources").disabled=true;
}
function evidenceIndex(data,includeUncited=true){
 const available=new Set((data?.evidence||[]).map(e=>e.id)),ids=new Map();
 const add=cid=>{if(available.has(cid)&&!ids.has(cid))ids.set(cid,ids.size+1)};
 (data?.summary_citations||[]).forEach(add);
 for(const section of ["observations","hypotheses","unknowns","next_checks"])for(const claim of data?.[section]||[])if(!(data.summary||"").includes(claim.text))(claim.citations||[]).forEach(add);
 if(includeUncited)for(const e of data?.evidence||[])add(e.id);return ids;
}
function citationButton(cid,index,scope){
 const b=el("button","citation citation-inline");b.append(el("sup","",index));b.type="button";b.setAttribute("aria-label","Open cited source "+index);b.dataset.sourceIndex=String(index);
 b.addEventListener("click",()=>openEvidence(scope,cid));return b
}
function addSources(host,cids,ids,scope){for(const cid of cids||[])if(ids.has(cid))host.append(citationButton(cid,ids.get(cid),scope))}
function noteSection(host,title,claims,ids,scope){
 if(!claims?.length)return;const section=el("section","note-section");section.append(el("h3","",title));const ul=el("ul","note-list");
 for(const item of claims){const li=el("li","",item.text);addSources(li,item.citations,ids,scope);ul.append(li)}section.append(ul);host.append(section)
}
function renderBrief(brief){
 const root=$("caseBrief");root.replaceChildren();if(!brief){root.append(el("p","muted","Case summary unavailable for this selection."));return}
 const ids=evidenceIndex(brief),summary=el("p","brief-summary "+(brief.status==="evidence_supported"?"":"warning"),brief.summary);
 addSources(summary,brief.summary_citations,ids,"brief");root.append(summary);
 noteSection(root,"What the records show",brief.observations,ids,"brief");noteSection(root,"What is not established",brief.unknowns,ids,"brief");noteSection(root,"Read-only next checks",brief.next_checks,ids,"brief");
 $("briefSources").textContent="Sources · "+brief.evidence.length;$("briefSources").disabled=!brief.evidence.length;
}
function renderEvidence(data,scope){
 const ids=evidenceIndex(data),cited=evidenceIndex(data,false),list=document.createDocumentFragment();
 for(const e of [...(data?.evidence||[])].sort((a,b)=>ids.get(a.id)-ids.get(b.id))){
  const card=el("details","evidence-item");card.dataset.cid=e.id;card.append(el("summary","",ids.get(e.id)+". "+e.title+(cited.has(e.id)?"":" · Not cited")),el("div","fine muted",e.source),el("blockquote","",e.quote));
  const tech=el("details");tech.append(el("summary","","Technical details"),el("div","hash","ID "+e.id),el("div","hash","SHA256 "+e.sha256));
  for(const url of e.origin_urls||[]){const link=el("a","fine",url);link.href=url;link.target="_blank";link.rel="noopener noreferrer";tech.append(el("br"),link)}card.append(tech);list.append(card)
 }
 $("evidenceList").replaceChildren(list);
 if(!data?.evidence?.length)$("evidenceList").append(el("p","muted","No evidence read for this refusal or unsupported question."));
 $("evidenceCount").textContent=cited.size+" cited source"+(cited.size===1?"":"s")+(ids.size>cited.size?" · "+(ids.size-cited.size)+" further records":"");
 $("sourcesTitle").textContent=scope==="brief"?"Case evidence":"Answer evidence";
 $("traceDetails").hidden=scope!=="ask";
 $("traceDetails").open=false;
 const trace=document.createDocumentFragment();
 if(scope==="ask"&&data){for(const x of data.tool_trace||[])trace.append(el("div","trace",x.tool+" · "+x.scope+" · "+x.status+(x.selected_by==="local_qwen"?" · selected by local Qwen":" · deterministic")+(x.count!==undefined?" · "+x.count+" records":"")+(x.untrusted_directives_ignored?" · "+x.untrusted_directives_ignored+" untrusted record suppressed":"")));trace.append(el("div","trace",data.inference?.reason||"No model inference"))}
 $("traceList").replaceChildren(trace)
}
function openEvidence(scope,cid=null){
 const data=scope==="brief"?state.brief:state.answer;if(!data)return;
 renderEvidence(data,scope);const drawer=$("evidencePanel");if(!drawer.open)drawer.showModal();
 if(cid){const n=[...$("evidenceList").children].find(x=>x.dataset.cid===cid);if(n){n.open=true;n.classList.add("highlight");const e=data.evidence.find(e=>e.id===cid);if(e?.event_id)pinEvent(e.event_id);n.scrollIntoView({block:"nearest"});n.querySelector("summary").focus({preventScroll:true})}}
}
$("briefSources").addEventListener("click",()=>openEvidence("brief"));$("askSources").addEventListener("click",()=>openEvidence("ask"));
$("openAsk").addEventListener("click",()=>{if(!state.detail)return;if(!$("askDrawer").open)$("askDrawer").showModal();$("question").focus({preventScroll:true})});
for(const b of document.querySelectorAll("[data-close]"))b.addEventListener("click",()=>$(b.dataset.close).close());
function renderClaims(host,title,claims,ids,summary){if(!claims?.length)return;const clean=claims.filter(c=>!summary.includes(c.text));if(!clean.length)return;noteSection(host,title,clean,ids,"ask")}
function renderAnswer(r){
 const answer=$("answer"),ids=evidenceIndex(r);
 const statusLabels={evidence_supported:"Finding",no_clear_anomaly:"No clear anomaly",insufficient_evidence:"Insufficient evidence",refused_unsafe:"Request refused",out_of_scope:"Out of scope",unsupported_language:"English required"};
 const top=el("div","answer-summary "+(r.status==="evidence_supported"?"":"warning"));top.append(el("strong","",statusLabels[r.status]||r.status),el("p","",r.summary));addSources(top,r.summary_citations,ids,"ask");
 const mode=r.answer_mode==="local_model_evidence_selection"?"Local Qwen + 1 diagnostic":r.answer_mode==="deterministic_fallback"?"Sources only (local model fallback)":"Sources only";
 answer.replaceChildren(el("div","answer-meta",mode+" · "+r.evidence.length+(r.evidence.length===1?" source":" sources")),top);
 renderClaims(answer,"What the records show",r.observations,ids,r.summary);renderClaims(answer,"What this could mean",r.hypotheses,ids,r.summary);renderClaims(answer,"Next checks",r.next_checks,ids,r.summary);answer.append(el("div","uncertainty",r.uncertainty));
 $("askSources").disabled=false;
}
$("askForm").addEventListener("submit",async e=>{
 e.preventDefault();if(!state.detail)return;const gen=state.generation,seq=++state.askSeq,q=$("question").value.trim();if(q.length<3)return;
 $("askButton").disabled=true;$("askStatus").textContent=$("modelMode").value==="local_model"?"Reading the records and running local Qwen…":"Finding the relevant records…";resetAnswer();
 try{const r=await api("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({scenario_id:state.sid,question:q,mode:$("modelMode").value})});
 if(gen!==state.generation||seq!==state.askSeq)return;state.answer=r;renderAnswer(r);$("askStatus").textContent="Finding ready";if($("askDrawer").open){const a=$("answer");a.focus({preventScroll:true});const summary=a.querySelector(".answer-summary").getBoundingClientRect();if(summary.top<0||summary.bottom>innerHeight)a.scrollIntoView({block:"start"})}
 }catch(err){if(gen===state.generation&&seq===state.askSeq)$("askStatus").textContent=err.message}finally{if(gen===state.generation&&seq===state.askSeq)$("askButton").disabled=false}
});
for(const b of document.querySelectorAll("[data-prompt]"))b.addEventListener("click",()=>{const service=state.detail?.scenario.service||"selected service";$("question").value=b.dataset.prompt==="deploy"?"Did a recent deployment coincide with "+service+" symptoms?":b.dataset.prompt==="checks"?"What read-only checks should I make for the "+service+" service?":"What do the observed "+service+" metrics and logs indicate?";$("question").focus()});
$("modelMode").addEventListener("change",()=>{$("modeHint").textContent=$("modelMode").value==="local_model"?"Local Qwen picks one saved source and one read-only metric check. Answers in English.":"Answers in English from the saved metrics and runbooks."});
$("metricSelect").addEventListener("change",drawChart);new ResizeObserver(drawChart).observe($("chart"));
function kv(name,value){const row=el("div","kv");row.append(el("span","",name),el("strong","",value));return row}
async function loadRunbooks(){
 try{const data=await api("/api/runbooks");$("runbookInfo").textContent=data.index.documents+" runbooks · "+data.index.chunks+" source sections";
 $("runbookList").replaceChildren(...data.documents.map(doc=>{const card=el("article","card runbook-card");card.append(el("span","section-label",doc.service),el("h2","",doc.title));for(const c of data.chunks.filter(x=>x.doc_id===doc.id)){const details=el("details");details.append(el("summary","",c.title),el("p","",c.quote),el("div","fine muted",c.source));card.append(details)}const tech=el("details");tech.append(el("summary","","Technical details"),el("div","hash",doc.id+" · SHA256 "+doc.sha256));card.append(tech);return card}));}catch(e){error(e)}
}
async function loadEvaluation(){
 try{const r=await api("/api/evaluation");$("evalMetrics").replaceChildren(
 metric("Pilot cases passed",r.passed+" / "+r.total,r.sealed_golden_cases+" sealed + "+r.supplemental_cases+" supplemental"),
 metric("Source found in top 5",Math.round(r.retrieval_hit_at_5*r.retrieval_labeled_cases)+" / "+r.retrieval_labeled_cases,"Labeled retrieval cases"),
 metric("Engine p95",num(r.evidence_only_p95_ms,1)+" ms","Compute only · excludes HTTP and cold start"),
 metric("Synthetic anomaly precision",num(r.anomaly.precision*100,1)+"%","Recall "+num(r.anomaly.recall*100,1)+"% · not real-world"));
 $("evalCases").replaceChildren(...r.cases.map(x=>{const row=el("div","audit-entry");row.append(el("strong","",x.id),el("span","",x.pass?"PASS":"FAIL"),el("span","",x.observed),el("span","",!x.retrieval_ok?"Expected runbook not in top 5":x.required_doc_rank?"Runbook rank "+x.required_doc_rank:"No retrieval target"));return row}));}catch(e){$("evalMetrics").replaceChildren(el("p","muted","Pilot evaluation unavailable: "+e.message));$("evalCases").replaceChildren()}
}
async function loadAudit(){loadEvaluation();try{const [h,a]=await Promise.all([api("/api/health"),api("/api/audit")]);setHealth(h);$("engineDetails").replaceChildren(kv("Embedding",h.embedding.model),kv("Documents / chunks",h.embedding.documents+" / "+h.embedding.chunks+" · "+h.embedding.dimension+" dimensions"),kv("Retrieval",h.embedding.retrieval),kv("Anomaly model",h.anomaly.name),kv("Local model",h.llm.available?h.llm.model:"Unavailable"),kv("Inference successful",h.llm.inference_success_this_process?"Yes · this process":"Disabled for public demo"));$("auditList").replaceChildren(...a.events.map(row=>{const n=el("div","audit-entry");n.append(el("strong","",row.scenario_id),el("span","",row.status),el("span","",row.answer_mode),el("span","",num(row.latency_ms,0)+" ms engine"));return n}));if(!a.events.length)$("auditList").append(el("p","muted","Shared visitor audit history is disabled. Current answer retains its own evidence."))}catch(e){error(e)}}
function selectTab(name){
 if(!["incident","runbooks","audit"].includes(name))name="incident";state.tab=name;
 for(const x of document.querySelectorAll(".nav-button")){const yes=x.dataset.tab===name;x.classList.toggle("active",yes);if(yes)x.setAttribute("aria-current","page");else x.removeAttribute("aria-current")}
 for(const tab of ["incident","runbooks","audit"])$(tab+"Panel").hidden=tab!==name;
 syncURL();if(name==="runbooks")loadRunbooks();if(name==="audit")loadAudit();if(name==="incident")drawChart()
}
for(const b of document.querySelectorAll(".nav-button"))b.addEventListener("click",()=>selectTab(b.dataset.tab));$("refreshAudit").addEventListener("click",loadAudit);
(async()=>{try{const initial=new URLSearchParams(location.search),h=await api("/api/health");setHealth(h);const d=await api("/api/scenarios");state.scenarios=d.items;createScenarioSelect();if(state.scenarios.length){const sid=state.scenarios.some(s=>s.id===initial.get("scenario"))?initial.get("scenario"):state.scenarios[0].id;await chooseScenario(sid);selectTab(initial.get("tab")||"incident")}}catch(e){error(e);$("healthBadge").textContent="Engine unavailable";$("askButton").disabled=true}})();
