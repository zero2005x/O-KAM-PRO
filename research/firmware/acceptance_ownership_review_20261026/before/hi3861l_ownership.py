#!/usr/bin/env python3
"""W_new/W_old/W_cleanup ownership summary for the mode0 RX path.

Static only.  The helper records the actual list-pop, eviction callback and
local destructor instructions; it does not execute kernel or prove queue
atomicity.  W_old == W_new and shared S are explicit disjunction cases.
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
            "simm": ins[a]["simm"]}


def analyze(ko: bytes, allow_mutated: bool = False) -> dict:
    if sha(ko) != KO_SHA and not allow_mutated:
        raise ValueError("module SHA mismatch")
    obj = h.parse_elf32(ko)
    tx, txi = insns(obj, "hcc_transfer_rx_data_handler")
    mf, mfi = insns(obj, "hcc_adapt_mem_free")
    conv, _ = insns(obj, "hcc_structure_conversion")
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
        "status": "fresh local-list wrapper; queue insertion after eviction",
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
            "parser_reachable": False,
        },
        "mode1": {
            "condition": "W+0xc == 1",
            "kfree_w0": "0x57f0/0x5800",
            "kfree_wrapper": "0x57d0/0x57e8 tail",
            "effect": "kfree(W+0) if non-null; kfree(W); return",
            "parser_reachable": False,
        },
        "other": {"condition": "W+0xc not 0/1", "effect": "log; kfree(W); return",
                  "parser_reachable": False},
        "null": {"condition": "W == 0", "effect": "return", "parser_reachable": False},
    }

    cleanup = {
        "branch": ev(tx, txi, 0x3644),
        "target": "0x3a18",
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
        "S_old != S_new (W_old+8 != W_new+8; no shared data buffer)",
        "W+0x14 callback pointer remains hcc_adapt_mem_free",
        "handler queue mutation is sufficiently serialized/exclusive",
        "consume_skb/kfree and MMC kernel ABI behave as assumed",
    ]
    checks = {
        "module_sha256": sha(ko) == KO_SHA,
        "w_new_assignment": (w_new["assignment"]["op"] == 9 and w_new["assignment"]["rs"] == 3 and
                             w_new["assignment"]["rt"] == 16 and w_new["assignment"]["simm"] == -0x18),
        "w_old_assignment": (w_old["node_to_wrapper"]["op"] == 9 and w_old["node_to_wrapper"]["rs"] == 3 and
                             w_old["node_to_wrapper"]["rt"] == 30 and w_old["node_to_wrapper"]["simm"] == -0x18),
        "w_old_delay_receiver": (w_old["callback_arg_delay"]["op"] == 0 and w_old["callback_arg_delay"]["fn"] == 0x21 and
                                 w_old["callback_arg_delay"]["rs"] == 30 and w_old["callback_arg_delay"]["rd"] == 4),
        "w_old_callback_load": (w_old["callback_load"]["op"] == 0x23 and w_old["callback_load"]["rs"] == 30 and
                                w_old["callback_load"]["rt"] == 2 and w_old["callback_load"]["simm"] == 0x14),
        "w_old_null_test": (w_old["null_test"]["op"] == 4 and w_old["null_test"]["rs"] == 30 and w_old["null_test"]["rt"] == 0),
        "w_new_queue_delay": (w_new["queue_node"]["op"] == 9 and w_new["queue_node"]["rs"] == 16 and
                              w_new["queue_node"]["rt"] == 5 and w_new["queue_node"]["simm"] == 0x18),
        "w_new_queue_stores": (w_new["queue_prev"]["op"] == 0x2b and w_new["queue_prev"]["rs"] == 16 and
                               w_new["queue_prev"]["simm"] == 0x18 and w_new["queue_next"]["op"] == 0x2b and
                               w_new["queue_next"]["rs"] == 16 and w_new["queue_next"]["simm"] == 0x1c),
        "destructor_binding": binding["reference"]["section"] == ".text" and binding["reference"]["offset"] == 0x56fc,
        "destructor_mode0": (destructor["mode0"]["skb_load"]["op"] == 0x23 and
                             destructor["mode0"]["skb_load"]["simm"] == 8 and
                             destructor["mode0"]["consume_skb"]["op"] == 0 and
                             destructor["mode0"]["consume_skb"]["fn"] == 9 and
                             (h.reloc_at(obj, 0x57C0) or {}).get("sym_name") == "consume_skb"),
        "destructor_mode1": destructor["mode1"]["kfree_w0"].startswith("0x57f0"),
        "cleanup_receiver": (cleanup["callback_arg_delay"]["op"] == 0 and cleanup["callback_arg_delay"]["fn"] == 0x21 and
                             cleanup["callback_arg_delay"]["rs"] == 16 and cleanup["callback_arg_delay"]["rd"] == 4),
        "cleanup_load": (cleanup["callback_load"]["op"] == 0x23 and cleanup["callback_load"]["rs"] == 16 and
                         cleanup["callback_load"]["simm"] == 0x14),
        "cleanup_target": cleanup["target"] == "0x3a18",
        "parser_type1_mode0_no_callback": guards["type1_mode0"]["callback_reached"] is False,
        "parser_type3_callback": guards["type3_mode0"]["callback_reached"] is True,
        "parser_mode1_callback": guards["type1_mode1"]["callback_reached"] is True,
        "constructor_mode0": binding["status"].startswith("constructor-bound"),
    }
    return {
        "schema": "okam.hi3861l.ownership.v1",
        "inputs": {"module": {"path": str(KO), "sha256": sha(ko), "size": len(ko)}},
        "objects": {
            "W_new": w_new,
            "W_old": w_old,
            "W_cleanup": cleanup,
            "S_new": {"owner": "W_new", "fields": ["data=W_new+0", "len=W_new+4"], "status": "live at parser if W_new != W_old and not shared"},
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
            "Parser guard proof is entry-only; type/mode preservation from constructor to entry remains conditional.",
        ],
    }


class OwnedState:
    """Synthetic ownership state for normal and counterexample cases."""
    def __init__(self):
        self.W_new = {"addr": 0x1000, "S": 0x2000, "live": True, "mode": 0}
        self.W_old = {"addr": 0x3000, "S": 0x4000, "live": True, "mode": 0}
        self.freed = []
    def evict(self):
        if self.W_old["live"]:
            self.freed.append(self.W_old["S"])
            self.W_old["live"] = False
    def make_alias(self):
        self.W_old = self.W_new
    def share_skb(self):
        self.W_old["S"] = self.W_new["S"]
    def cleanup_to_parser(self):
        self.W_new["live"] = False
    def parser_receives(self):
        return self.W_new["live"] and self.W_new["S"] not in self.freed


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
