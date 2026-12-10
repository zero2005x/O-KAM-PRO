"""Small instruction-backed models for callback table and return-path review.

No target execution. External callees are recorded, not executed; their normal
return and compiler ABI preservation are explicit assumptions.
"""
import hi3861l_isa as isa
import hi3861l_send_arithmetic as arithmetic
BASE=0x40D3C0


def table(code, which):
    sp=0x100000
    if which==1:
        regs,memory,trace=arithmetic.run_slice(code,0x48DD62,0x48DD9C,{"sp":sp},{})
    elif which==2:
        regs,memory,trace=arithmetic.run_slice(code,0x48DDF0,0x48DDF2,{"sp":sp},{})
        regs,memory,tail=arithmetic.run_slice(code,0x48DDF4,0x48DE2C,regs,memory)
        trace+=tail
    else:
        raise ValueError(which)
    start=regs["a0"]
    if any(start+i not in memory for i in range(28)):
        raise ValueError("callback table has uninitialized/missing bytes")
    return {"base_offset":hex(start-sp),
            "callbacks":[arithmetic.get_word(memory,start+4*i) for i in range(7)],
            "trace":trace}


def walk(code,start,end,regs,memory,record_calls):
    ctx=isa.DecodeContext.create(code,BASE)
    regs=dict(regs);memory=dict(memory);pc=start;calls=[];trace=[]
    for _ in range(128):
        if pc<start or pc>=end:break
        ins=isa.decode_one(ctx,pc-BASE)
        if ins["unknown"]:raise ValueError("unknown callback path")
        m=ins.get("mnemonic");nxt=pc+ins["length"];target=isa._branch_target(ins)
        args=ins["text"].partition(" ")[2].split(",")
        args=[x.strip() for x in args]
        if m in ("ret","c.jr"):break
        if m in ("j","c.j"):
            nxt=target
        elif m in ("c.beqz","c.bnez"):
            zero=regs[args[0]]==0
            if zero == (m=="c.beqz"):nxt=target
        elif m in ("beq","bne"):
            eq=regs[args[0]]==regs[args[1]]
            if eq == (m=="beq"):nxt=target
        elif m in ("jal","c.jal","c.jalr"):
            if m=="c.jalr":target=regs[args[0]]
            if record_calls(target):
                calls.append({"site":hex(pc),"target":hex(target),
                              "a0":regs.get("a0"),"a1":regs.get("a1")})
            # External call not executed; ABI/normal-return assumptions apply.
        else:
            regs,memory,_=arithmetic.run_slice(code,pc,nxt,regs,memory)
        trace.append({"runtime":hex(pc),"bytes":ins["bytes"],"text":ins["text"],"next":hex(nxt)})
        pc=nxt
    else:raise ValueError("callback path loop did not terminate")
    return {"calls":calls,"trace":trace,"memory":memory}


def completion(code,node_present=True,type_byte=0):
    node=0x20000;obj=0x30000
    memory={node+0x14:type_byte}
    arithmetic.put_word(memory,node+0x10,obj)
    out=walk(code,0x48CE78,0x48CEC4,{"a0":node if node_present else 0},
             memory,lambda t:t!=0x3FA844)
    calls=out["calls"]
    return {"node_present":node_present,"type":type_byte,"calls":calls,"trace":out["trace"],
            "append_pool_call":any(x["target"]=="0x48dca4" for x in calls),
            "resource_calls":[x for x in calls if x["target"]!="0x48dca4"],
            "assumption":"external helpers return normally and preserve required ABI state; actual resource release not executed"}


def pump_slot(code,channel_present=True,callback_present=True,node_present=True):
    table_addr=0x50000;channel=0x60000;cb=0x48CE78
    memory={}
    arithmetic.put_word(memory,0xEB250,channel if channel_present else 0)
    arithmetic.put_word(memory,channel+0x10,cb if callback_present else 0)
    arithmetic.put_word(memory,table_addr+0xc,0x20000 if node_present else 0)
    out=walk(code,0x48D2F4,0x48D312,
             {"s0":table_addr,"s1":0,"s4":table_addr,"s5":0xEB250},memory,lambda t:True)
    return {"callback_calls":out["calls"],
            "entry_cleared":arithmetic.get_word(out["memory"],table_addr+0xc)==0,
            "trace":out["trace"],
            "assumption":"if callback is invoked it returns normally and preserves callee-saved state"}


def block_requests(code,blocks):
    idx=0x70000;node=0x71000;dest=0x72000
    memory={};arithmetic.put_word(memory,idx,0);requests=[]
    for n,(pointer,length) in enumerate(blocks):
        arithmetic.put_word(memory,node+8*n,pointer)
        arithmetic.put_word(memory,node+8*n+4,length)
        regs,memory,trace=arithmetic.run_slice(code,0x48D582,0x48D598,
            {"s1":idx,"s2":node+8*n,"s3":n,"s4":dest},memory)
        requests.append({"dest":regs["a0"],"index":regs["a1"],
                         "pointer":regs["a2"],"length":regs["a3"],"trace":trace})
    return requests
