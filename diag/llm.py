import subprocess,sys
from concurrent.futures import ThreadPoolExecutor
A="courses/llm-engine/"
jobs=[(A+d,s,"1") for d in ("alternatives/attention-values-in-8-bits","alternatives/attention-largest-number-apart") for s in ("attention","layer","logits","generate","sample","chat")]+[(A+"broken/attention-blocks-of-8-bits","attention",x) for x in "123"]
def go(j):
    return j,subprocess.run([sys.executable,"cli/runner.py","--course","llm-engine","--stage",j[1],"--solution",j[0],"--seed",j[2]],capture_output=True,text=True).stdout[:700]
go(jobs[1])
by={}
for j in jobs: by.setdefault(j[0],[]).append(j)
with ThreadPoolExecutor(3) as p:
    for rs in p.map(lambda js:[go(j) for j in js],by.values()):
        for r in rs: print(*r,flush=True)
