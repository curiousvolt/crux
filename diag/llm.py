import sys,shutil,math,tempfile
from pathlib import Path
sys.path[:0]=["cli","courses/llm-engine/tests"]
import crux_test,kit
A=Path("courses/llm-engine"); T=Path(tempfile.mkdtemp())
def copy(src,name):
    d=T/name; shutil.copytree(src,d,ignore=shutil.ignore_patterns(".build","__pycache__")); return d
V={"ref":copy(A/"reference","ref"),"block8":copy(A/"alternatives/attention-blocks-of-8-bits","block8"),
   "k16v8":copy(A/"alternatives/attention-values-in-8-bits","k16v8"),"k8v16":copy(A/"reference","k8v16"),"stats":copy(A/"reference","stats")}
shutil.copy("diag/mixB.hpp",V["k8v16"]/"kernels.hpp")
p=V["stats"]/"kernels.hpp"; s=p.read_bytes().decode().replace("\r\n","\n")
a="    void append(const float* k, const float* v) {\n"; assert a in s
s=s.replace(a,a+"""        for (int w = 0; w < 2; ++w) { const float* x = w ? v : k;
            for (std::size_t h = 0; h < row_; h += head_dim_) for (int b = 0; b < head_dim_; b += 32) {
                float m = 0, sq = 0; int at = 0;
                for (int d = 0; d < 32; ++d) { sq += x[h+b+d]*x[h+b+d]; if (std::fabs(x[h+b+d]) > m) { m = std::fabs(x[h+b+d]); at = b + d; } }
                std::fprintf(stderr, "S %c %p %d %d %d %g %g\\n", w ? 'v' : 'k', (void*)this, (int)size(), (int)(h/head_dim_), at, m, std::sqrt((sq-m*m)/31)); } }
""",1)
p.write_text("#include <cstdio>\n"+s if "<cstdio>" not in s else s,encoding="utf-8",newline="\n")
model=kit.model_path(); seqs=kit.golden("forward.json")["sequences"]
L={}
for n,d in V.items():
    ctx=crux_test.Ctx(d,["x"],Path(tempfile.mkdtemp()),1)
    try: L[n]=kit.compile_main(ctx)
    except BaseException as e: print("compile",n,e,getattr(e,"actual",""),flush=True)
for n in ("ref","block8","k16v8","k8v16"):
    if n not in L: continue
    for sq in seqs:
        r=[]
        for l in (1,2,14,28):
            w=sq["hidden"][str(l)]; g=[float(x) for x in L[n].run(["hidden",model,l],stdin=" ".join(map(str,sq["ids"])).encode(),timeout=200).lines()]
            r.append(round(math.dist(g,w)/math.hypot(*w),4))
        print(n,len(sq["ids"]),r,flush=True)
sq=max(seqs,key=lambda s:len(s["ids"]))
out=L["stats"].run(["hidden",model,28],stdin=" ".join(map(str,sq["ids"])).encode(),timeout=300).stderr.decode()
caches=[]; rows=[]
for l in out.splitlines():
    if not l.startswith("S "): continue
    _,w,c,pos,h,at,m,r=l.split()
    if c not in caches: caches.append(c)
    rows.append((w,caches.index(c),int(pos),int(h),int(at),float(m),float(r)))
print("rows",len(rows),"caches",len(caches))
import statistics as st,collections
for w in "kv":
    for layer in range(len(caches)):
        x=[(q[5]/(q[6] or 1e-9),q) for q in rows if q[0]==w and q[1]==layer]
        x.sort(key=lambda y:-y[0])
        if x: print(w,layer,"max/rms: largest %.1f median %.1f p90 %.1f"%(x[0][0],x[len(x)//2][0],x[len(x)//10][0]),"at pos,head,dim",x[0][1][2:5],"val %.3g rms %.3g"%x[0][1][5:])
    big=collections.Counter((q[3],q[4]) for q in rows if q[0]==w and q[1]==0 and q[5]>8*q[6]); print(w,"layer0 places >8x",big.most_common(8),"positions",len(sq["ids"]))
