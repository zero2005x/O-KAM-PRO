#!/usr/bin/env python3
"""Local mode0 wrapper lifetime and SG evidence for hichannel.ko.

ET_REL section offsets, never runtime VAs.  This helper records exact wrapper
field writers/readers on the reviewed RX chain, the SG source fields, and the
failure/queue boundaries.  It does not execute target code or kernel APIs.
"""
from __future__ import annotations
import argparse, hashlib, json, struct, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hi3861l_sdio_host_consumer as h
import hi3861l_wrapper_identity as wi

KO = HERE / "rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko"
OUT = HERE / "host_lifetime_evidence.json"
KO_SHA = "49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441"

REVIEWED_FUNCTION_SHA = {'hcc_transfer_rx_data_handler': '0e4c05021dfb0bd4c1b9a64a937eadf39a51051069d85e718892b4219559385d', 'hcc_transfer_rx_handler': '95041ec1dbd1ee684281acfc60b89d225d313ef19ad28527e7b5445182550d21', 'oal_sdio_transfer_list': '4f81e5c6598d3cec683a1675afb9524a13b3e79969fe98e48c4de2b5a8fde6d2', 'oal_sdio_tranfer_sglist_memory': '938a6df51f21d4ee285d394942a8ac2c13c9727b21ef281b295a41e016d5ff11', 'oal_sdio_transfer_scatt': '6716c35d79f9f1707c903869d564b3522ef106039aa98ab29d99be9cfe2d893e', 'oal_mmc_io_rw_scat_extended': 'b5d773c5b32bdab76598910e9f6de5ed66e2471458243866acfc42eab649cc41', 'hcc_adapt_rx_data_process': 'b5c25abd9aebccb1cc627519140bceed331bc01f9196a9efe4c825d7945cc882', 'hcc_rx_sched_transfer': '46f3a04eb4a74735fb821bc31831cbd3f7d71496a7eaee1faa9380c779202537'}


def sha(b): return hashlib.sha256(b).hexdigest()


def insns(obj, name):
    f = h.function_slice(obj, name)
    return f, {i["addr"]: i for i in h.disassemble(f)}


def stores(obj, name, reg, offsets, start=None):
    f, ins = insns(obj, name)
    out = []
    for a, i in ins.items():
        if start is not None and a < start:
            continue
        if i["op"] == 0x2B and i["rs"] == reg and i["simm"] in offsets:
            off = a - f["module_addr"]
            out.append({"function": name, "section_offset": hex(a),
                        "bytes": f["bytes"][off:off+4].hex(),
                        "text": i["text"], "offset": i["simm"]})
    return out


def reads(obj, name, reg, offsets, start=None):
    f, ins = insns(obj, name)
    out = []
    for a, i in ins.items():
        if start is not None and a < start:
            continue
        if i["op"] == 0x23 and i["rs"] == reg and i["simm"] in offsets:
            off = a - f["module_addr"]
            out.append({"function": name, "section_offset": hex(a),
                        "bytes": f["bytes"][off:off+4].hex(),
                        "text": i["text"], "offset": i["simm"]})
    return out


def reloc_name(obj, addr, typ):
    r = h.reloc_at(obj, addr)
    return None if not r else {"symbol": r["sym_name"], "type": r["type"],
                               "ok": r["type"] == typ}


