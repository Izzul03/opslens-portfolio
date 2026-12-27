"""Public demo: no subprocess, external model, or local Qwen execution."""
from app.model_files import model_spec
MODEL_NAME="Qwen2.5-1.5B-Instruct Q4_K_M"
DIAGNOSTIC_TOOLS=("latency_drilldown","error_drilldown","queue_drilldown","pool_drilldown")
class LocalSelector:
    available=False
    def status(self):
        return {"available":False,"model":MODEL_NAME,"revision":model_spec("llm")["revision"],"role":"Not enabled in public evidence-only demo","reason":"Public evidence-only mode","inference_success_this_process":False}
    def choose(self,*a,**kw):
        return {"used":False,"reason":"Public evidence-only mode"}
