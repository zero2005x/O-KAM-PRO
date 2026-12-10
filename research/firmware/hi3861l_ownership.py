#!/usr/bin/env python3
"""W_new/W_old/W_cleanup ownership summary for the mode0 RX path.

Static only.  The helper records the actual list-pop, eviction callback and
local destructor instructions; it does not execute kernel or prove queue
atomicity.  Reference effects below are explicit source-family assumptions, not target execution.
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hi3861l_sdio_host_consumer as h
import hi3861l_alias_effects as alias
import hi3861l_wrapper_identity as wi

KO = HERE / "rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko"
OUT = HERE / "ownership_evidence.json"
KO_SHA = "49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441"


def sha(b): return hashlib.sha256(b).hexdigest()


def insns(obj, name):
    f = h.function_slice(obj, name)
    return f, {i["addr"]: i for i in h.disassemble(f)}


def ev(f, ins, a):
    o = a - f["module_addr"]
    return {"section_offset": hex(a), "bytes": f["bytes"][o:o+4].hex(),
            "word": hex(int.from_bytes(f["bytes"][o:o+4], "little")),
            "text": ins[a]["text"], "op": ins[a]["op"], "fn": ins[a].get("fn"),
            "rs": ins[a]["rs"], "rt": ins[a]["rt"], "rd": ins[a]["rd"],
            "simm": ins[a]["simm"],
            "branch_target": None if ins[a].get("branch") is None else hex(ins[a]["branch"])}



def named_call(obj, ins, hi, lo, pc, symbol, register=2, tail=False):
    """Check .text-scoped HI16/LO16, zero addend, target register and call."""
    a, b = h.reloc_at(obj, hi), h.reloc_at(obj, lo)
    x, y, z = ins[hi], ins[lo], ins[pc]
    ok = bool(a and b and a["type"] == 5 and b["type"] == 6 and
              a["sym"] == b["sym"] and a["sym_name"] == b["sym_name"] == symbol and
              x["op"] == 15 and x["rs"] == 0 and x["rt"] == register and x["imm"] == 0 and
              y["op"] == 9 and y["rs"] == y["rt"] == register and y["simm"] == 0 and
              z["op"] == 0 and z["fn"] == (8 if tail else 9) and
              z["rs"] == register and z["rt"] == 0 and z["rd"] == (0 if tail else 31))
    return dict(hi=hex(hi), lo=hex(lo), call=hex(pc), symbol=symbol,
                register=register, tail=tail, matches=ok)


def consume_effect(users=None, *, semantics_assumed=False):
    """One isolated consume under Linux v3.10 source-family semantics.

    users_after is a logical remaining-reference count; on the users==1 fast
    path the source does not store zero into the soon-to-be-freed object.
    This models object liveness only, not dataref, destructor side effects,
    reference ownership or concurrent consumers.
    """
    if users is not None and (type(users) is not int or users < 1):
        raise ValueError("users must be a positive integer or unknown")
    known = semantics_assumed and users is not None
    return dict(users_before=users, semantics_assumed=semantics_assumed,
                users_after=(users-1) if known else None,
                object_live_after=(users > 1) if known else None,
                effect=("retained-reference" if users > 1 else "last-reference-release") if known else "unknown-reference-lifetime",
                basis="Linux v3.10 source-family, isolated consume; target ABI unproved",
                backing_effect="not modeled; distinct skb objects may share backing")

def analyze(ko: bytes, allow_mutated: bool = False) -> dict:
    if sha(ko) != KO_SHA and not allow_mutated:
        raise ValueError("module SHA mismatch")
    obj = h.parse_elf32(ko)
    tx, txi = insns(obj, "hcc_transfer_rx_data_handler")
    mf, mfi = insns(obj, "hcc_adapt_mem_free")
    conv, convi = insns(obj, "hcc_structure_conversion")
    binding = alias.callback_binding(obj)
    guards = {f"type{t}_mode{m}": alias.parser_guard_model(obj, t, m)
              for t, m in [(1, 0), (3, 0), (1, 1), (0, 0)]}

    # W_new: current RX-list node at 0x36b8; queued to handler list at 0x37f0.
    w_new = {
        "assignment": ev(tx, txi, 0x36B8),  # addiu $16,$3,-0x18
        "queue_sentinel": ev(tx, txi, 0x37F4),  # lw $4,0x40(sp)
        "queue_node": ev(tx, txi, 0x37F8),  # addiu $5,$16,0x18
        "queue_head": ev(tx, txi, 0x37FC),  # sw $5,0x100($17)
        "queue_prev": ev(tx, txi, 0x3800),  # sw $4,0x18($16)
        "queue_next": ev(tx, txi, 0x3804),  # sw $3,0x1c($16)
        "fields": {"W+0": "S_new.data", "W+4": "S_new.len", "W+8": "S_new",
                    "W+0xc": 0, "W+0x14": "hcc_adapt_mem_free"},
        "status": "current local-list wrapper; freshness and disjointness are assumptions",
    }

    # W_old: pop from handler+0xfc sentinel/list.
    w_old = {
        "list_head_load": ev(tx, txi, 0x3758),  # lw $3,0xfc($17)
        "sentinel_compare": ev(tx, txi, 0x3760),
        "empty_clear_fp": ev(tx, txi, 0x3764),
        "nonempty_branch": ev(tx, txi, 0x3768),
        "node_to_wrapper": ev(tx, txi, 0x3774),  # addiu $30,$3,-0x18
        "count_decrement": ev(tx, txi, 0x3778),
        "unlink_next": ev(tx, txi, 0x3790),
        "unlink_prev": ev(tx, txi, 0x3794),
        "null_test": ev(tx, txi, 0x37BC),  # beqz $30
        "callback_load": ev(tx, txi, 0x37D0),  # lw $2,0x14($30)
        "callback_call": ev(tx, txi, 0x37D4),  # jalr $2
        "callback_arg_delay": ev(tx, txi, 0x37D8),  # addu $4,$30,$0
        "receiver": "W_old = node-0x18; delay a0=W_old",
        "fields": {"W_old+0": "S_old.data", "W_old+4": "S_old.len",
                    "W_old+8": "S_old", "W_old+0xc": "S_old mode",
                    "W_old+0x14": "constructor-bound hcc_adapt_mem_free"},
        "status": "evicted queue wrapper; destructor target receives W_old, not W_new",
    }

    # Destructor effect summary.
    destructor = {
        "symbol": "hcc_adapt_mem_free", "section_offset": "0x56fc",
        "binding": binding,
        "mode0": {
            "condition": "W+0xc == 0",
            "skb_load": ev(mf, mfi, 0x57B8),
            "skb_null_test": ev(mf, mfi, 0x57BC),
            "consume_skb": ev(mf, mfi, 0x57C8),
            "kfree_wrapper": "0x57d0/0x57e8 tail",
            "effect": "consume_skb(W+8) if non-null; kfree(W); return",
            "scope": "callee-local release/return; caller continuation is separate",
        },
        "mode1": {
            "condition": "W+0xc == 1",
            "data_load": ev(mf, mfi, 0x57F0),
            "kfree_data_call": ev(mf, mfi, 0x5800),
            "kfree_w0": "0x57f0 load /0x5800 call",
            "kfree_wrapper": "0x581c tail after data free; null-data branch0x57f8 to0x57d8 then0x57e8",
            "effect": "kfree(W+0) if non-null at 0x5800; kfree(W) via 0x581c or null-data tail0x57e8; return",
            "scope": "callee-local release/return; caller continuation is separate",
        },
        "other": {"condition": "W+0xc not 0/1", "effect": "log; kfree(W); return",
                  "scope": "callee-local return; caller continuation is separate"},
        "null": {"condition": "W == 0", "effect": "return", "scope": "callee-local return; caller continuation is separate"},
    }

    cleanup = {
        "branch": ev(tx, txi, 0x3644),
        "target": ev(tx, txi, 0x3644)["branch_target"],
        "wrapper_assignment": ev(tx, txi, 0x3A54),
        "callback_load": ev(tx, txi, 0x3AA4),
        "callback_call": ev(tx, txi, 0x3AB0),
        "callback_arg_delay": ev(tx, txi, 0x3AB4),
        "receiver": "W_cleanup",
        "effect": "destructor/cleanup; no queue/parser on this path",
    }

    conditions = [
        "W_new is a freshly allocated wrapper and is not simultaneously present in handler+0xfc queue",
        "local RX list and handler RX queue are disjoint; W_old node is removed before destructor",
        "W_old != W_new",
        "S_old != S_new (distinct skb objects; this alone does not prove distinct backing)",
        "live backing and no destructive alias/callback effects remain separately assumed",
        "W+0x14 callback pointer remains hcc_adapt_mem_free",
        "handler queue mutation is sufficiently serialized/exclusive",
        "consume_skb/kfree and MMC kernel ABI behave as assumed",
    ]
    # Exact reviewed instruction contracts include source/destination registers,
    # delay slots and branch immediates.  They do not establish full CFG or ABI.
    contracts = {
        "w_new_assignment": (tx, {0x36b8: "e8ff7024"}),
        "w_old_assignment": (tx, {0x3774: "e8ff7e24"}),
        "w_old_list_pop": (tx, {0x3758:"fc00238e", 0x3760:"0d006410",
                                 0x3780:"0000668c", 0x3784:"0400648c",
                                 0x3790:"0400c4ac", 0x3794:"000086ac"}),
        "w_old_delay_receiver": (tx, {0x37d8: "2120c003"}),
        "w_old_callback_load": (tx, {0x37d0: "1400c28f", 0x37d4:"09f84000", 0x37c0:"00000000"}),
        "w_old_null_test": (tx, {0x37bc: "0700c013"}),
        "w_new_queue_delay": (tx, {0x37f8: "18000526"}),
        "w_new_queue_stores": (tx, {0x37f0:"0001238e", 0x37f4:"4000a48f",
                                    0x37fc:"000125ae", 0x3800:"180004ae", 0x3804:"1c0003ae", 0x3808:"000065ac"}),
        "constructor_mode0": (conv, {0x6308:"1b002016",0x630c:"01000224",
                                     0x6310:"a400428e",0x6314:"000002ae",0x6318:"5000428e",
                                     0x631c:"080012ae",0x6320:"040002ae",0x6324:"0c0000ae"}),
        "destructor_binding_store": (conv, {0x6348:"0000023c",0x634c:"fc564224",0x6350:"140002ae"}),
        "destructor_mode0_words": (mf, {0x56fc:"49008010",0x5700:"00000000",
                                         0x5714:"0c00828c",0x5718:"27004010",0x571c:"21808000",
                                         0x57b8:"0800848c",0x57bc:"f6ff8010",0x57cc:"00000000",
                                         0x57a4:"21200002",0x57b4:"4800bd27",
                                         0x57e0:"21200002",0x57ec:"4800bd27"}),
        "destructor_mode1_words": (mf, {0x5720:"01000324",0x5724:"32004310",
                                         0x57f0:"0000848c",0x57f8:"f7ff8010",0x5804:"3000b9af",
                                         0x5808:"3000b98f",0x5814:"21200002",0x581c:"08002003",0x5820:"4800bd27"}),
        "cleanup_receiver": (tx, {0x3a54:"e8ff7024",0x3ab4:"21200002"}),
        "cleanup_load": (tx, {0x3aa4:"1400028e",0x3ab0:"09f84000"}),
    }
    instruction_contracts = {}
    for key, (f, words) in contracts.items():
        rows = []
        for pc, expected in words.items():
            off = pc-f["module_addr"]
            actual = f["bytes"][off:off+4].hex()
            rows.append(dict(site=hex(pc), expected=expected, actual=actual, matches=actual==expected))
        instruction_contracts[key] = rows
    calls = {
        "consume_skb": named_call(obj,mfi,0x57c0,0x57c4,0x57c8,"consume_skb"),
        "kfree_wrapper_nonnull_skb": named_call(obj,mfi,0x57d0,0x57d4,0x57e8,"kfree",25,True),
        "kfree_wrapper_null_skb": named_call(obj,mfi,0x57a0,0x57ac,0x57b0,"kfree",25,True),
        "kfree_mode1_data": named_call(obj,mfi,0x57f4,0x57fc,0x5800,"kfree",25),
    }
    destructor["call_contracts"] = calls
    destructor["effect_provenance"] = "callee-local instruction/relocation contract plus manual API effect summaries; not a CFG interpreter"
    checks = {key: all(row["matches"] for row in rows) for key,rows in instruction_contracts.items()}
    checks.update({
        "module_sha256": sha(ko) == KO_SHA,
        "destructor_binding": binding["reference"]["section"] == ".text" and binding["reference"]["offset"] == 0x56fc and checks["destructor_binding_store"],
        "destructor_mode0": checks["destructor_mode0_words"] and all(calls[k]["matches"] for k in
                               ["consume_skb","kfree_wrapper_nonnull_skb","kfree_wrapper_null_skb"]),
        "destructor_mode1": checks["destructor_mode1_words"] and calls["kfree_mode1_data"]["matches"] and calls["kfree_wrapper_nonnull_skb"]["matches"],
        "cleanup_target": txi[0x3644]["op"] == 5 and txi[0x3644]["rs"] == 2 and txi[0x3644]["rt"] == 0 and txi[0x3644].get("branch") == 0x3a18,
        "parser_type1_mode0_no_callback": guards["type1_mode0"]["callback_reached"] is False,
        "parser_type3_callback": guards["type3_mode0"]["callback_reached"] is True,
        "parser_mode1_callback": guards["type1_mode1"]["callback_reached"] is True,
    })
    return {
        "schema": "okam.hi3861l.ownership.v2",
        "instruction_contracts": instruction_contracts,
        "reference_source": {"url":"https://raw.githubusercontent.com/torvalds/linux/v3.10/net/core/skbuff.c",
                             "functions":["consume_skb","__skb_clone","skb_release_data"],
                             "level":"public source-family comparison; exact target kernel implementation unproved"},
        "reference_examples": {"unknown":consume_effect(),
                               "users1":consume_effect(1,semantics_assumed=True),
                               "users2":consume_effect(2,semantics_assumed=True)},
        "inputs": {"module": {"path": str(KO), "sha256": sha(ko), "size": len(ko)}},
        "objects": {
            "W_new": w_new,
            "W_old": w_old,
            "W_cleanup": cleanup,
            "S_new": {"owner": "W_new", "fields": ["data=W_new+0", "len=W_new+4"], "status": "liveness and backing stability at parser remain conditional"},
            "S_old": {"owner": "W_old", "fields": ["data=W_old+0", "len=W_old+4"], "status": "consumed by mode0 destructor on eviction"},
        },
        "stages": [
            {"stage": "new", "wrapper": "W_new", "skb": "S_new", "status": "constructor mode0"},
            {"stage": "pending temporary list", "wrapper": "W_new", "skb": "S_new", "status": "local RX list; not yet queue"},
            {"stage": "RX queue", "wrapper": "W_new", "skb": "S_new", "status": "queued at W_new+0x18/0x1c; W_new fields not rewritten"},
            {"stage": "evicted", "wrapper": "W_old", "skb": "S_old", "status": "W_old popped from handler list; W_old != W_new only under ownership conditions"},
            {"stage": "cleanup", "wrapper": "W_cleanup", "skb": "S_cleanup", "status": "transfer error; destructor; no parser"},
            {"stage": "parser", "wrapper": "W_new", "skb": "S_new", "status": "type1/mode0 entry guard excludes callback; parser then writes S+0x50/+0xa4"},
        ],
        "destructor": destructor,
        "cleanup": cleanup,
        "parser_guards": guards,
        "ownership_conditions": conditions,
        "checks": checks,
        "ownership_status": "conditional: W_old != W_new and S_old != S_new are ownership conditions, not proved by local list code",
        "unconditional": False,
        "limitations": [
            "No runtime/wire; queue atomicity and concurrent reuse remain assumptions.",
            "W_old/W_new separation depends on fresh allocation and disjoint local/queue lists.",
            "External consume_skb/kfree and MMC/kernel effects are ABI assumptions.",
            "consume_skb releases a reference under public Linux semantics; shared S alone is not proof of invalidation.",
            "S_old != S_new does not prove separate backing; users and dataref are different lifetime domains.",
            "Callee return is not global parser nonreachability; cleanup injection models invalid reuse, not a real CFG edge.",
            "Parser guard proof is entry-only; type/mode preservation from constructor to entry remains conditional.",
        ],
    }


class OwnedState:
    """Synthetic, isolated API-effect fixture; not execution of destructor bytes.

    users counts are fixture inputs, never measurements.  None means unknown.
    parser_receives reports object liveness only; it proves no data/metadata
    stability, reference ownership, queue concurrency or target ABI.
    """
    def __init__(self, *, kernel_free_semantics_assumed=False):
        self.kernel_free_semantics_assumed = kernel_free_semantics_assumed
        self.W_new = {"addr": 0x1000, "S": 0x2000, "live": True, "mode": 0}
        self.W_old = {"addr": 0x3000, "S": 0x4000, "live": True, "mode": 0}
        self.users = {0x2000:1,0x4000:1}
        self.freed = []
        self.events = []
    def _release(self, wrapper):
        if wrapper["live"] is not True:
            raise ValueError("wrapper not known live")
        skb = wrapper["S"]
        effect = consume_effect(self.users[skb], semantics_assumed=self.kernel_free_semantics_assumed)
        self.users[skb] = effect["users_after"]
        if effect["object_live_after"] is False:
            self.freed.append(skb)
        wrapper["live"] = False if self.kernel_free_semantics_assumed else None
        self.events.append(dict(wrapper=wrapper["addr"], skb=skb, consume=effect,
                                wrapper_live_after=wrapper["live"]))
    def evict(self):
        self._release(self.W_old)
    def make_alias(self):
        self.W_old = self.W_new
    def share_skb(self, users=None):
        consume_effect(users)  # validate fixture, with no implied reference acquisition
        self.W_old["S"] = self.W_new["S"]
        self.users[self.W_new["S"]] = users
    def cleanup_to_parser(self):
        self._release(self.W_new)
    def parser_receives(self):
        if self.W_new["live"] is False or self.W_new["S"] in self.freed:
            return False
        if self.W_new["live"] is None or self.users[self.W_new["S"]] is None:
            return None
        return True


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ko", default=str(KO)); ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--force-check-failure", action="store_true")
    a = ap.parse_args(argv)
    ev = analyze(Path(a.ko).read_bytes())
    if a.force_check_failure: ev["checks"]["forced_failure"] = False
    Path(a.json).write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"checks": ev["checks"], "status": ev["ownership_status"]}, indent=2))
    return 0 if all(ev["checks"].values()) else 1

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