def sg_source_model(obj, entries):
    """Narrow instruction-backed first/subsequent list-entry reads.

    Physical page conversion and kernel scatterlist execution are excluded.
    Reads use synthetic wrapper/list memory and current instruction operands.
    """
    if not entries: raise ValueError("nonempty entries required by this model")
    _, instructions = insns(obj,"oal_sdio_tranfer_sglist_memory")
    head=0x200000; wrappers=[0x210000+i*0x100 for i in range(len(entries))]
    mem={head:wrappers[0]+24,head+8:len(entries)}
    for index, (dest,length) in enumerate(entries):
        w=wrappers[index]; mem[w]=dest; mem[w+4]=length
        mem[w+24]=wrappers[index+1]+24 if index+1<len(entries) else head
    regs={0:0,17:head,12:0}; trace=[]
    def step(addr):
        i=instructions[addr]; rs,rt,rd=i['rs'],i['rt'],i['rd']
        try:
            if i['op']==0x23: regs[rt]=mem[regs[rs]+i['simm']]
            elif i['op']==9: regs[rt]=(regs[rs]+i['simm'])&0xffffffff
            elif i['op']==0 and i['fn']==0x21: regs[rd]=(regs[rs]+regs[rt])&0xffffffff
            else: raise ValueError('unmodeled source instruction '+hex(addr))
        except KeyError as exc: raise ValueError('unknown synthetic memory/register '+hex(addr)) from exc
        trace.append(dict(section_offset=hex(addr),word=hex(i['word'])))
    for addr in [0x94dc,0x94e0,0x94e4,0x94ec,0x94f0,0x9500]:step(addr)
    output=[]
    for count in range(len(entries)+1):
        if 8 not in regs or 9 not in regs: raise ValueError("source registers were not defined")
        output.append(dict(destination=regs[8],length=regs[9]))
        for addr in [0x9580,0x9584,0x9588,0x958c,0x9590]:step(addr)
        branch=instructions[0x9594]
        if branch['op']!=5: raise ValueError('unmodeled loop branch')
        if regs[branch['rs']]==regs[branch['rt']]:break
        for addr in [0x9524,0x9530,0x9534,0x9544]:step(addr)
    else: raise ValueError('list did not terminate')
    return dict(entries=output,total_from_wrapper_reload=regs[12],
                descriptor_length_sum=sum(x['length'] for x in output),trace=trace,
                scope='only reviewed wrapper/list source arithmetic; not a DMA emulator')


def request_direction_model(obj, selector):
    """Execute only the reviewed MMC R/W and data-flags arithmetic."""
    _, ins=insns(obj,'oal_mmc_io_rw_scat_extended')
    regs={0:0,5:selector};rw_bit=None;trace=[]
    for addr in [0x8cd8,0x8d10,0x8d14,0x8d5c,0x8d60,0x8d64]:
        i=ins[addr];rs,rt,rd=i['rs'],i['rt'],i['rd']
        if i['op']==15:regs[rt]=i['imm']<<16
        elif i['op']==9:regs[rt]=(regs[rs]+i['simm'])&0xffffffff
        elif i['op']==0 and i['fn']==0x21:regs[rd]=(regs[rs]+regs[rt])&0xffffffff
        elif i['op']==0 and i['fn']==0x0a:
            if regs[rt]==0:regs[rd]=regs[rs]
        else:raise ValueError('unmodeled request direction instruction')
        if addr==0x8d14:rw_bit=(regs[3]>>31)&1
        trace.append(dict(section_offset=hex(addr),word=hex(i['word'])))
    return dict(selector=selector,request_rw_bit31=rw_bit,data_flags=regs[2],trace=trace,
                scope='module arithmetic; Linux v3.10 flag names are a source comparison, not exact target kernel ABI')


def call_pair(obj, hi, lo, pc, target):
    text=next(x['data'] for x in obj['sections'] if x['name']=='.text')
    rhi=h.reloc_at(obj,hi); rlo=h.reloc_at(obj,lo)
    ih=h.decode(struct.unpack_from('<I',text,hi)[0],hi)
    il=h.decode(struct.unpack_from('<I',text,lo)[0],lo)
    ic=h.decode(struct.unpack_from('<I',text,pc)[0],pc)
    ok=bool(rhi and rlo and rhi['type']==5 and rlo['type']==6 and rhi['sym']==rlo['sym'] and
            rhi['sym_name']==rlo['sym_name']==target and ih['op']==15 and ih['rt']==2 and ih['imm']==0 and
            il['op']==9 and il['rs']==il['rt']==2 and il['simm']==0 and
            ic['op']==0 and ic['fn']==9 and ic['rs']==2 and ic['rd']==31)
    return dict(hi=hex(hi),lo=hex(lo),call=hex(pc),target=target,matches=ok,
                scope='named zero-addend pair plus reviewed function fingerprint')


