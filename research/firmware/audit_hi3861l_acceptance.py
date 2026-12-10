from pathlib import Path
import hashlib, importlib.util, json, shutil, struct, subprocess, sys, tempfile
HERE=Path(__file__).resolve().parent
OUT=HERE/'acceptance_20261024'
OUT.mkdir(exist_ok=True)
result={'python':sys.version,'runs':{}}
with tempfile.TemporaryDirectory(prefix='hi3861-acceptance-') as tmp:
    work=Path(tmp)/'research/firmware'
    files=['hi3861l_image.py','hi3861l_static.py','hi3861l_memmap.py','hichannel_static.py','firmware_48.101.170.15.bin','rootfs_extract/usr/bin/encoder','rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko']
    for name in files:
        p=work/name
        p.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(HERE/name,p)
    result['inputs_sha256']={n:hashlib.sha256((HERE/n).read_bytes()).hexdigest() for n in files}
    for script,args in [('hi3861l_static.py',[]),('hi3861l_memmap.py',['--load-base','0x40d3c0']),('hichannel_static.py',[])]:
        p=subprocess.run([sys.executable,str(work/script),*args],capture_output=True,text=True)
        result['runs'][script]={'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
    for n in ['hi3861l_static.json','hi3861l_memmap.json','hichannel_static.json']:
        if (work/n).exists(): shutil.copyfile(work/n,OUT/('reproduced_'+n))
    code=(work/'analysis/hi3861_code.bin').read_bytes()
    result['code_sha256']=hashlib.sha256(code).hexdigest()
    spec=importlib.util.spec_from_file_location('audit_mm',work/'hi3861l_memmap.py')
    mm=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)
    result['nearby_bases']=[]
    for b in [0x40D3BC,0x40D3C0,0x40D3C4,0x40D400]:
        t=mm.trace(code,b)
        s=mm.summarize(t,len(code))
        c3,c4=t['data_copies'][2:]
        s['chain_contiguous']=c3['dest']+c3['size']==c4['dest'] and c4['dest']+c4['size']==t['bss_clears'][3]['start']
        result['nearby_bases'].append(s)
    t=mm.trace(code,0x40D3C0)
    c4=t['data_copies'][3]
    base=0x40D3C0
    flash=base+0x93574
    enc=(work/'rootfs_extract/usr/bin/encoder').read_bytes()
    entries=[]
    for i in range(62):
        np,hp,cid=struct.unpack_from('<III',code,0x93574+i*12)
        off=np-base
        assert 0<=off<len(code)
        name=code[off:code.index(0,off)].decode('ascii')
        host=enc[0x4BA0BC+i*45:0x4BA0BC+i*45+40].split(b'\0')[0].decode('ascii') if i<61 else None
        entries.append(dict(index=i,name=name,host_name=host,name_ptr=hex(np),handler_ptr=hex(hp),mcu_id=cid))
    result['independent_descriptor']=dict(entries=entries,count=len(entries),first_61_ids_plus_one=all(e['mcu_id']==e['index']+1 for e in entries[:61]),name_differences=[e for e in entries[:61] if e['name']!=e['host_name']],null_handlers_first_61=[e['index'] for e in entries[:61] if e['handler_ptr']=='0x0'],sentinel=entries[-1],flash_table=hex(flash),ram_table_after_copy4=hex(c4['dest']+flash-c4['src']),table_end=hex(flash+62*12),copy4_contains_whole_table=c4['src']<=flash and flash+62*12<=c4['src']+c4['size'])
    from capstone import Cs,CS_ARCH_RISCV,CS_MODE_RISCV32,CS_MODE_RISCVC
    import capstone
    result['capstone']=capstone.__version__
    md=Cs(CS_ARCH_RISCV,CS_MODE_RISCV32|CS_MODE_RISCVC)
    for label,start,end in [('version_handler',0xEA42,0xEACC),('startup',0x4E000,0x4E280)]:
        (OUT/(label+'.asm')).write_text('\n'.join(f'image {i.address-base:#08x} runtime {i.address:#010x} {i.bytes.hex():12} {i.mnemonic} {i.op_str}' for i in md.disasm(code[start:end],base+start))+'\n')
    result['source_inputs_unchanged']=all(hashlib.sha256((HERE/n).read_bytes()).hexdigest()==v for n,v in result['inputs_sha256'].items())
(OUT/'audit.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
print(json.dumps({'runs':{k:v['returncode'] for k,v in result['runs'].items()},'nearby_bases':[{'base':hex(b['base']),'accepted':b['accepted'],'chain':b['chain_contiguous']} for b in result['nearby_bases']],'ram_table':result['independent_descriptor']['ram_table_after_copy4'],'source_inputs_unchanged':result['source_inputs_unchanged']},indent=2))
