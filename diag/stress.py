import sys,os,random,time,tempfile,shutil
from pathlib import Path
sys.path[:0]=["cli","courses/msg-bus/tests"]
import crux_test,s11
sol=Path(sys.argv[1]); n=int(sys.argv[2]); end=time.time()+float(sys.argv[3])
tmp=Path(tempfile.mkdtemp()); ctx=crux_test.Ctx(sol,["x"],tmp,1)
exe=s11.kit.compile_counted(ctx); i=0
while i<n and time.time()<end:
    i+=1
    try: print(i, s11.short_pause(ctx,exe), round(s11.all_pause(ctx,exe)/2**20,1), flush=True)
    except BaseException as e: print(i,"FAIL",type(e).__name__,e,getattr(e,'expected',''),getattr(e,'actual',''),flush=True)
shutil.rmtree(tmp,True)
