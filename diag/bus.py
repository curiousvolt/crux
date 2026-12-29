import subprocess,sys,time
ps=[subprocess.Popen([sys.executable,"diag/stress.py",s,"1000","420"],stdout=open(f"diag/o{i}","w"),stderr=subprocess.STDOUT)
    for i,s in enumerate(["courses/msg-bus/reference","courses/msg-bus/broken/backpressure-six-mib-each"]*4)]
for p in ps: p.wait()
import collections
for i in range(len(ps)):
    c=collections.Counter(" ".join(l.split(" ")[1:]).strip()[:700] for l in open(f"diag/o{i}",errors="replace"))
    print("==",i,flush=True)
    for k,v in c.most_common(12): print(v,k,flush=True)