def analyze(ko: bytes, allow_mutated: bool = False) -> dict:
    if sha(ko) != KO_SHA and not allow_mutated:
        raise ValueError("module SHA mismatch")
    obj = h.parse_elf32(ko)
    try:
        wid = wi.analyze(ko)
    except ValueError as e:
        wid = {"checks": {}, "error": str(e)}

    # Constructor mode0: exact load/store slice.
    try:
        conv = wi.conversion_mode0(obj)
    except ValueError as e:
        conv = {"mode": -1, "identity": False, "header_pointer": None,
                "original_data": None, "netbuf": None, "length": None, "error": str(e)}
    # skb_put(skb, span) and conversion(skb,0) in hcc_adapt_alloc_unc_buf.
    put_hi = h.reloc_at(obj, 0x6428); put_lo = h.reloc_at(obj, 0x642C)
    conv_hi = h.reloc_at(obj, 0x6438); conv_lo = h.reloc_at(obj, 0x6440)
    skb_put_ok = (put_hi and put_lo and put_hi["sym_name"] == "skb_put"
                  and put_lo["sym_name"] == "skb_put")
    conv_call_ok = (conv_hi and conv_lo and conv_hi["sym_name"] == "hcc_structure_conversion"
                    and conv_lo["sym_name"] == "hcc_structure_conversion")

    # Reviewed post-constructor wrapper field writers (offsets 0,4,8).
    field_stores = []
    field_stores += stores(obj, "oal_sdio_build_rx_list", 17, {0, 4, 8}, start=0x98BC)
    field_stores += stores(obj, "hcc_transfer_rx_data_handler", 16, {0, 4, 8}, start=0x36B8)
    field_stores += stores(obj, "hcc_transfer_rx_handler", 17, {0, 4, 8}, start=0x1F74)
    field_stores += stores(obj, "hcc_adapt_rx_data_process", 4, {0, 4, 8})
    field_stores += stores(obj, "hcc_adapt_rx_data_process", 16, {0, 4, 8}, start=0x5E0C)

    # List-node stores are not payload-field writers, but are recorded.
    list_stores = []
    list_stores += stores(obj, "oal_sdio_build_rx_list", 17, {0x18, 0x1C}, start=0x98BC)
    list_stores += stores(obj, "hcc_transfer_rx_data_handler", 16, {0x18, 0x1C}, start=0x36B8)
    list_stores += stores(obj, "hcc_transfer_rx_handler", 17, {0x18, 0x1C}, start=0x1F74)

    # SG path: transfer_list read-selector0 -> sglist -> transfer_scatt -> mmc.
    hcc_f, hcc_i = insns(obj, "hcc_transfer_rx_data_handler")
    # a2 is set in the delay slot at 0x3640: move $6,$zero (bytes 21300000)
    count0_bytes = hcc_f["bytes"][0x3640-hcc_f["module_addr"]:0x3640-hcc_f["module_addr"]+4].hex()
    count0 = count0_bytes == "21300000"

    sg = {}
    sgf, sgi = insns(obj, "oal_sdio_tranfer_sglist_memory")
    for a, off, label in [(0x94F0, -0x18, "destination"), (0x9500, -0x14, "length")]:
        j = sgi[a]
        o = a - sgf["module_addr"]
        sg[label] = {"section_offset": hex(a), "bytes": sgf["bytes"][o:o+4].hex(),
                     "text": j["text"], "offset": j["simm"], "opcode": j["op"], "base_reg": j["rs"], "value_reg": j["rt"]}
    sgf, sgi = insns(obj, "oal_sdio_tranfer_sglist_memory")
    sg_checks = {
        "destination_address_align4": sgi[0x94F4]["text"].startswith("andi $4, $8, 3"),
        "length_align32": sgi[0x9504]["text"].startswith("andi $2, $9, 31"),
        "total_sum": (sgi[0x9590]["op"] == 0 and sgi[0x9590]["fn"] == 0x21 and
                      sgi[0x9590]["rd"] == 12 and sgi[0x9590]["rs"] == 12 and sgi[0x9590]["rt"] == 9),
        "total_store": sgi[0x95B4]["text"].startswith("sw $12, 24($29)"),
    }
    # Call target: named reloc at 0x95B8/0x95C4.
    sg_call = (h.reloc_at(obj, 0x95A8) or {}).get("sym_name")
    scatt = h.function_slice(obj, "oal_sdio_transfer_scatt")
    sci = {i["addr"]: i for i in h.disassemble(scatt)}
    scatt_pad = {
        "threshold_512": (sci[0x8F60]["op"] == 0x0B and sci[0x8F60]["rs"] == 17 and
                          sci[0x8F60]["rt"] == 2 and sci[0x8F60]["imm"] == 512),
        "align512_add": (sci[0x8F70]["op"] == 0x09 and sci[0x8F70]["rs"] == 17 and
                         sci[0x8F70]["rt"] == 20 and sci[0x8F70]["simm"] == 511),
        "pad_len": (sci[0x8F7C]["op"] == 0 and sci[0x8F7C]["fn"] == 0x23 and
                    sci[0x8F7C]["rd"] == 17 and sci[0x8F7C]["rs"] == 20 and sci[0x8F7C]["rt"] == 17),
        "extra_entry": (sci[0x8F88]["op"] == 0x09 and sci[0x8F88]["rs"] == 18 and
                        sci[0x8F88]["rt"] == 30 and sci[0x8F88]["simm"] == 1),
    }
    mmc_call = (h.reloc_at(obj, 0x90DC) or {}).get("sym_name")
    mmc = h.function_slice(obj, "oal_mmc_io_rw_scat_extended")
    mci = {i["addr"]: i for i in h.disassemble(mmc)}
    mmc_wait = (h.reloc_at(obj, 0x8D98) or {}).get("sym_name")
    # no sdio_readsb in the SG request builder
    sg_named = [r["sym_name"] for r in obj["relocs"]
                if r["section"] == ".rel.text" and (mmc["module_addr"] <= r["offset"] < mmc["module_addr"] + mmc["symbol"]["size"]
                or scatt["module_addr"] <= r["offset"] < scatt["module_addr"] + scatt["symbol"]["size"])]

    # Queue and parser reads.
    queue = {"header_read": reads(obj, "hcc_transfer_rx_data_handler", 16, {0})[:1],
             "parser_header": reads(obj, "hcc_adapt_rx_data_process", 4, {0})[:1],
             "parser_netbuf": reads(obj, "hcc_adapt_rx_data_process", 16, {8})[:1],
             "parser_len": reads(obj, "hcc_adapt_rx_data_process", 17, {0x50})[:1],
             "parser_data": reads(obj, "hcc_adapt_rx_data_process", 17, {0xA4})[:1]}
    failure = {"branch_site": "0x3644", "bytes": hcc_f["bytes"][0x3644-hcc_f["module_addr"]:0x3644-hcc_f["module_addr"]+4].hex(),
               "text": hcc_i[0x3644]["text"], "target": hex(hcc_i[0x3644]["branch"]) if hcc_i[0x3644]["branch"] is not None else None}

    allocf, alli = insns(obj, "hcc_adapt_alloc_unc_buf")
    skb_put_args = {
        "skb_in_a0": alli[0x6424]["rd"] == 4 and alli[0x6424]["rs"] == 2,
        "span_in_a1_delay": alli[0x6434]["rd"] == 5 and alli[0x6434]["rs"] == 16,
        "call_rs2": alli[0x6430]["op"] == 0 and alli[0x6430]["fn"] == 9 and alli[0x6430]["rs"] == 2,
    }
    conv_args = {
        "skb_in_a0": alli[0x643C]["rd"] == 4 and alli[0x643C]["rs"] == 17,
        "mode0_in_a1_delay": alli[0x6448]["rd"] == 5 and alli[0x6448]["rs"] == 0,
        "call_rs2": alli[0x6444]["op"] == 0 and alli[0x6444]["fn"] == 9 and alli[0x6444]["rs"] == 2,
    }
    delays = {
        "hcc_transfer_count_delay": {"site": "0x363c", "delay": "0x3640", "bytes": count0_bytes},
        "skb_put_delay": {"site": "0x6430", "delay": "0x6434", "a1_rs": alli[0x6434]["rs"]},
        "conversion_delay": {"site": "0x6444", "delay": "0x6448", "a1_rs": alli[0x6448]["rs"]},
        "sg_call_delay": {"site": "0x95c8", "delay": "0x95cc", "a3_rd": sgi[0x95CC]["rd"], "a3_rs": sgi[0x95CC]["rs"]},
        "scatt_call_delay": {"site": "0x90fc", "delay": "0x9100", "a3_rd": sci[0x9100]["rd"], "a3_rs": sci[0x9100]["rs"]},
    }

    text=next(x['data'] for x in obj['sections'] if x['name']=='.text')
    delay_words={0x363c:'09f84000',0x3640:'21300000',0x6430:'09f84000',0x6434:'21280002',
                 0x6444:'09f84000',0x6448:'21280000',0x95c8:'09f84000',0x95cc:'21386002',
                 0x90fc:'09f84000',0x9100:'2138c002'}
    delay_evidence=[dict(site=hex(a),expected=v,actual=text[a:a+4].hex(),matches=text[a:a+4].hex()==v)
                    for a,v in delay_words.items()]
    call_pairs=[call_pair(obj,*x) for x in [(0x3634,0x3638,0x363c,'oal_sdio_transfer_list'),
                (0x6428,0x642c,0x6430,'skb_put'),(0x6438,0x6440,0x6444,'hcc_structure_conversion'),
                (0x95a8,0x95c4,0x95c8,'oal_sdio_transfer_scatt'),
                (0x90dc,0x90f8,0x90fc,'oal_mmc_io_rw_scat_extended'),
                (0x8d98,0x8d9c,0x8da0,'mmc_wait_for_req')]]
    directions=[request_direction_model(obj,i) for i in [0,1]]
    function_fingerprints={n:sha(h.function_slice(obj,n)['bytes'])==v for n,v in REVIEWED_FUNCTION_SHA.items()}
    try:
        source_inputs=[(0x300000,0x60),(0x301000,0x40),(0x302000,0x80)]
        source_model=sg_source_model(obj,source_inputs)
        sg_model_ok=(source_model['entries']==[dict(destination=d,length=n) for d,n in source_inputs] and
                     source_model['descriptor_length_sum']==source_model['total_from_wrapper_reload']==0x120)
    except ValueError as exc:
        source_model={'error':str(exc)};sg_model_ok=False

    checks = {
        "module_sha256": sha(ko) == KO_SHA,
        "wrapper_identity_local": bool(wid.get("checks")) and not wid.get("error") and all(wid["checks"].values()),
        "constructor_mode0": conv["mode"] == 0 and conv["identity"],
        "constructor_header_equals_skb_data": conv["mode"] == 0 and conv["header_pointer"] == conv["original_data"],
        "constructor_netbuf": conv["netbuf"] == 0x120000,
        "constructor_length_is_skb_len": conv["length"] == 96,
        "skb_put_call": bool(skb_put_ok),
        "skb_put_args": all(skb_put_args.values()),
        "conversion_call_mode0": bool(conv_call_ok) and conv["mode"] == 0,
        "conversion_args_mode0": all(conv_args.values()),
        "no_post_constructor_payload_field_stores": not field_stores,
        "list_node_stores_only": [x["section_offset"] for x in list_stores] == ["0x98e0","0x98e4","0x3800","0x3804","0x1f94","0x1f98"],
        "sg_destination_is_wrapper0": (sg["destination"]["opcode"],sg["destination"]["base_reg"],sg["destination"]["value_reg"],sg["destination"]["offset"]) == (0x23,2,8,-0x18),
        "sg_length_is_wrapper4": (sg["length"]["opcode"],sg["length"]["base_reg"],sg["length"]["value_reg"],sg["length"]["offset"]) == (0x23,2,9,-0x14),
        "sg_call": sg_call == "oal_sdio_transfer_scatt",
        "mmc_call": mmc_call == "oal_mmc_io_rw_scat_extended" and mmc_wait == "mmc_wait_for_req",
        "sg_total_sum": all(sg_checks.values()),
        "sg_scatt_padding": all(scatt_pad.values()),
        "sg_no_sdio_readsb": not any("sdio_readsb" in x for x in sg_named),
        "hcc_transfer_count0": count0,
        "queue_header_read": bool(queue["header_read"]),
        "delay_slots": all(x["matches"] for x in delay_evidence),
        "named_call_pairs": all(x["matches"] for x in call_pairs),
        "reviewed_function_fingerprints": all(function_fingerprints.values()),
        "multi_entry_sg_sources": sg_model_ok,
        "request_rw_direction": [(x["request_rw_bit31"],x["data_flags"]) for x in directions] == [(0,0x200),(1,0x100)],
        "hcc_transfer_read_selector0": count0,
        "parser_header_read": bool(queue["parser_header"]),
        "parser_netbuf_read": bool(queue["parser_netbuf"]),
        "parser_len_read": bool(queue["parser_len"]),
        "parser_data_read": bool(queue["parser_data"]),
        "failure_branch": failure["text"].startswith("bne $2, $0") and failure["target"] == "0x3a18",
    }
    return {
        "schema": "okam.hi3861l.host_lifetime.v2",
        "inputs": {"module": {"path": str(KO), "sha256": sha(ko), "size": len(ko)}},
        "coordinates": {"mode0_constructor": "0x6310..0x6324",
                        "alloc": "hcc_adapt_alloc_unc_buf 0x63e4; skb_put 0x6430; conversion 0x6444",
                        "build_list": "0x9818; callback 0x98a8/0x98b0; list node 0x98e0",
                        "transfer_list": "0x965c; count0 tail 0x96a8/0x96b4",
                        "sglist": "0x945c; fields 0x94f0/0x9500; sum 0x9590",
                        "transfer_scatt": "0x8f04; pad 0x8f60/0x8f70/0x8f7c/0x8f88",
                        "mmc": "0x8c08; mmc_wait_for_req 0x8d98",
                        "queue": "0x37f0..0x3818; parser 0x5da4"},
        "constructor": conv,
        "function_fingerprints": function_fingerprints,
        "call_pair_evidence": call_pairs,
        "delay_instruction_evidence": delay_evidence,
        "multi_entry_source_model": source_model,
        "request_direction_model": directions,
        "legacy_check_names": {"hcc_transfer_count0":"a2 is a read/write operation selector, not SG entry count",
                               "no_post_constructor_payload_field_stores":"only fixed-register sw pattern scan",
                               "list_node_stores_only":"only expected direct list-store pattern, not all aliases"},
        "proof_scope": "direct fixed-register store scan plus reviewed local contracts; alias and callback preservation not proved",
        "call_arguments": {"skb_put": skb_put_args, "conversion": conv_args},
        "delay_slots": delays,
        "post_constructor_payload_field_stores": field_stores,
        "list_node_stores": list_stores,
        "sg": {"selector_role": "a2 at transfer_list selects read/write operation, not entry count",
               "entry_count_source": "list metadata +8 read at0x9488; loop counter at0x9598",
               "destination": sg["destination"], "length": sg["length"],
               "checks": sg_checks, "scatter_call": sg_call,
               "scatt_padding": scatt_pad, "mmc_call": mmc_call,
               "mmc_wait": mmc_wait, "sg_named_relocations": sg_named,
               "path": "hcc_transfer a2=0 -> transfer_list read-selector0 -> sglist -> transfer_scatt -> mmc_wait_for_req",
               "destination_source": "wrapper+0 (skb.data at constructor)",
               "length_source": "wrapper+4 (skb.len after skb_put(span))",
               "total_source": "sum of wrapper+4 over list entries; transfer_scatt adds align4/512 padding"},
        "queue": queue,
        "failure": failure,
        "coverage": {"functions": ["hcc_structure_conversion", "hcc_adapt_alloc_unc_buf",
                                    "oal_sdio_build_rx_list", "hcc_transfer_rx_data_handler",
                                    "hcc_transfer_rx_handler", "oal_sdio_transfer_list",
                                    "oal_sdio_tranfer_sglist_memory", "oal_sdio_transfer_scatt",
                                    "oal_mmc_io_rw_scat_extended", "hcc_adapt_rx_data_process"],
                     "scope": "exact reviewed functions/ranges; not a whole-module alias/invariance proof"},
        "checks": checks,
        "limitations": [
            "No runtime/wire; kernel ABI and DMA behavior are assumptions.",
            "The store scan matches only sw with chosen base-register numbers and exact offsets, not alias, byte/halfword stores or callee writes; it is insufficient to discharge lifetime invariance.",
            "Parser writes skb+0x50/+0xa4 during strip; only selected wrapper fields have negative direct-store scan results.",
            "mode0 only; mode1 and commit_memory paths are separate.",
            "SG destination alignment of skb.data is a kernel allocator assumption; SG code rejects unaligned pointers.",
        ],
    }


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ko", default=str(KO)); ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--force-check-failure", action="store_true")
    a = ap.parse_args(argv)
    ev = analyze(Path(a.ko).read_bytes())
    if a.force_check_failure: ev["checks"]["forced_failure"] = False
    Path(a.json).write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"checks": ev["checks"], "stores": len(ev["post_constructor_payload_field_stores"]),
                      "sg": ev["sg"]["path"]}, indent=2))
    return 0 if all(ev["checks"].values()) else 1

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
