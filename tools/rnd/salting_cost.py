import sys
sys.path.insert(0,"tools/rnd"); sys.path.insert(0,"tools/dr"); sys.path.insert(0,".")
import experiment as X, cohorts
from sluci import linkage as L
d=cohorts.generate(11)
for name,mk in (("none",lambda r:""),("exact year",lambda r:str(r["year"]) if r["year"] else ""),("decade",lambda r:str(r["year"]//10) if r["year"] else "")):
    out={}
    for lab,(A,B) in d.items():
        EA=[L.encode(r["parts"],"N1",salt=mk(r)) for r in A]; EB=[L.encode(r["parts"],"N1",salt=mk(r)) for r in B]
        hit=0
        for i,fa in enumerate(EA):
            for j,fb in enumerate(EB):
                if A[i]["pid"]!=B[j]["pid"]: continue
                s,st=L.part_score(fa,fb); hit+= s>=0.84
        out[lab[:2]]=round(hit/len(A),2)
    print(name,out,flush=True)
