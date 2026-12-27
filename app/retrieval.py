"""Original runbook ingestion, deterministic chunk IDs and hybrid semantic retrieval."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import numpy as np
from fastembed import TextEmbedding
from sklearn.feature_extraction.text import TfidfVectorizer
from app.model_files import ROOT, verified_model_dir, model_spec
from app.telemetry import SERVICES

MODEL_ID="BAAI/bge-small-en-v1.5"
MAX_CHUNK_WORDS=220
TOP_K=5

@dataclass(frozen=True,slots=True)
class Chunk:
    id: str
    doc_id: str
    file: str
    title: str
    heading: str
    service: str
    line_start: int
    line_end: int
    text: str
    file_sha256: str
    text_sha256: str
    source_refs: tuple[str,...]

    def as_evidence(self) -> dict:
        return {"id":self.id, "kind":"runbook", "title":self.title+" · "+self.heading,
                "source":f"data/runbooks/{self.file}:{self.line_start}–{self.line_end}",
                "quote":self.text, "sha256":self.text_sha256,
                "file_sha256":self.file_sha256, "doc_id":self.doc_id,
                "origin_urls":list(self.source_refs)}

    def index_text(self) -> str:
        return f"{self.title}. {self.heading}. Service: {self.service}. {self.text}"


def read_catalog() -> tuple[list[Chunk],list[dict]]:
    catalog=json.loads((ROOT/"data"/"runbooks.json").read_text())
    pins=json.loads((ROOT/"data"/"runbook_hashes.json").read_text())
    if not isinstance(catalog,list) or not 1<=len(catalog)<=32 or len(pins)!=len(catalog):
        raise ValueError("Invalid runbook catalog")
    chunks=[]; docs=[]; seen=set()
    for item in catalog:
        file=item["file"]; doc=item["id"]; service=item["service"]; refs=item["source_refs"]
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,48}\.md",file) or not re.fullmatch(r"RB-[A-Z]+",doc) or doc in seen:
            raise ValueError("Invalid runbook identity")
        if service not in (*SERVICES,"all") or not all(
            isinstance(url,str) and url.startswith(("https://opentelemetry.io/docs/","https://fastapi.tiangolo.com/"))
            for url in refs):
            raise ValueError("Invalid runbook metadata")
        path=ROOT/"data"/"runbooks"/file
        if path.is_symlink() or not path.is_file() or path.stat().st_size>25_000:
            raise ValueError("Runbook path rejected")
        raw=path.read_bytes(); fs=hashlib.sha256(raw).hexdigest()
        if pins.get(file)!=fs: raise ValueError("Runbook checksum mismatch")
        lines=raw.decode("utf-8").splitlines()
        if not lines or not lines[0].startswith("# "): raise ValueError("Runbook must start with title")
        title=lines[0][2:].strip(); heading=""; pending=[]
        def flush():
            nonlocal pending
            if not pending:return
            group=[]; words=0
            def emit(parts):
                if not parts:return
                l1,l2=parts[0][0],parts[-1][0]
                text="\n".join(v for _,v in parts).strip()
                if not text:return
                ts=hashlib.sha256(text.encode()).hexdigest()
                cid=f"{doc}:L{l1}-{l2}:{ts[:12]}"
                chunks.append(Chunk(cid,doc,file,title,heading,service,l1,l2,text,fs,ts,tuple(refs)))
            for number,text in pending:
                w=len(text.split())
                if w>MAX_CHUNK_WORDS: raise ValueError("Runbook paragraph exceeds word limit; use bounded paragraphs")
                if group and words+w>MAX_CHUNK_WORDS:
                    emit(group); group=[]; words=0
                group.append((number,text)); words+=w
            emit(group);pending=[]
        for n,line in enumerate(lines[1:],2):
            if line.startswith("## "):
                flush();heading=line[3:].strip()
            elif line.strip():
                if not heading: raise ValueError("Runbook content requires a heading")
                pending.append((n,line))
        flush()
        if not any(c.doc_id==doc for c in chunks): raise ValueError("Empty runbook")
        seen.add(doc);docs.append({"id":doc,"file":file,"title":title,"service":service,"sha256":fs,"source_refs":refs})
    if len({c.id for c in chunks})!=len(chunks): raise ValueError("Duplicate chunk")
    return chunks,docs

class HybridRetriever:
    def __init__(self):
        self.chunks,self.docs=read_catalog()
        self.model=TextEmbedding(model_name=MODEL_ID, specific_model_path=str(verified_model_dir("embedding")),
            cache_dir=str(ROOT/"models"/".fastembed-cache"),threads=2,
            providers=["CPUExecutionProvider"],local_files_only=True)
        docs=[c.index_text() for c in self.chunks]
        self.dense=np.array(list(self.model.embed(docs,batch_size=8)), dtype=np.float32)
        if self.dense.shape!=(len(docs),384) or not np.isfinite(self.dense).all():
            raise RuntimeError("Embedding matrix invalid")
        self.dense/=np.maximum(np.linalg.norm(self.dense,axis=1,keepdims=True),1e-12)
        self.sparse=TfidfVectorizer(lowercase=True,ngram_range=(1,2),stop_words="english",sublinear_tf=True)
        self.lexical=self.sparse.fit_transform(docs)
        self.revision=model_spec("embedding")["revision"]

    def search(self,question:str,service:str,k:int=TOP_K)->list[dict]:
        if service not in SERVICES or not isinstance(question,str) or len(question)>500 or not 1<=k<=TOP_K:
            raise ValueError("Invalid bounded search arguments")
        candidates=[i for i,c in enumerate(self.chunks) if c.service in ("all",service)]
        q=np.array(list(self.model.query_embed(question)),dtype=np.float32)
        if q.shape!=(1,384) or not np.isfinite(q).all(): raise RuntimeError("Query embedding invalid")
        q=q[0]/max(float(np.linalg.norm(q[0])),1e-12)
        semantic=self.dense@q
        lexical=(self.lexical@self.sparse.transform([question]).T).toarray().ravel()
        dense_rank={i:r+1 for r,i in enumerate(sorted(candidates,key=lambda i:(-float(semantic[i]),self.chunks[i].id)))}
        sparse_rank={i:r+1 for r,i in enumerate(sorted(candidates,key=lambda i:(-float(lexical[i]),self.chunks[i].id)))}
        # Reciprocal rank fusion doesn't treat unrelated zero-overlap lexical rows as relevant votes.
        rrf=lambda i: 1/(20+dense_rank[i]) + (1/(20+sparse_rank[i]) if lexical[i]>0 else 0)
        indices=sorted(candidates,key=lambda i:(-rrf(i),-float(semantic[i]),self.chunks[i].id))[:k]
        return [{"chunk":self.chunks[i],"dense_score":round(float(semantic[i]),6),
                 "lexical_score":round(float(lexical[i]),6),"rrf_score":round(rrf(i),6)} for i in indices]

    def index_info(self)->dict:
        return {"model":MODEL_ID,"model_revision":self.revision,"dimension":int(self.dense.shape[1]),
                "documents":len(self.docs),"chunks":len(self.chunks),
                "retrieval":"dense cosine + word/bigram TF-IDF reciprocal-rank fusion",
                "chunking":"Heading boundaries, bounded 220-word chunks, source lines and SHA256"}
