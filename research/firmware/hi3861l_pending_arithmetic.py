"""Instruction-backed descriptor byte packing and submit-loop model.

Local arithmetic only: no ROM, MCU, hardware writes or device execution.
Inputs describe the successful, zero-initialized descriptor construction path.
"""
from pathlib import Path
import hi3861l_isa as isa
import hi3861l_send_arithmetic as arithmetic

BASE = 0x40D3C0
DESC = 0x20000


def descriptor(code, spans):
    memory = {DESC+i:0 for i in range(0x58)}
    trace = []
    for index, span in enumerate(spans):
        _, memory, steps = arithmetic.run_slice(
            code, 0x48DB06, 0x48DB10,
            {"s1":DESC,"s2":index,"a0":span}, memory)
        trace.extend(steps)
    return bytearray(memory[DESC+i] for i in range(0x58)), trace


def signed32(v):
    return v-(1<<32) if v & 0x80000000 else v


def count_loop(code, descriptor_bytes, count):
    if len(descriptor_bytes) != 0x58 or not 0 <= count <= 0x40:
        raise ValueError("count-loop model requires descriptor88/count0..64")
    regs = {"s0":DESC,"s1":count}
    memory = {DESC+i:v for i,v in enumerate(descriptor_bytes)}
    ctx = isa.DecodeContext.create(code,BASE)
    pc = 0x490E98
    trace = []
    for _ in range(256):
        if pc == 0x490E7A:
            break
        ins = isa.decode_one(ctx,pc-BASE)
        if ins["unknown"]:
            raise ValueError("unknown in submit count loop")
        m = ins.get("mnemonic")
        nxt = pc+ins["length"]
        taken = None
        if m in ("c.j","j"):
            nxt = isa._branch_target(ins)
        elif m == "bge":
            args = [a.strip() for a in ins["op_str"].split(",")]
            taken = signed32(regs[args[0]]) >= signed32(regs[args[1]])
            if taken:
                nxt = isa._branch_target(ins)
        else:
            regs,memory,_ = arithmetic.run_slice(code,pc,nxt,regs,memory)
        trace.append({"runtime":hex(pc),"bytes":ins["bytes"],"text":ins["text"],
                      "taken":taken,"offset_after":regs.get("a5")})
        pc=nxt
    else:
        raise ValueError("submit count loop did not terminate")
    addresses = sorted(a for a in memory if 0x40340140<=a<0x40340200 and a%4==0)
    writes = [{"addr":hex(a),"value":arithmetic.get_word(memory,a)} for a in addresses]
    return {"writes":writes,"words":[w["value"] for w in writes],"trace":trace}
