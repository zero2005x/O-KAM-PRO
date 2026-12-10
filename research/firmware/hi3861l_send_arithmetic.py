"""Narrow static arithmetic interpreter for reviewed send/header success paths.

This executes decoded arithmetic in an analysis model, not target code. ROM
calls are not executed. The one permitted call substitutes a supplied headroom
value for the separately decoded 0x48d408 getter.
"""
import re
import hi3861l_isa as isa

BASE = 0x40D3C0
MASK = 0xFFFFFFFF


def run_slice(code, start, end, regs, memory, getter=None):
    regs = dict(regs)
    regs["zero"] = 0
    memory = dict(memory)
    trace = []
    def load(addr, n):
        return sum(memory.get(addr+i, 0) << (8*i) for i in range(n))
    def store(addr, value, n):
        for i in range(n):
            memory[addr+i] = (value >> (8*i)) & 255
    def memop(text):
        match = re.fullmatch(r"([^,]+),\s*([^()]+)\(([^()]+)\)", text)
        if not match:
            raise ValueError("unsupported memory operand: " + text)
        reg, delta, base = match.groups()
        return reg.strip(), (regs[base] + int(delta, 0)) & MASK
    for ins in isa.disassemble(code, start-BASE, end-BASE, BASE):
        if ins["unknown"]:
            raise ValueError("unknown arithmetic instruction")
        text = ins["text"]
        m, _, ops = text.partition(" ")
        args = [x.strip() for x in ops.split(",")]
        if ins.get("kind") == "lli":
            regs[ins["rd_name"]] = ins["imm"]
        elif m in ("c.lw", "lw", "c.lwsp", "c.lbu", "lbu"):
            dest, addr = memop(ops)
            regs[dest] = load(addr, 1 if m.endswith("lbu") else 4)
        elif m in ("c.sw", "sw", "c.swsp", "c.sb", "sb"):
            src, addr = memop(ops)
            store(addr, regs[src], 1 if m.endswith("sb") else 4)
        elif m == "c.mv":
            regs[args[0]] = regs[args[1]]
        elif m == "c.addi4spn":
            regs[args[0]] = (regs[args[1]]+int(args[2],0)) & MASK
        elif m == "c.li":
            regs[args[0]] = int(args[1],0) & MASK
        elif m == "add":
            regs[args[0]] = (regs[args[1]] + regs[args[2]]) & MASK
        elif m in ("c.add", "c.sub", "c.or", "c.and"):
            dest, src = args
            a, b = regs[dest], regs[src]
            regs[dest] = {"c.add": lambda:a+b, "c.sub":lambda:a-b,
                          "c.or":lambda:a|b, "c.and":lambda:a&b}[m]() & MASK
        elif m in ("addi", "andi", "slli", "srli"):
            dest, src, imm = args
            a, b = regs[src], int(imm, 0)
            regs[dest] = {"addi":lambda:a+b, "andi":lambda:a&b,
                          "slli":lambda:a<<b, "srli":lambda:a>>b}[m]() & MASK
        elif m in ("c.addi", "c.andi", "c.slli", "c.srli"):
            dest, imm = args
            a, b = regs[dest], int(imm, 0)
            regs[dest] = {"c.addi":lambda:a+b, "c.andi":lambda:a&b,
                          "c.slli":lambda:a<<b, "c.srli":lambda:a>>b}[m]() & MASK
        elif m in ("jal", "c.jal"):
            if isa._branch_target(ins) != 0x48D408 or getter is None:
                raise ValueError("unmodeled call: " + text)
            regs["a0"] = getter
        else:
            raise ValueError("unsupported arithmetic instruction: " + text)
        regs["zero"] = 0
        trace.append({"runtime": hex(ins["addr"]), "bytes": ins["bytes"], "text": text,
                      "a0": regs.get("a0"), "a4": regs.get("a4"), "a5": regs.get("a5")})
    return regs, memory, trace


def put_word(memory, addr, value):
    for i in range(4):
        memory[addr+i] = (value >> (8*i)) & 255


def get_word(memory, addr):
    return sum(memory[addr+i] << (8*i) for i in range(4))


def adjustment(code, payload, length, g, round_node=True):
    obj, node = 0x20000, 0x21000
    mem = {}
    for offset, value in [(0x54, payload), (0x50, payload-0x40), (0x0C, length)]:
        put_word(mem, obj+offset, value)
    r, mem, t1 = run_slice(code, 0x48D10C, 0x48D112,
                           {"s0":obj, "a0":g}, mem)
    r, mem, t2 = run_slice(code, 0x48D128, 0x48D130, r, mem)
    raw = get_word(mem, obj+0x0C)
    r, mem, t3 = run_slice(code, 0x48CFD4, 0x48CFD6,
                           {"s1":obj, "s0":node}, mem)
    trace = t1+t2+t3
    if round_node:
        r, mem, t4 = run_slice(code, 0x48CFDA, 0x48CFDE, r, mem)
        trace += t4
    r, mem, t5 = run_slice(code, 0x48CFDE, 0x48CFE0, r, mem)
    return {"payload_pointer":payload, "header_pointer":get_word(mem,obj+0x54),
            "object_0c":raw, "node4":get_word(mem,node+4),
            "constructor_flag_zero":round_node, "trace":trace+t5}


def header(code, length, g=0x40, seq=0, opt0=1, opt4=0, opt8=0, previous=(0,0,0,0)):
    h, options, sp = 0x1000, 0x30000, 0x40000
    mem = {h+i:b for i,b in enumerate(previous)}
    for delta,value in [(0,opt0),(4,opt4),(8,opt8)]:
        put_word(mem,options+delta,value)
    mem[0xEBCFD] = seq
    _, mem, trace = run_slice(code, 0x48D45C, 0x48D4C6,
                              {"s0":h,"a1":length,"a2":options,"sp":sp},mem,getter=g)
    return {"bytes":[mem[h+i] for i in range(4)],"next_seq":mem[0xEBCFD],"trace":trace}
