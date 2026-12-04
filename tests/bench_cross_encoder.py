"""CPU cross-encoder test, fixed public HF revision, prior synthetic candidates only."""
import sys,json,time,hashlib,statistics,math
from pathlib import Path
import requests,numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
sys.path.append(str(ROOT.parent/"Research"/"stonewave"/"R005-waves"))
import corpus as previous
import librarian_corpus as independent
import adaptive_corpus as holdout
REV="6bc7caf42bfcd5873ed76309cd0785cb1f550f51"
REPO="hindsight-ai/hs-rerank-1"
MODEL=ROOT.parent/"Research"/"stonewave"/"hs-rerank-1-onnx"/REV
FILES={"onnx/model.onnx":160582339,"tokenizer.json":34363188,"tokenizer_config.json":524,"config.json":1748}
def download():
    api=requests.get(f"https://huggingface.co/api/models/{REPO}/revision/{REV}?blobs=true",timeout=20)
    api.raise_for_status();info=api.json()
    assert info["sha"]==REV
    siblings={v["rfilename"]:v for v in info["siblings"]}
    for file,size in FILES.items():
        meta=siblings[file];assert meta["size"]==size
        dest=MODEL/file;dest.parent.mkdir(parents=True,exist_ok=True)
        sha=(meta.get("lfs") or {}).get("sha256")
        def valid(p):
            if not p.exists() or p.stat().st_size!=size:return False
            if sha:
                with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()==sha
            return True
        if valid(dest):continue
        tmp=dest.with_suffix(dest.suffix+".part")
        print("DOWNLOAD",file,size,flush=True)
        with requests.get(f"https://huggingface.co/{REPO}/resolve/{REV}/{file}",stream=True,timeout=(20,45)) as r:
            r.raise_for_status();n=0
            with tmp.open("wb") as f:
                for chunk in r.iter_content(1024*1024):
                    n+=len(chunk)
                    if n>size:raise RuntimeError("Oversized download")
                    f.write(chunk)
        if not valid(tmp):raise RuntimeError("Download verification failed")
        tmp.replace(dest);print("VERIFIED",file,flush=True)

def load_model():
    tok=Tokenizer.from_file(str(MODEL/"tokenizer.json"))
    tok.enable_truncation(max_length=512)
    config=json.loads((MODEL/"tokenizer_config.json").read_text(encoding="utf-8"))
    pad=config.get("pad_token","[PAD]")
    if isinstance(pad,dict):pad=pad["content"]
    pid=tok.token_to_id(pad)
    if pid is None:raise RuntimeError("Pad token missing")
    tok.enable_padding(pad_id=pid,pad_token=pad)
    opt=ort.SessionOptions();opt.intra_op_num_threads=4;opt.inter_op_num_threads=1
    sess=ort.InferenceSession(str(MODEL/"onnx/model.onnx"),sess_options=opt,providers=["CPUExecutionProvider"])
    print("INPUTS",[(i.name,i.type,i.shape) for i in sess.get_inputs()],"OUTPUTS",[(i.name,i.shape) for i in sess.get_outputs()],flush=True)
    def predict(q,texts):
        if not texts:return []
        enc=tok.encode_batch([(q,t) for t in texts])
        available={"input_ids":np.asarray([e.ids for e in enc],dtype=np.int64),"attention_mask":np.asarray([e.attention_mask for e in enc],dtype=np.int64),"token_type_ids":np.asarray([e.type_ids for e in enc],dtype=np.int64)}
        inputs={i.name:available[i.name].astype(np.int32 if i.type=="tensor(int32)" else np.int64) for i in sess.get_inputs()}
        out=sess.run(None,inputs)[0].reshape(-1)
        if len(out)!=len(texts) or not np.isfinite(out).all():raise RuntimeError("Unexpected scores")
        return [float(v) for v in out]
    smoke=predict("¿Cuál es la capital de Francia?",["París es la capital de Francia.","El usuario tiene un gato."])
    print("SMOKE",smoke,flush=True);assert smoke[0]>smoke[1]
    return predict

def candidates(row,corpus,predict):
    data={i:(loc,t) for i,loc,t,_ in corpus.ROWS}
    ids=row["ranked"]
    docs=[data[i][1] for i in ids]
    t=time.perf_counter();vals=predict(row["q"],docs);ms=(time.perf_counter()-t)*1000
    ranked=sorted(zip(ids,vals),key=lambda x:(-x[1],x[0]))
    return {**row,"cross_scores":ranked,"cross_ms":ms}
def select(row,cutoff,cap):
    return list(dict.fromkeys([i for i,s in row["cross_scores"] if s>=cutoff][:cap]+row["exact"]))
def metrics(rows,cutoff,cap):
    yes=[r for r in rows if r["expected"]];no=[r for r in rows if not r["expected"]]
    def got(r):return set(select(r,cutoff,cap))
    return {"answerable":len(yes),"hit":sum(bool(got(r)&set(r["expected"])) for r in yes),"complete":sum(set(r["expected"])<=got(r) for r in yes),"exact":sum(got(r)==set(r["expected"]) for r in yes),"unknown":len(no),"abstain":sum(not got(r) for r in no),"forbidden":sum(bool(got(r)&set(r["forbidden"])) for r in rows),"median_cross_ms":round(statistics.median(r["cross_ms"] for r in rows),2),"median_total_ms":round(statistics.median(r["retrieval_ms"]+r["cross_ms"] for r in rows),2),"mean_total_ms":round(statistics.mean(r["retrieval_ms"]+r["cross_ms"] for r in rows),2)}
if __name__=="__main__":
    dest=Path(sys.argv[1]);assert not dest.exists()
    download();t=time.perf_counter();predict=load_model();model_load_ms=(time.perf_counter()-t)*1000
    prior=json.loads((ROOT/"adaptive-recall-20261204.json").read_text(encoding="utf-8"))
    cal=[]
    for r in prior["calibration"]:
        x=candidates(r,independent if r["id"].startswith("n") else previous,predict)
        cal.append(x);print("CAL",x["id"],x["cross_scores"][:3],round(x["cross_ms"],1),flush=True)
    # Score threshold and max count selected only on calibration data. Penalize prohibited references.
    grid=sorted(set(s for r in cal for _,s in r["cross_scores"]));grid=[grid[0]-1]+grid+[grid[-1]+1]
    def objective(v):
        m=metrics(cal,*v)
        return (.5*m["complete"]/m["answerable"]+.5*m["abstain"]/m["unknown"]-m["forbidden"]/len(cal),m["exact"],v[0],-v[1])
    cutoff,cap=max(((s,k) for s in grid for k in (1,2,3,5)),key=objective)
    out={"revision":REV,"provider":"CPUExecutionProvider","load_ms":model_load_ms,"cutoff":cutoff,"cap":cap,"calibration_metrics":metrics(cal,cutoff,cap),"calibration":cal}
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8");print("SETTINGS",cutoff,cap,out["calibration_metrics"],flush=True)
    rows=[]
    for r in prior["holdout"]:
        x=candidates(r,holdout,predict);x["cross_ids"]=select(x,cutoff,cap);rows.append(x)
        print("NEW",x["id"],x["cross_ids"],x["expected"],round(x["cross_ms"],1),flush=True)
    out["holdout"]=rows;out["metrics"]=metrics(rows,cutoff,cap)
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8");print("FINAL",json.dumps(out["metrics"]),flush=True)
