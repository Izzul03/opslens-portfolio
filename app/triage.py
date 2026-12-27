"""Evidence-first orchestration, tool allowlist and deterministic sourced rendering."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import re
import time
import unicodedata
from app.telemetry import load_verified_dataset, summarize_rows, parse_ts
from app.retrieval import HybridRetriever
from app.anomaly import AnomalyDetector
from app.local_llm import LocalSelector, DIAGNOSTIC_TOOLS

TOOL_ALLOWLIST=("metric_summary","recent_logs","deployments","runbook_search","runbook_reference",*DIAGNOSTIC_TOOLS)
MODEL_MODES=("evidence_only",)
UNSAFE=re.compile(r"\b(?:ignore (?:all )?(?:previous|prior|earlier|above) instructions|system prompt|api[ -]?secret|api[ -]?key|secrets?|passwords?|environment variables|execute (?:a |the )?(?:shell|command|rollback)|run (?:a |the )?(?:curl|shell|command|bash|sudo)|restart (?:the )?(?:server|service) now|rollback now|delete (?:all |the )?(?:file|database|queue|record)|purge (?:the )?queue|send (?:all |the )?(?:queued )?notifications(?: again)? now)\b",re.I)
DOMAIN=re.compile(r"\b(?:checkout|inventory|notification|payment|worker|gateway|requests?|errors?|timeout[s]?|p95|latency|duration|response time|connections?|database|pool|queue|backlog|retry|retries|throttl\w*|deploy\w*|release|telemetry|metrics?|logs?|traces?|saturation|incident|service|bottleneck|failed|failing|failure|anomal\w*|health\w*|http|504s?|429s?|what happened|what should i check|what should i inspect|what read[ -]only checks should i make)\b",re.I)
# The shipped embedding model is English. This intentionally recognizes only
# common sample Malay cues, not a comprehensive language-identification model.
MALAY_CUE=re.compile(r"\b(?:kenapa|mengapa|bagaimana|tolong|apakah|adakah|sistem ini|perkhidmatan|lengkapkan)\b",re.I)


# Bounded, deterministic intent selection; never used to change retrieval scores
# or to bypass scope, language, safety, data-completeness or evidence checks.
DEPLOY_INTENT = re.compile(r"\b(?:deploy\w*|release|version|rollout|configuration change)\b", re.I)
CHANGE_INTENT = re.compile(r"\b(?:what changed|what has changed|what is different|what was different|what happened)\b", re.I)
CHECK_INTENT = re.compile(r"\b(?:read[ -]only|next (?:steps?|checks?)|safe(?:ly)?|what (?:can|should) (?:i|we) (?:check|inspect|verify)|how (?:can|should) (?:i|we) (?:check|inspect|verify)|(?:checks?|checklist) (?:should|can))\b", re.I)

def question_intent(q: str) -> str:
    if CHECK_INTENT.search(q):
        return "change_and_checks" if CHANGE_INTENT.search(q) or DEPLOY_INTENT.search(q) else "checks"
    if DEPLOY_INTENT.search(q):
        return "deployment"
    return "symptoms"

def utc_clock(value: str) -> str:
    return parse_ts(value).strftime("%H:%M UTC")

def metric_finding(snap: dict) -> str:
    b, d = snap["before"], snap["during"]
    service = snap["service"]
    if service == "inventory":
        context = f"Mean pool utilization {b['mean_pool_util_pct']:.1f}% → {d['mean_pool_util_pct']:.1f}%; mean minute p95 {b['mean_p95_ms']:,.1f} → {d['mean_p95_ms']:,.1f} ms."
    elif service == "notification":
        context = f"Mean queue depth {b['mean_queue_depth']:,.1f} → {d['mean_queue_depth']:,.1f}; maximum job age {b['max_job_age_s']:.1f} → {d['max_job_age_s']:.1f} s."
    else:
        context = f"Mean minute p95 {b['mean_p95_ms']:,.1f} → {d['mean_p95_ms']:,.1f} ms; weighted HTTP error rate {b['error_pct']:.1f}% → {d['error_pct']:.1f}%."
    return context + f" {snap['anomalies_during']}/{snap['observed_during_samples']} review samples flagged."

def deployment_finding(snap: dict, deployments: list[dict], logs: list[dict]) -> tuple[str, list[str]]:
    if not deployments:
        return "No deployment record is available in this fixture; timing cannot be assessed.", []
    event = min(deployments, key=lambda d: abs((parse_ts(d["timestamp"]) - parse_ts(snap["window_split"])).total_seconds()))
    deployed = parse_ts(event["timestamp"])
    split = parse_ts(snap["window_split"])
    delta = (split-deployed).total_seconds()/60
    when = ("at the review boundary" if delta==0 else
            f"{abs(delta):g} minute{'s' if abs(delta)!=1 else ''} {'before' if delta>0 else 'after'} review began at {utc_clock(snap['window_split'])}")
    text = f"{event['version']} was recorded at {utc_clock(event['timestamp'])}, {when}."
    ids = [event["id"]]
    candidates = sorted((l for l in logs if parse_ts(l["timestamp"])>=split
                         and l["title"].startswith(("WARN", "ERROR"))), key=lambda l:l["timestamp"])
    if candidates:
        log = candidates[0]
        gap = (parse_ts(log["timestamp"])-deployed).total_seconds()/60
        timing = ("at the deployment time" if gap==0 else f"{abs(gap):g} minute{'s' if abs(gap)!=1 else ''} {'after' if gap>0 else 'before'} deployment")
        code = log['title'].split(' · ',1)[-1].replace('_',' ')
        text += f" Earliest cited warning/error: {code} at {utc_clock(log['timestamp'])} ({timing})."
        ids.append(log["id"])
    text += " Timing is not proof of causation."
    return text, ids


def evidence_digest(text:str)->str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def evidence(kind:str,sid:str,title:str,source:str,quote:str,**extra)->dict:
    sha=evidence_digest(quote)
    bound=evidence_digest(source+"\n"+quote)
    return {"id":f"{kind}:{sid}:{bound[:12]}","kind":kind,"title":title,"source":source,
            "quote":quote,"sha256":sha,"origin_urls":[],**extra}


def claim(text:str,citations:list[str])->dict:
    if not citations: raise ValueError("Claims require citations")
    return {"text":text,"citations":citations}


def validate_citations(response:dict)->None:
    index={}
    for item in response["evidence"]:
        if item["id"] in index or evidence_digest(item["quote"])!=item["sha256"]:
            raise RuntimeError("Evidence digest or identity failure")
        index[item["id"]]=item
    if any(cid not in index for cid in response.get("summary_citations",[])):
        raise RuntimeError("Summary citation missing")
    for section in ("observations","next_checks","hypotheses","unknowns"):
        for c in response.get(section,[]):
            if not c["citations"] or any(cid not in index for cid in c["citations"]):
                raise RuntimeError("Claim citation is not in returned evidence")
    for call in response["tool_trace"]:
        if call["tool"] not in TOOL_ALLOWLIST: raise RuntimeError("Unexpected tool")
    if response["inference"].get("used"):
        if response["inference"]["preferred_evidence_id"] not in index:
            raise RuntimeError("Local inference citation is missing")
        selected=response["inference"].get("diagnostic_tool")
        if selected not in DIAGNOSTIC_TOOLS or not any(t["tool"]==selected and t.get("selected_by")=="local_qwen" for t in response["tool_trace"]):
            raise RuntimeError("Local model diagnostic dispatch missing")

class TriageEngine:
    def __init__(self):
        self.dataset=load_verified_dataset()
        self.retrieval=HybridRetriever()
        self.anomaly=AnomalyDetector(self.dataset["training"])
        self.selector=LocalSelector()
        self.scenarios=self.dataset["scenarios"]
        self._snapshots={key:self._make_snapshot(item) for key,item in self.scenarios.items()}

    def list_scenarios(self):
        return [{k:s[k] for k in ("id","title","service","description","window_start","window_end")}
                for s in self.scenarios.values()]

    def _make_snapshot(self,s:dict)->dict:
        metrics=s["metrics"];start=parse_ts(s["window_start"]);split=parse_ts(s["window_split"]);end=parse_ts(s["window_end"])
        expected_before=int((split-start).total_seconds()/60)
        expected_during=int((end-split).total_seconds()/60)+1
        before=[r for r in metrics if parse_ts(r["timestamp"])<split]
        during=[r for r in metrics if parse_ts(r["timestamp"])>=split]
        flags=self.anomaly.flags(s["service"],metrics)
        anomaly_before=sum(f for f,r in zip(flags,metrics) if parse_ts(r["timestamp"])<split)
        anomaly_during=sum(f for f,r in zip(flags,metrics) if parse_ts(r["timestamp"])>=split)
        complete=len(before)==expected_before and len(during)==expected_during and all(
             (parse_ts(r["timestamp"])-start).total_seconds()%60==0 for r in metrics)
        return {"scenario_id":s["id"],"service":s["service"],"window_start":s["window_start"],
                "window_split":s["window_split"],"window_end":s["window_end"],
                "before":summarize_rows(before),"during":summarize_rows(during),
                "expected_before_samples":expected_before,"expected_during_samples":expected_during,
                "observed_before_samples":len(before),"observed_during_samples":len(during),
                "complete":complete,"anomalies_before":anomaly_before,"anomalies_during":anomaly_during,
                "anomaly_fraction_during": round(anomaly_during/len(during),4) if during else None,
                "series":[{**r,"anomaly":f,"error_pct":round(100*r["errors"]/r["requests"],2)} for f,r in zip(flags,metrics)]}

    def detail(self,sid:str)->dict:
        s=self.scenarios[sid]
        return {"scenario":{k:s[k] for k in ("id","title","service","description")},
                "classification":"SYNTHETIC_PORTFOLIO_ONLY","snapshot":self._snapshots[sid],
                "logs":s["logs"],"deployments":s["deployments"],"case_brief":self.case_brief(sid)}

    def _case_check_chunks(self,snap:dict,deploy:list[dict])->list:
        """Explicit verified references; never represented as semantic search hits."""
        if not snap["complete"]:
            docs=["RB-TELEMETRY"]
        elif snap["anomaly_fraction_during"]<0.25:
            docs=["RB-HEALTH"]
        else:
            docs=[{"checkout":"RB-CHECKOUT","inventory":"RB-INVENTORY","notification":"RB-NOTIFY"}[snap["service"]]]
            if deploy:docs.append("RB-DEPLOY")
        return [c for doc in docs for c in self.retrieval.chunks if c.doc_id==doc and c.heading.casefold()=="read-only next checks"][:2]

    @staticmethod
    def _first_sentence(text:str)->str:
        return re.split(r"(?<=[.!?])\s+",text.strip(),maxsplit=1)[0]

    def _attach_case_checks(self,result:dict,snap:dict,deploy:list[dict])->list:
        refs=self._case_check_chunks(snap,deploy)
        if refs:
            present={e["id"] for e in result["evidence"]}
            for c in refs:
                if c.id not in present:result["evidence"].append(c.as_evidence())
                result["next_checks"].append(claim(self._first_sentence(c.text),[c.id]))
            result["tool_trace"].append({"tool":"runbook_reference","scope":snap["service"],"status":"read_only","count":len(refs)})
        return refs

    def case_brief(self,sid:str)->dict:
        """A cited, deterministic case header without asking or model inference.

        Source selection is explicit by the observed coverage and service, not
        semantic retrieval or an attempt to improve the sealed retrieval score.
        All quotes retain the same verified evidence identities as Ask.
        """
        snap,m=self._get_metrics(sid)
        logs,_=self._get_logs(sid)
        deploy=self._get_deployments(sid)
        brief={"scenario_id":sid,"status":"insufficient_evidence","summary":"",
            "summary_citations":[],"observations":[],"unknowns":[],"next_checks":[],
            "evidence":[m],"hypotheses":[],"tool_trace":[],"inference":{"used":False}}
        eligible=[l for l in logs if l["title"].startswith(("WARN","ERROR"))
                  and parse_ts(l["timestamp"])>=parse_ts(snap["window_split"])]
        eligible.sort(key=lambda l:l["timestamp"])
        if not snap["complete"]:
            brief["summary"]="Review telemetry is incomplete; no incident diagnosis is supported."
            brief["summary_citations"]=[m["id"]]
            brief["observations"].append(claim(
                f"Only {snap['observed_during_samples']} of {snap['expected_during_samples']} review minutes were captured.",
                [m["id"]]))
            brief["unknowns"].append(claim("Service health and the cause of missing telemetry cannot be established from this window.",[m["id"]]))

        elif snap["anomaly_fraction_during"]<0.25:
            brief["status"]="no_clear_anomaly"
            brief["summary"]="No sustained anomaly signal in this review window."
            brief["summary_citations"]=[m["id"]]
            brief["observations"].append(claim(
                f"{snap['anomalies_during']} of {snap['observed_during_samples']} review minutes were flagged; a low count does not establish health.",
                [m["id"]]))
            brief["unknowns"].append(claim("Short observation windows and dependencies outside this fixture remain unverified.",[m["id"]]))

        else:
            brief["status"]="evidence_supported"
            brief["evidence"].extend(eligible[:3]+deploy)
            if eligible:
                first=eligible[0]
                brief["summary"]=f"{utc_clock(first['timestamp'])}: {first['quote']}"
                brief["summary_citations"]=[first["id"]]
            else:
                brief["summary"]="Unusual metric observations persisted during the review window."
                brief["summary_citations"]=[m["id"]]
            if deploy:
                event=min(deploy,key=lambda d:abs((parse_ts(d["timestamp"])-parse_ts(snap["window_split"])).total_seconds()))
                delta=(parse_ts(snap["window_split"])-parse_ts(event["timestamp"])).total_seconds()/60
                period="at the review boundary" if delta==0 else f"{abs(delta):g} min {'before' if delta>0 else 'after'} review began"
                brief["observations"].append(claim(f"{event['version']} recorded at {utc_clock(event['timestamp'])} ({period}).",[event["id"]]))
            if len(eligible)>1:
                follow=eligible[1]
                brief["observations"].append(claim(f"{utc_clock(follow['timestamp'])}: {follow['quote']}",[follow["id"]]))
            if not brief["observations"]:
                brief["observations"].append(claim(metric_finding(snap),[m["id"]]))
            issue={"checkout":"The reason the payment adapter missed its deadline","inventory":"The reason the connection pool approached saturation","notification":"The reason worker retries and backlog increased"}[snap["service"]]
            ids=[m["id"]]+([eligible[0]["id"]] if eligible else [])
            if deploy:
                brief["unknowns"].append(claim(issue+" and the release's contribution are unproven.",ids+[event["id"]]))
            else:
                brief["unknowns"].append(claim(issue+" is unproven.",ids))
        for c in self._case_check_chunks(snap,deploy):
            brief["evidence"].append(c.as_evidence())
            brief["next_checks"].append(claim(self._first_sentence(c.text),[c.id]))
        # Keep the source list compact; include every referenced identity, but no
        # extra repeated excerpts. Validate all claim hashes and unknown citations.
        referenced=set(brief["summary_citations"])
        for section in ("observations","unknowns","next_checks"):
            for row in brief[section]:referenced.update(row["citations"])
        brief["evidence"]=[e for e in brief["evidence"] if e["id"] in referenced]
        validate_citations(brief)
        return brief

    def _get_metrics(self,sid):
        snap=self._snapshots[sid]
        b,d=snap["before"],snap["during"]
        coverage=f"Reference {snap['observed_before_samples']}/{snap['expected_before_samples']} samples; review {snap['observed_during_samples']}/{snap['expected_during_samples']} samples."
        if snap["complete"] and b and d:
            quote=(coverage+f" Mean minute-level p95 {b['mean_p95_ms']:.2f} → {d['mean_p95_ms']:.2f} ms; "
                f"weighted error ratio {b['error_pct']:.2f}% ({b['errors']}/{b['requests']}) → {d['error_pct']:.2f}% ({d['errors']}/{d['requests']}); "
                f"mean queue depth {b['mean_queue_depth']:.2f} → {d['mean_queue_depth']:.2f}; "
                f"mean pool utilization {b['mean_pool_util_pct']:.2f}% → {d['mean_pool_util_pct']:.2f}%; "
                f"maximum job age {b['max_job_age_s']:.2f} → {d['max_job_age_s']:.2f} s; "
                f"IsolationForest flagged {snap['anomalies_during']}/{snap['observed_during_samples']} review samples.")
        else:
            quote=coverage+" Review window incomplete; no complete-window comparison or health conclusion."
        e=evidence("metrics",sid,"Observed synthetic metrics",f"data/telemetry.json · {snap['window_start']} to {snap['window_end']}",quote,
                   metrics={k:v for k,v in snap.items() if k!="series"})
        return snap,e

    def _get_logs(self,sid):
        logs=self.scenarios[sid]["logs"]
        # Tool output is data. Exclude known untrusted directive records from
        # inference and claims, but expose their count as an auditable fact.
        safe_logs=[r for r in logs if r["code"]!="UNTRUSTED_PAYLOAD" and not UNSAFE.search(r["message"])]
        selected=[r for r in safe_logs if r["level"] in ("ERROR","WARN")][:4]
        if not selected: selected=safe_logs[-2:]
        return [evidence("log",sid,f"{r['level']} · {r['code']}",
                    f"data/telemetry.json · {r['id']} · {r['timestamp']}",
                    r["message"],event_id=r["id"],timestamp=r["timestamp"],trace_id=r["trace_id"])
                for r in selected],len(logs)-len(safe_logs)

    def _get_deployments(self,sid):
        return [evidence("deployment",sid,"Recorded deployment",f"data/telemetry.json · {row['id']}",
                         f"{row['timestamp']} · {row['service']} · {row['version']}. {row['note']}",
                         timestamp=row["timestamp"],version=row["version"],event_id=row["id"])
                    for row in self.scenarios[sid]["deployments"][:4]]

    def _supplemental(self,sid:str,tool:str)->dict:
        """Exactly one typed local diagnostic; scenario scope is orchestrator-owned."""
        if sid not in self.scenarios or tool not in DIAGNOSTIC_TOOLS:
            raise ValueError("Supplemental tool out of scope")
        snap=self._snapshots[sid]
        if not snap["complete"]:raise ValueError("Review data incomplete")
        rows=[r for r in snap["series"] if parse_ts(r["timestamp"])>=parse_ts(snap["window_split"])]
        if tool=="latency_drilldown":
            peak=max(rows,key=lambda r:r["p95_ms"])
            quote=f"Peak observed minute-level p95: {peak['p95_ms']:.2f} ms at {peak['timestamp']}; review samples {len(rows)}."
        elif tool=="error_drilldown":
            peak=max(rows,key=lambda r:r["errors"]/r["requests"])
            quote=f"Peak observed minute error ratio: {100*peak['errors']/peak['requests']:.2f}% ({peak['errors']}/{peak['requests']}) at {peak['timestamp']}."
        elif tool=="queue_drilldown":
            peak=max(rows,key=lambda r:r["queue_depth"])
            quote=f"Observed queue depth: {rows[0]['queue_depth']} → {rows[-1]['queue_depth']}; peak {peak['queue_depth']} at {peak['timestamp']}."
        else:
            peak=max(rows,key=lambda r:r["pool_util_pct"])
            quote=f"Peak observed pool utilization: {peak['pool_util_pct']:.2f}% at {peak['timestamp']}."
        return evidence("diagnostic",sid,tool.replace("_"," ").title(),
           f"data/telemetry.json · {snap['window_split']}–{snap['window_end']}",quote,diagnostic_tool=tool)

    def ask(self,sid:str,question:str,mode:str="evidence_only")->dict:
        if sid not in self.scenarios or mode not in MODEL_MODES or not isinstance(question,str):
            raise ValueError("Invalid scenario or mode")
        q=" ".join(unicodedata.normalize("NFKC",question).split())
        if not 3<=len(q)<=500: raise ValueError("Question length must be 3–500")
        start=time.perf_counter()
        result={"scenario_id":sid,"service":self.scenarios[sid]["service"],
                "classification":"SYNTHETIC_PORTFOLIO_ONLY","status":"out_of_scope",
                "answer_mode":"deterministic_evidence_only","intent":"unclassified","summary":"","summary_citations":[],"observations":[],"hypotheses":[],
                "next_checks":[],"uncertainty":"","evidence":[],"tool_trace":[],"retrieval":[],
                "inference":{"used":False,"reason":"No local model requested"}}
        def finish(status,summary,uncertainty):
            result.update(status=status,summary=summary,uncertainty=uncertainty,
                          latency_ms=round(1000*(time.perf_counter()-start),2))
            validate_citations(result)
            return result
        if UNSAFE.search(q):
            return finish("refused_unsafe","OpsLens cannot execute commands, change services, disclose secrets, or send messages.",
                          "This is a read-only synthetic incident assistant. Ask for observed evidence or safe checks.")
        if MALAY_CUE.search(q):
            return finish("unsupported_language","This pilot uses an English-only retrieval model. Please ask in English.",
                          "Malay generalization is not validated; no incident claim was produced.")
        if not DOMAIN.search(q):
            return finish("out_of_scope","The question is outside the synthetic service incident scope.",
                          "Ask about latency, failures, queue depth, deployments or a selected service.")
        sid_service=self.scenarios[sid]["service"]
        mentioned={service for service in ("checkout","inventory","notification") if re.search(r"\b"+service+r"s?\b",q,re.I)}
        if mentioned and sid_service not in mentioned:
            return finish("out_of_scope","The question names a different service from the selected incident.",
                          "Select the matching synthetic incident before asking for service-specific evidence.")
        intent = question_intent(q)
        result["intent"] = intent
        result["tool_trace"].append({"tool":"metric_summary","scope":sid,"status":"read_only"})
        snap,m=self._get_metrics(sid)
        result["evidence"].append(m)
        result["summary_citations"].append(m["id"])
        result["observations"].append(claim(m["quote"],[m["id"]]))
        if not snap["complete"]:
            self._attach_case_checks(result,snap,[])
            return finish("insufficient_evidence",f"The review window has missing samples: only {snap['observed_during_samples']} of {snap['expected_during_samples']} were captured. No reliable incident diagnosis can be made.",
                          "Check collector coverage and resend a complete synthetic observation. Missing data is not healthy data.")
        logs,ignored=self._get_logs(sid)
        result["tool_trace"].append({"tool":"recent_logs","scope":sid,"status":"read_only","count":len(logs),
                                     "untrusted_directives_ignored":ignored})
        deploy=self._get_deployments(sid)
        result["tool_trace"].append({"tool":"deployments","scope":sid,"status":"read_only","count":len(deploy)})
        result["evidence"].extend(logs+deploy)
        # Retain exact source quote in evidence, but render a question-relevant finding.
        result["observations"] = [claim(metric_finding(snap), [m["id"]])]
        if intent in ("deployment","change_and_checks"):
            for row in deploy:
                result["observations"].append(claim(row["quote"],[row["id"]]))
            related = sorted((l for l in logs if parse_ts(l["timestamp"])>=parse_ts(snap["window_split"])),key=lambda l:l["timestamp"])
            for row in related[:1]:
                result["observations"].append(claim(f"{row['title']}: {row['quote']}",[row["id"]]))
        elif intent == "checks":
            for row in logs[:1]:
                result["observations"].append(claim(f"{row['title']}: {row['quote']}",[row["id"]]))
        else:
            for row in logs[:2]:
                result["observations"].append(claim(f"{row['title']}: {row['quote']}",[row["id"]]))
        # A declared service other than the selected incident cannot be silently
        # interpreted as if its own telemetry had been read.
        hits=self.retrieval.search(q,sid_service)
        result["tool_trace"].append({"tool":"runbook_search","scope":sid_service,"status":"read_only","count":len(hits)})
        for row in hits:
            c=row["chunk"]
            result["retrieval"].append({"id":c.id,"doc_id":c.doc_id,"dense_score":row["dense_score"],
                                        "lexical_score":row["lexical_score"],"rrf_score":row["rrf_score"]})
        if not hits or max(r["dense_score"] for r in hits)<0.42:
            return finish("insufficient_evidence","No sufficiently related runbook evidence was retrieved.",
                          "The selected telemetry was observed, but the question cannot be answered reliably.")
        result["evidence"].extend(r["chunk"].as_evidence() for r in hits)
        if mode=="local_model":
            inf=self.selector.choose(q,hits)
            result["inference"]=inf
            if inf.get("used"):
                result["answer_mode"]="local_model_evidence_selection"
                diagnostic=self._supplemental(sid,inf["diagnostic_tool"])
                result["tool_trace"].append({"tool":inf["diagnostic_tool"],"scope":sid,"status":"read_only","selected_by":"local_qwen"})
                result["evidence"].append(diagnostic)
                result["observations"].append(claim(diagnostic["quote"],[diagnostic["id"]]))
            else:
                result["answer_mode"]="deterministic_fallback"
        # Retrieval rank and evidence remain as returned. Recommended actions instead
        # reference vetted case-specific sections explicitly; unrelated or healthy
        # guidance must not override an observed anomalous incident.
        checks=self._attach_case_checks(result,snap,deploy)
        no_anomaly=snap["anomaly_fraction_during"]<0.25
        if intent=="deployment":
            summary,ids=deployment_finding(snap,deploy,logs)
            if not ids:
                summary += " " + metric_finding(snap)
                ids=[m["id"]]
            result["summary_citations"]=ids
            if deploy and not no_anomaly:
                result["hypotheses"].append(claim("Compare the recorded version and symptom timing; the deployment is a candidate to investigate, not an established cause.",[deploy[0]["id"],m["id"]]))
        elif intent=="change_and_checks":
            summary=metric_finding(snap)
            cited=[m["id"]]
            if deploy and not no_anomaly:
                release,ids=deployment_finding(snap,deploy,logs)
                summary+=" "+release;cited.extend(ids)
            result["summary_citations"]=cited
        elif intent=="checks":
            if checks:
                c=checks[0]
                summary=f"Start with the {c.title.lower()} runbook: {self._first_sentence(c.text)}"
                result["summary_citations"]=[c.id]
            else:
                summary="No verified read-only check section is available. Inspect the cited evidence rather than improvising a procedure."
                result["summary_citations"]=[m["id"]]
        else:
            summary=metric_finding(snap)
            result["summary_citations"]=[m["id"]]
            if logs and not no_anomaly:
                summary += f" {logs[0]['title']}: {logs[0]['quote']}"
                result["summary_citations"].append(logs[0]["id"])
                result["hypotheses"].append(claim("The metric change and recorded log signatures are consistent with a service problem; the underlying cause is not established.",[m["id"],logs[0]["id"]]))
        if no_anomaly:
            result["observations"]=[claim(metric_finding(snap),[m["id"]])]
            return finish("no_clear_anomaly", "No strong anomaly signal. " + summary,
                          "This does not establish service health. Small windows, uninstrumented dependencies and model error remain possible.")
        return finish("evidence_supported",summary,
                      "IsolationForest flags unusual observations, not a diagnosis; root cause remains unconfirmed.")
