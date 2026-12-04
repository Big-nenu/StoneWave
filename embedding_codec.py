"""Experimental mixed JSON / tagged little-endian float32 embedding codec.
Binary is lossless relative to float32, not arbitrary JSON float64.
"""
import json,sqlite3
from contextlib import closing
import numpy as np
MAGIC=b"SWF1"
def array(value):
    if isinstance(value,(bytes,bytearray,memoryview)):
        data=bytes(value)
        if not data.startswith(MAGIC) or (len(data)-4)%4:raise ValueError("Invalid embedding binary")
        v=np.frombuffer(data,dtype="<f4",offset=4)
    else:v=np.asarray(json.loads(value),dtype=np.float32)
    if v.ndim!=1 or not 1<=v.size<=8192 or not np.isfinite(v).all():raise ValueError("Invalid embedding")
    return v
def decode(value):return array(value).tolist() if isinstance(value,(bytes,bytearray,memoryview)) else json.loads(value)
def encode(v,binary=False):
    if not binary:return json.dumps(v)
    a=np.asarray(v,dtype="<f4")
    if a.ndim!=1 or not 1<=a.size<=8192 or not np.isfinite(a).all():raise ValueError("Invalid embedding")
    return MAGIC+a.tobytes()
def convert_fixture(db,*,to_binary=True):
    """Explicit experimental conversion. Transactional, no model inference.
    Caller must use an isolated database; old StoneWave cannot read binary.
    """
    count=0
    with closing(sqlite3.connect(db)) as c,c:
        c.execute("BEGIN IMMEDIATE")
        for table in ("facts","archived_facts","trash","conclusions"):
            for fid,raw in c.execute(f"SELECT id,embedding FROM {table}").fetchall():
                if isinstance(raw,bytes)==to_binary:continue
                v=array(raw)
                c.execute(f"UPDATE {table} SET embedding=? WHERE id=?",(encode(v.tolist(),to_binary),fid));count+=1
    return count
