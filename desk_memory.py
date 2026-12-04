"""Experimental desk: references to live canonical memories, not another text store.
Priority affects startup context only. Reads never reinforce or retire memories.
Host-confirmed use/pinning is scoped to explicit entries; legacy facts keep their metadata.
"""
import json,math,sqlite3,time
from contextlib import closing
from episode_store import _identifier

DAY=86400
HALF_LIFE=14
BASE=.5
BOOST=.1
def energy(value,at,now):
    return float(value)*2**(-max(0,now-at)/(DAY*HALF_LIFE))
def clock(now):
    now=time.time() if now is None else now
    if type(now) not in (int,float) or not math.isfinite(now) or now<0:raise ValueError("Invalid time")
    return float(now)
def size(items):return len(json.dumps(items,ensure_ascii=False,separators=(",",":")))

class DeskMemory:
    def __init__(self,memory):
        self.memory=memory;self.store=memory.store
        with closing(self.store._connect()) as c,c:
            c.execute("""CREATE TABLE IF NOT EXISTS desk_priority_v1(
              entry_id INTEGER PRIMARY KEY REFERENCES episode_explicit(id) ON DELETE CASCADE,
              energy REAL NOT NULL,last_used REAL NOT NULL,pinned INTEGER NOT NULL DEFAULT 0)""")
            c.execute("""CREATE TABLE IF NOT EXISTS desk_usage_v1(
              entry_id INTEGER NOT NULL REFERENCES episode_explicit(id) ON DELETE CASCADE,
              event_id TEXT NOT NULL,PRIMARY KEY(entry_id,event_id))""")
    def _active(self,c,namespace,i):
        if type(i) is not int or i<=0:raise ValueError("Invalid explicit ID")
        row=c.execute("""SELECT e.id,e.recorded_at FROM episode_explicit e JOIN episode_messages m ON m.id=e.source_id
            WHERE e.namespace=? AND m.namespace=e.namespace AND m.role='user' AND e.id=?
            AND NOT EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id)""",(namespace,i)).fetchone()
        if not row:raise ValueError("Active explicit memory required")
        return row
    def pin(self,namespace,i,pinned,*,now=None):
        """Trusted host action, never exposed as an agent write tool."""
        self.store._scope(namespace);now=clock(now)
        if type(pinned) is not bool:raise ValueError("Invalid pin")
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE");r=self._active(c,namespace,i)
            c.execute("""INSERT INTO desk_priority_v1 VALUES(?,?,?,?)
                ON CONFLICT(entry_id) DO UPDATE SET pinned=excluded.pinned""",(i,BASE,min(now,r["recorded_at"]),int(pinned)))
        return {"ref":f"explicit:{i}","pinned":pinned}
    def confirm_use(self,namespace,i,event_id,*,now=None):
        """Caller explicitly identifies a used memory, not merely a retrieved one."""
        self.store._scope(namespace);_identifier(event_id,"event_id");now=clock(now)
        with closing(self.store._connect()) as c,c:
            c.execute("BEGIN IMMEDIATE");r=self._active(c,namespace,i)
            old=c.execute("SELECT * FROM desk_priority_v1 WHERE entry_id=?",(i,)).fetchone()
            at=old["last_used"] if old else min(now,r["recorded_at"])
            if c.execute("SELECT 1 FROM desk_usage_v1 WHERE entry_id=? AND event_id=?",(i,event_id)).fetchone():return {"status":"existing"}
            if now<at:raise ValueError("Usage time precedes last use")
            c.execute("INSERT INTO desk_usage_v1 VALUES(?,?)",(i,event_id))
            v=min(1.,energy(old["energy"] if old else BASE,at,now)+BOOST)
            c.execute("""INSERT INTO desk_priority_v1 VALUES(?,?,?,0)
                ON CONFLICT(entry_id) DO UPDATE SET energy=excluded.energy,last_used=excluded.last_used""",(i,v,now))
        return {"status":"used","energy":v}
    def select(self,namespace,*,char_budget=2400,limit=12,now=None,policy="energy",include_legacy=True):
        self.store._scope(namespace);now=clock(now)
        if type(char_budget) is not int or not 200<=char_budget<=16000 or type(limit) is not int or not 1<=limit<=30:raise ValueError("Invalid desk budget")
        if policy not in ("energy","recent","frequency","hybrid") or type(include_legacy) is not bool:raise ValueError("Invalid policy")
        candidates=[]
        with closing(self.store._connect()) as c:
            c.execute("BEGIN")
            rows=c.execute("""SELECT e.id,e.quote,e.recorded_at,p.energy,p.last_used,coalesce(p.pinned,0) AS pinned,
                (SELECT count(*) FROM desk_usage_v1 u WHERE u.entry_id=e.id) AS uses
                FROM episode_explicit e JOIN episode_messages m ON m.id=e.source_id
                LEFT JOIN desk_priority_v1 p ON p.entry_id=e.id WHERE e.namespace=? AND m.namespace=e.namespace AND m.role='user'
                AND NOT EXISTS(SELECT 1 FROM episode_explicit_retired r WHERE r.entry_id=e.id) ORDER BY e.id LIMIT 50001""",(namespace,)).fetchall()
            if len(rows)>50000:raise ValueError("Desk exceeds prototype scan limit")
            for r in rows:
                at=r["last_used"] if r["last_used"] is not None else r["recorded_at"]
                v=energy(r["energy"] if r["energy"] is not None else BASE,at,now)
                item={"ref":f"explicit:{r['id']}","text":r["quote"],"pinned":bool(r["pinned"]),"state":"source","source_kind":"explicit","energy":round(v,6)}
                score=v if policy=="energy" else at if policy=="recent" else r["uses"]
                candidates.append((item,score,at,r["uses"]))
        if include_legacy:
            with closing(sqlite3.connect(self.memory.db)) as c:
                c.row_factory=sqlite3.Row
                rows=c.execute("SELECT id,content,energy,pinned,last_used FROM facts WHERE namespace=? ORDER BY id LIMIT 50001",(namespace,)).fetchall()
                if len(rows)>50000:raise ValueError("Legacy desk exceeds prototype scan limit")
                for r in rows:
                    at=r["last_used"] or 0
                    v=float(r["energy"] or 0)
                    if not math.isfinite(v):continue
                    v=max(0.,min(1.,v))
                    item={"ref":f"library:{r['id']}","text":r["content"],"pinned":bool(r["pinned"]),"state":"active","source_kind":"fact","energy":round(v,6)}
                    score=v if policy=="energy" else at if policy=="recent" else 0
                    candidates.append((item,score,at,0))
        candidates.sort(key=lambda x:(not x[0]["pinned"],-x[1],-x[2],x[0]["ref"]))
        if policy=="hybrid":
            # Fixed interleave, no model or workload-specific routing. Pinned always first.
            pinned=[x for x in candidates if x[0]["pinned"]]
            others=[x for x in candidates if not x[0]["pinned"]]
            recent=iter(sorted(others,key=lambda x:(-x[2],x[0]["ref"])))
            frequent=iter(sorted(others,key=lambda x:(-x[3],-x[2],x[0]["ref"])))
            ordered=list(pinned);seen={x[0]["ref"] for x in pinned}
            for _ in range(len(others)):
                for stream in (recent,frequent):
                    for x in stream:
                        if x[0]["ref"] not in seen:
                            ordered.append(x);seen.add(x[0]["ref"]);break
            candidates=ordered
        items=[];skipped=0
        for item,_,_,_ in candidates:
            if len(items)>=limit:break
            if size(items+[item])>char_budget:skipped+=1;continue
            items.append(item)
        return {"namespace":namespace,"items":items,"char_budget":char_budget,"item_chars":size(items),"eligible":len(candidates),"omitted":len(candidates)-len(items),"oversize_skipped":skipped,"policy":policy,"read_only":True,
                "note":"Priority is for desk selection only, not truth or semantic relevance. Retired entries excluded. No automatic retirement. Legacy energy is preexisting, not calibrated to explicit energy. Independent snapshots; budget covers serialized items, not entire response."}
