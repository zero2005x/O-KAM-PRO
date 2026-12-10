from pathlib import Path
import subprocess,sys,json,hashlib,tempfile,argparse
ROOT=Path(__file__).resolve().parents[2]
FW=ROOT/'research/firmware'
ap=argparse.ArgumentParser()
ap.add_argument('--out-dir',type=Path,default=FW/'acceptance_20261025')
args=ap.parse_args()
OUT=args.out_dir; OUT.mkdir(parents=True,exist_ok=True)
inputs=[FW/'analysis/hi3861_code.bin',FW/'rootfs_extract/usr/bin/encoder',FW/'firmware_48.101.170.15.bin',FW/'rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko']
before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
runs=[]
def run(args,expected=0):
 p=subprocess.run([sys.executable,*args],cwd=ROOT,capture_output=True,text=True)
 runs.append(dict(command=[sys.executable,*args],expected=expected,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr))
 return p.returncode==expected
ok=True
for f,args in [('hi3861l_isa.py',['--self-test']),('hi3861l_static.py',[]),('hi3861l_memmap.py',[]),('hi3861l_dispatcher.py',[]),('hi3861l_response.py',[]),('hi3861l_send_object.py',[]),('hi3861l_pending_consumer.py',[]),('hi3861l_submit_completion.py',[]),('hi3861l_rom_abi_sources.py',[]),('hi3861l_sdio_host_consumer.py',[]),('hi3861l_payload_roundtrip.py',[]),('hi3861l_host_lifetime.py',[]),('hi3861l_alias_effects.py',[]),('hi3861l_ownership.py',[])]:
 ok=run([str(FW/f),*args]) and ok
with tempfile.TemporaryDirectory(prefix='hi3861-acceptance-') as td:
 td=Path(td)
 for f,args in [('hi3861l_dispatcher.py',['--asm',str(td/'d.asm')]),('hi3861l_response.py',['--asm',str(td/'r.asm'),'--samples',str(td/'s.json')]),('hi3861l_static.py',['--csv',str(td/'c.csv'),'--out-dir',str(td/'analysis')]),('hi3861l_send_object.py',['--asm',str(td/'so.asm'),'--helpers',str(td/'h.json')]),('hi3861l_pending_consumer.py',['--asm',str(td/'pc.asm')]),('hi3861l_submit_completion.py',['--asm',str(td/'sc.asm')]),('hi3861l_rom_abi_sources.py',['--out',str(td/'abi.json')]),('hi3861l_sdio_host_consumer.py',['--json',str(td/'host.json')]),('hi3861l_payload_roundtrip.py',['--json',str(td/'rt.json')]),('hi3861l_host_lifetime.py',['--json',str(td/'life.json')]),('hi3861l_alias_effects.py',['--json',str(td/'alias.json')]),('hi3861l_ownership.py',['--json',str(td/'own.json')])]:
  ok=run([str(FW/f),'--json',str(td/(f+'.json')),*args,'--force-check-failure'],1) and ok
ok=run(['-m','unittest','discover','-s',str(FW/'tests'),'-v']) and ok
after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
data=dict(runs=runs,input_sha256_before=before,input_sha256_after=after,inputs_unchanged=before==after,success=ok and before==after)
(OUT/'validation.json').write_text(json.dumps(data,indent=2)+'\n')
d=json.loads((FW/'dispatcher_evidence.json').read_text())
print(json.dumps(dict(success=data['success'],inputs_unchanged=data['inputs_unchanged'],runs=[(x['command'][1:3],x['returncode']) for x in runs],instructions=len(d['dispatcher']['instructions']),blocks=len(d['dispatcher']['blocks'])),indent=2))
raise SystemExit(0 if data['success'] else 1)
