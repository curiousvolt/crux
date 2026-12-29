import json,subprocess,sys,time
c=json.load(open("courses/crash-db/course.json",encoding="utf-8"))
for s in c["stages"]:
    t=time.time(); r=subprocess.run([sys.executable,"cli/runner.py","--course","crash-db","--stage",s["id"],"--solution","courses/crash-db/reference"],capture_output=True,text=True)
    print(s["id"],round(time.time()-t,1),r.stdout[:200],flush=True)
