#!/usr/bin/env python3
"""Bounded alias/callee effect summary for the mode0 wrapper RX path.

This records reviewed callback sites and annotated summaries. Concrete
instruction-slice examples exercise alias and partial-write effects; they do
not establish a CFG-wide alias analysis or a complete call inventory.
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hi3861l_sdio_host_consumer as h
import hi3861l_host_lifetime as life
import hi3861l_wrapper_identity as wi

CALLBACK_WORDS = {23996: '0000828c', 24000: '00004390', 24004: '02190300', 24008: '07006330', 24012: '03006328', 24016: '0c006014', 24020: '00000000', 24024: '1400828c', 24028: '09f84000', 24032: '00000000', 24068: '0c00838c', 24072: '2e006014', 24076: '21808000', 24260: '1400028e', 24264: '09f84000', 24268: '00000000', 14176: '0d006410', 14180: '21f00000', 14184: '0b006010', 14196: 'e8ff7e24', 14268: '0700c013', 14272: '00000000', 14288: '1400c28f', 14292: '09f84000', 14296: '2120c003', 15012: '1400028e', 15016: 'e0ff4010', 15020: '00000000', 15024: '09f84000', 15028: '21200002', 25416: '0000023c', 25420: 'fc564224', 25424: '140002ae', 22292: '0c00828c', 22296: '27004010', 22456: '0800848c', 22460: 'f6ff8010', 22464: '0000023c', 22468: '00004224', 22472: '09f84000', 22480: '0000193c', 22484: '00003927', 22496: '21200002', 22504: '08002003'}

KO = HERE / "rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko"
OUT = HERE / "alias_effects_evidence.json"
KO_SHA = "49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441"


def sha(b): return hashlib.sha256(b).hexdigest()


def insns(obj, name):
    f = h.function_slice(obj, name)
    return f, {i["addr"]: i for i in h.disassemble(f)}


def call_site(obj, fn, site, target):
    f, ins = insns(obj, fn)
    i = ins[site]
    return {"function": fn, "site": hex(site), "bytes": f["bytes"][site-f["module_addr"]:site-f["module_addr"]+4].hex(),
            "text": i["text"], "target": target,
            "named_target": (h.reloc_at(obj, site-4) or {}).get("sym_name")}


def direct_store_scan(obj):
    """Existing fixed-register scan, retained only as a local fact."""
    life_ev = life.analyze(obj["data"], allow_mutated=True)
    return {"field_stores": life_ev["post_constructor_payload_field_stores"],
            "scope": "SW only, chosen base registers and exact offsets; no alias/SB/SH/callee proof",
            "status": "local-direct-scan-only"}


def parser_guard_model(obj, typ, mode):
    """Execute the actual parser entry guards; caller/lifetime not established."""
    if not 0<=typ<=7:raise ValueError('HCC type must be 0..7')
    _, ins=insns(obj,'hcc_adapt_rx_data_process')
    regs={0:0,4:0x100000};words={0x100000:0x200000,0x10000c:mode};bytes_={0x200000:typ<<4}
    pc=0x5dbc;trace=[]
    def step(i):
        op,rs,rt,rd=i['op'],i['rs'],i['rt'],i['rd']
        try:
            if op==0x23:regs[rt]=words[regs[rs]+i['simm']]
            elif op==0x24:regs[rt]=bytes_[regs[rs]+i['simm']]
            elif op==0xc:regs[rt]=regs[rs]&i['imm']
            elif op==0xa:regs[rt]=int(regs[rs]<i['simm'])
            elif op==0 and i['fn']==2:regs[rd]=regs[rt]>>i['sh']
            elif op==0 and i['fn']==0x21:regs[rd]=(regs[rs]+regs[rt])&0xffffffff
            elif i['word']==0:pass
            else:raise ValueError('unmodeled guard instruction')
        except KeyError as exc:raise ValueError('unknown guard input/register') from exc
        regs[0]=0;trace.append(hex(i['addr']))
    for _ in range(20):
        if pc in (0x5dd8,0x5ec4,0x5e10):
            return dict(type=typ,mode=mode,next_pc=hex(pc),callback_reached=pc!=0x5e10,
                        call_site=None if pc==0x5e10 else hex(pc+4),trace=trace,
                        scope='parser-entry conditions only; preservation before entry is not proved')
        i=ins[pc]
        if i['op'] in (4,5):
            eq=regs[i['rs']]==regs[i['rt']];taken=eq if i['op']==4 else not eq
            trace.append(hex(pc));step(ins[pc+4]);pc=i['branch'] if taken else pc+8
        else:step(i);pc+=4
    raise ValueError('guard did not terminate')


def callback_binding(obj):
    ref=wi.resolve_hi_lo(obj,0x6348,0x634c)
    names=[x['name'] for x in obj['symbols'] if x['size'] and x['shndx']<len(obj['sections']) and
           obj['sections'][x['shndx']]['name']==ref['section'] and x['value']==ref['offset']]
    return dict(reference=ref,resolved_names=names,store='0x6350: W+0x14',
                status='constructor-bound local target; future pointer preservation remains conditional')


def unknown_edges(obj):
    spec=[('hcc_adapt_rx_data_process',0x5dd8,0x5ddc,0x5de0,'W_current','type>=3 at parser entry'),
          ('hcc_adapt_rx_data_process',0x5ec4,0x5ec8,0x5ecc,'W_current','W.mode!=0 after type<3; not a short-buffer guard'),
          ('hcc_transfer_rx_data_handler',0x37d0,0x37d4,0x37d8,'W_old','dequeued RX-list wrapper from node-0x18 at0x3774; 0x37bc only tests it'),
          ('hcc_transfer_rx_data_handler',0x3aa4,0x3ab0,0x3ab4,'W_cleanup','transfer-error cleanup wrapper')]
    rows=[]
    for fn,load,call,delay,receiver,guard in spec:
        f, ins=insns(obj,fn)
        def ev(a):return dict(site=hex(a),bytes=f['bytes'][a-f['module_addr']:a-f['module_addr']+4].hex(),text=ins[a]['text'])
        rows.append(dict(edge=fn+': W+0x14 indirect call',site=hex(call),load_site=hex(load),
                         receiver=receiver,guard=guard,instructions=[ev(load),ev(call),ev(delay)],
                         effect='constructor-bound mode0 target can consume skb and free wrapper; if W+0x14 changed, effect is unknown',
                         target_status='local hcc_adapt_mem_free candidate under constructor binding, not arbitrary unknown by default'))
    return rows


def callee_summaries(obj):
    return [
        {"callee": "hcc_structure_conversion", "writes": ["W+0", "W+4", "W+8", "W+0xc"],
         "reads": ["S+0xa4", "S+0x50"], "escape": "returns W to RX allocation/list caller", "status": "L2 local"},
        {"callee": "hcc_adapt_alloc_unc_buf", "writes": ["S payload/len via skb_put"],
         "reads": [], "escape": "S local; W created by conversion", "status": "L2 local call site"},
        {"callee": "oal_sdio_build_rx_list", "writes": ["W+0x18", "W+0x1c"],
         "reads": ["W+0/+4 indirectly via SG"], "escape": "allocator callback", "status": "L2 direct stores; callback alias conditional"},
        {"callee": "oal_sdio_transfer_list", "writes": [], "reads": ["W+0", "W+4"],
         "escape": "passes list to sglist", "status": "L2 direct source reads"},
        {"callee": "oal_sdio_tranfer_sglist_memory", "writes": ["scatterlist table"],
         "reads": ["W+0", "W+4"], "escape": "kernel SG table; no W pointer", "status": "L2 source reads; kernel effect conditional"},
        {"callee": "oal_sdio_transfer_scatt", "writes": ["SG entries/padding"],
         "reads": [], "escape": "SG table to MMC", "status": "L2 padding; kernel ABI conditional"},
        {"callee": "oal_mmc_io_rw_scat_extended", "writes": ["MMC request"],
         "reads": ["SG table"], "escape": "external kernel mmc_wait_for_req", "status": "ABI conditional"},
        {"callee": "hcc_transfer_rx_handler", "writes": ["W+0x18", "W+0x1c"],
         "reads": [], "escape": "RX queue", "status": "L2 direct; queue concurrency conditional"},
        {"callee": "hcc_adapt_rx_data_process", "writes": ["S+0x50", "S+0xa4"],
         "reads": ["W+0", "W+8", "S+0x50", "S+0xa4"],
         "escape": "type1 data pointer/length to oal_send_user_msg; type0 S to wal_rx_data_proc",
         "status": "selected reads/writes; constructor-bound local destructor on guarded paths; preservation before entry conditional"},
        {"callee": "mmc_wait_for_req", "writes": ["data buffer via DMA"], "reads": ["SG table"],
         "escape": "external kernel; W object not passed", "status": "ABI assumption"},
        {"callee": "oal_send_user_msg", "writes": ["destination netlink", "data buffer?"],
         "reads": ["data pointer", "length"], "escape": "W not passed", "status": "local function body exists; not analyzed by this summary"},
    ]


def checkpoints(base):
    return [
        {"checkpoint": "constructor_exit", "L2": ["W0=*(S+0xa4)", "W4=*(S+0x50)", "W8=S", "W12=0"],
         "status": "L2 local", "unknown": []},
        {"checkpoint": "sg_entry", "L2": ["W0 destination", "W4 length"],
         "status": "L2 direct source reads; alias/callee effects before SG not fully discharged",
         "unknown": ["unknown callback/callee could have written W before SG; not covered by fixed-register scan"]},
        {"checkpoint": "queue_entry", "L2": ["selected direct queue stores to W+0x18/+0x1c"],
         "status": "conditional", "unknown": ["W+0x14 callback on error path; queue concurrency"]},
        {"checkpoint": "parser_entry", "L2": ["parser reads W0/W8", "parser writes S+0x50/S+0xa4"],
         "status": "conditional", "unknown": ["callback binding/preservation; at entry type1 and mode0 both parser callback guards are false", "external sink ABI"]},
    ]


def analyze(ko: bytes, allow_mutated: bool = False) -> dict:
    if sha(ko) != KO_SHA and not allow_mutated:
        raise ValueError("module SHA mismatch")
    obj = h.parse_elf32(ko)
    base = life.analyze(ko, allow_mutated=True)
    edges = unknown_edges(obj)
    text=next(s['data'] for s in obj['sections'] if s['name']=='.text')
    edge_word_checks={hex(a):text[a:a+4].hex()==v for a,v in CALLBACK_WORDS.items()}
    binding=callback_binding(obj)
    guards=[parser_guard_model(obj,t,m) for t,m in [(1,0),(3,0),(1,1)]]
    callee_local=dict(name='hcc_adapt_mem_free',section_offset='0x56fc',
                     mode0='0x57b8 loads W+8; if nonnull call consume_skb at0x57c8; tail kfree(W) at0x57e8',
                     status='local call graph and fields; kernel consume/free effects are ABI assumptions')
    checks = {
        "module_sha256": sha(ko) == KO_SHA,
        "direct_store_scan": base["checks"]["no_post_constructor_payload_field_stores"],
        "sg_destination_source": base["checks"]["sg_destination_is_wrapper0"],
        "sg_length_source": base["checks"]["sg_length_is_wrapper4"],
        "queue_list_only": base["checks"]["list_node_stores_only"],
        "parser_commit_reads": base["checks"]["parser_header_read"] and base["checks"]["parser_netbuf_read"],
        "unknown_callback_edges_present": len(edges)==4,
        "constructor_callback_bound": binding["reference"]["section"]==".text" and binding["reference"]["offset"]==0x56fc and "hcc_adapt_mem_free" in binding["resolved_names"],
        "parser_entry_guard_cases": [x["call_site"] for x in guards]==[None,"0x5ddc","0x5ec8"],
        "unknown_callback_edge_words": all(edge_word_checks.values()),
        "constructor_local": base["checks"]["constructor_mode0"],
    }
    return {
        "schema": "okam.hi3861l.alias_effects.v2",
        "inputs": {"module": {"path": str(KO), "sha256": sha(ko), "size": len(ko)}},
        "direct_store_scan": direct_store_scan(obj),
        "checkpoints": checkpoints(base),
        "unknown_edges": edges,
        "callback_edges": edges,
        "legacy_field_names": {"unknown_edges":"callback inventory; target can be constructor-bound local",
                               "unknown_callback_edges_present":"inventory count, not a count of unresolved callees"},
        "callback_binding": binding,
        "parser_guard_model": guards,
        "local_callback_summary": callee_local,
        "summary_provenance": "callee_summaries/checkpoints are reviewed annotations, not generated CFG/alias proof",
        "callee_summaries": callee_summaries(obj),
        "checks": checks,
        "edge_word_checks": edge_word_checks,
        "lifetime_status": "conditional; direct fixed-register scan and local source reads do not prove alias/callee invariance",
        "proof_scope": "bounded to reviewed functions and listed unknown edges; no whole-module alias proof",
        "limitations": [
            "No runtime/wire; kernel ABI/DMA and queue concurrency remain assumptions.",
            "W+0x14 binds to a local destructor at construction; mutated pointers remain unknown. Type1/mode0 entry guards exclude the two parser callbacks conditionally.",
            "Parser writes S+0x50/+0xa4; W fields are not proven immutable after parser entry.",
            "Fixed-register SW scan does not cover alias, SB/SH or unknown callee effects.",
        ],
    }


class AliasState:
    """Concrete instruction-slice counterexamples, not a whole-function analysis."""
    def __init__(self):
        self.W=0x100000;self.S=0x200000;self.SP=0x300000
        self.regs={0:0,4:self.W,6:self.S,29:self.SP};self.mem={};self.unknown=False;self.trace=[]
        self.effects=[]
        for off,value in {0:0x400000,4:0x60,8:self.S,0x10:1,0x14:0x56fc}.items():self.put(self.W+off,value,4)
        for off,value in {0x50:0x60,0xa4:0x400000}.items():self.put(self.S+off,value,4)
    def put(self,address,value,width):
        for k in range(width):self.mem[address+k]=None if value is None else (value>>(8*k))&255
    def get(self,address,width):
        b=[self.mem.get(address+k) for k in range(width)]
        return None if any(x is None for x in b) else sum(x<<(8*k) for k,x in enumerate(b))
    @property
    def w(self):return {off:self.get(self.W+off,4) for off in [0,4,8,0x10,0x14]}
    @property
    def s(self):return {off:self.get(self.S+off,4) for off in [0x50,0xa4]}
    def execute(self,words):
        for index,word in enumerate(words):
            i=h.decode(word,index*4);op,rs,rt,rd=i['op'],i['rs'],i['rt'],i['rd']
            if op==0 and i['fn'] in (0x21,0x25):
                a,b=self.regs.get(rs),self.regs.get(rt)
                self.regs[rd]=None if a is None or b is None else ((a+b)&0xffffffff if i['fn']==0x21 else a|b)
            elif op==9:
                a=self.regs.get(rs);self.regs[rt]=None if a is None else (a+i['simm'])&0xffffffff
            elif op==0x23:
                a=self.regs.get(rs)
                if a is not None and (a+i['simm'])%4:
                    self.invalidate("unaligned load outside model");raise ValueError("unaligned load")
                self.regs[rt]=None if a is None else self.get(a+i['simm'],4)
            elif op in (0x28,0x29,0x2b):
                a=self.regs.get(rs);width={0x28:1,0x29:2,0x2b:4}[op]
                if a is None:
                    self.invalidate('unknown store base')
                else:
                    address=a+i['simm']
                    if address%width:
                        self.invalidate('unaligned store outside model');raise ValueError('unaligned store')
                    self.put(address,self.regs.get(rt),width)
                    self.effects.append(dict(address=hex(address),width=width,object='W' if self.W<=address<self.W+0x20 else 'S' if self.S<=address<self.S+0xb0 else 'stack/other'))
            elif op==0 and i['fn']==9:
                self.invalidate('unknown call effect')
                for r in [2,3,4,5,6,7,8,9,10,11,12,13,14,15,24,25]:self.regs[r]=None
            else:
                self.invalidate('unsupported opcode');raise ValueError('unsupported effect instruction')
            self.regs[0]=0;self.trace.append(dict(word=hex(word),text=i['text']))
    def invalidate(self,reason):
        self.unknown=True
        for a in list(self.mem):
            if self.W<=a<self.W+0x20 or self.S<=a<self.S+0xb0:self.mem[a]=None
        self.effects.append(dict(kind='unknown',reason=reason))
    def copy_alias_store(self,value):
        self.regs[5]=value;self.execute([0x00804021,0xad050000]) # t0=a0; sw a1,0(t0)
    def byte_half_store(self,off,value,width=1):
        self.regs[5]=value
        if width not in (1,2):raise ValueError('partial width')
        self.execute([(({1:0x28,2:0x29}[width])<<26)|(4<<21)|(5<<16)|(off&0xffff)])
    def stack_reload_alias(self,value):
        self.regs[5]=value;self.execute([0xafa40000,0x8fa80000,0xad050000])
    def unknown_call_write(self):self.execute([0x0040f809])
    def legal_unrelated_store(self):self.execute([0x8cc80050,0x2508ffc0,0xacc80050])


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ko", default=str(KO)); ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--force-check-failure", action="store_true")
    a = ap.parse_args(argv)
    ev = analyze(Path(a.ko).read_bytes())
    if a.force_check_failure: ev["checks"]["forced_failure"] = False
    Path(a.json).write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"checks": ev["checks"], "status": ev["lifetime_status"]}, indent=2))
    return 0 if all(ev["checks"].values()) else 1

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
