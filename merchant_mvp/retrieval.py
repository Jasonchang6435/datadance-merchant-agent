"""Versioned knowledge retrieval; never consult this module for transaction facts."""
import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.request import Request, urlopen

WORDS = re.compile(r"[a-z0-9_]+|[\u3400-\u9fff]", re.IGNORECASE)
SCOPED_ID = re.compile(r"[a-zA-Z0-9_-]{1,80}\Z")
VERSION_ID = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,79}\Z")
DIM = 128

@dataclass(frozen=True)
class Chunk:
    id: str
    tenant: str
    version: str
    source: str
    text: str

    @property
    def digest(self):
        return hashlib.sha256(self.text.encode()).hexdigest()

def corpus(path="data/sdk_chunks.json"):
    docs = [Chunk(**row) for row in json.loads(Path(path).read_text())]
    if len({d.id for d in docs}) != len(docs):
        raise ValueError("duplicate_chunk_id")
    return docs

def terms(text):
    tokens = WORDS.findall(text.lower())
    return tokens + [a+b for a,b in zip(tokens,tokens[1:]) if len(a)==len(b)==1 and ord(a)>127 and ord(b)>127]

def embedding(text):
    # Deterministic offline fixture projection, not a pretrained semantic model.
    v=[0.0]*DIM
    for token in terms(text):
        v[int.from_bytes(hashlib.blake2s(token.encode(),digest_size=4).digest(),"big") % DIM]+=1.0
    norm=math.sqrt(sum(x*x for x in v)) or 1
    return [x/norm for x in v]

class Search(Protocol):
    def rank(self, question: str, tenant: str, version: str, limit: int) -> list[str]: ...

class StaticSearch:
    def __init__(self, docs, dense=False):
        self.docs=docs
        self.dense=dense

    def rank(self, question, tenant, version, limit):
        query=set(terms(question))
        emb=embedding(question)
        rows=[]
        for doc in self.docs:
            if (doc.tenant,doc.version)!=(tenant,version):
                continue
            score=(sum(a*b for a,b in zip(emb,embedding(doc.text))) if self.dense
                   else len(query.intersection(terms(doc.text))))
            if score>0:
                rows.append((score,doc.id))
        return [cid for _,cid in sorted(rows,key=lambda row:(-row[0],row[1]))[:limit]]

class ElasticSearch:
    def __init__(self, origin, index="merchant_sdk"):
        self.origin=origin.rstrip("/")
        self.index=index

    def _request(self,path,payload,method="POST"):
        req=Request(f"{self.origin}/{path}",data=json.dumps(payload).encode(),method=method,
                    headers={"Content-Type":"application/json"})
        with urlopen(req,timeout=5) as response:
            return json.load(response)

    def seed(self, docs):
        fields={name:{"type":"keyword"} for name in ("tenant","version","source")}
        fields.update(text={"type":"text","analyzer":"cjk"},
                      exact={"type":"text","analyzer":"standard"})
        self._request(self.index,{"mappings":{"properties":fields}},"PUT")
        for d in docs:
            self._request(f"{self.index}/_doc/{d.id}?refresh=wait_for",
                          {"tenant":d.tenant,"version":d.version,"source":d.source,
                           "text":d.text,"exact":d.text},"PUT")

    def rank(self,question,tenant,version,limit):
        query={"bool":{"filter":[{"term":{"tenant":tenant}},{"term":{"version":version}}],
                       "should":[{"match":{"text":question}},{"match":{"exact":{"query":question,"boost":2}}}],
                       "minimum_should_match":1}}
        data=self._request(f"{self.index}/_search",{"size":limit,"query":query,"_source":False})
        return [r["_id"] for r in data["hits"]["hits"]]

class MilvusSearch:
    def __init__(self, client, collection="merchant_sdk"):
        self.client=client
        self.collection=collection

    def seed(self,docs):
        self.client.create_collection(self.collection,dimension=DIM,primary_field_name="id",
                                      id_type="string",max_length=128,metric_type="COSINE")
        self.client.insert(self.collection,[
            {"id":d.id,"tenant":d.tenant,"version":d.version,"vector":embedding(d.text)} for d in docs])
        self.client.flush(self.collection)

    def rank(self,question,tenant,version,limit):
        filt=f"tenant == {json.dumps(tenant)} and version == {json.dumps(version)}"
        hits=self.client.search(self.collection,data=[embedding(question)],filter=filt,
                                limit=limit,search_params={"metric_type":"COSINE"})
        return [str(h["id"]) for h in hits[0] if h["distance"]>=0.12]

class Retrieval:
    def __init__(self,docs,lexical: Search,dense: Search | None=None):
        self.docs={d.id:d for d in docs}
        self.lexical=lexical
        self.dense=dense

    def find(self,question,tenant,version):
        if not SCOPED_ID.fullmatch(tenant) or not VERSION_ID.fullmatch(version) or not 1<=len(question.strip())<=320:
            raise ValueError("invalid_query")
        def run(q):
            scores={}
            for engine in filter(None,(self.lexical,self.dense)):
                ranked=engine.rank(q,tenant,version,8)
                for i,cid in enumerate(dict.fromkeys(ranked)):
                    doc=self.docs.get(cid)
                    # Defense in depth: adapters cannot leak stale/cross-tenant hits.
                    if doc and (doc.tenant,doc.version)==(tenant,version):
                        scores[cid]=scores.get(cid,0)+1/(60+i+1)
            return sorted(scores,key=lambda k:(-scores[k],k))[:4]
        ids=run(question)
        rewritten=False
        if not ids:
            alternative=question.replace("会员卡","Membership").replace("链浏览器","Explorer").replace("接入节点","JsonRpcProvider")
            if alternative!=question:
                ids=run(alternative)
                rewritten=True
        return {"status":"cited" if ids else "insufficient_evidence","rewritten":rewritten,
                "citations":[{"chunk_id":d.id,"source":d.source,"version":d.version,
                              "sha256":d.digest,"excerpt":d.text} for d in (self.docs[i] for i in ids)]}
