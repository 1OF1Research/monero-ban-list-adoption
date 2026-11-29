#!/usr/bin/env python3
"""
analyze.py — turn the levin crawl output into the adoption figures.
Python 3, stdlib only. Written for this measurement.

Definitions (stated in ADOPTION.md):
  ok          handshake completed; we hold the node's peer list and outer id
  mismatch    ping ("inner") id present and != handshake ("outer") id
              -> the proxy pattern (Boog900's p2p-proxy-checker signal)
  ping_unknown  handshake ok but no usable ping answer
  self_banned the node's own IP is on the ban list being tested
  honest      ok, not mismatch, not self_banned (v2)
  enforcing   honest node whose advertised peer list contains zero IPs
              from the ban list being tested (ProbeLab's adoption rule)
"""

import ipaddress
import json
import sys
from collections import Counter


def load_banlist(path):
    singles, nets = set(), []
    for line in open(path):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "/" in line:
            nets.append(ipaddress.ip_network(line))
        else:
            singles.add(line)
    return singles, nets


def make_checker(singles, nets):
    def banned(ip):
        if ip in singles:
            return True
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return any(addr in n for n in nets)
    return banned


def load_records(path):
    recs = []
    for line in open(path):
        line = line.strip()
        if line:
            recs.append(json.loads(line))
    return recs


def classify(rec, banned_v2, banned_v1):
    out = {}
    peers = rec.get("peers", [])
    out["n_peers"] = len(peers)
    out["n_banned_v2"] = sum(1 for ip, _ in peers if banned_v2(ip))
    out["n_banned_v1"] = sum(1 for ip, _ in peers if banned_v1(ip))
    out["self_banned_v2"] = banned_v2(rec["ip"])
    out["self_banned_v1"] = banned_v1(rec["ip"])
    outer, inner = rec.get("outer_id"), rec.get("inner_id")
    out["mismatch"] = inner is not None and outer is not None and inner != outer
    out["ping_unknown"] = inner is None
    return out


def pct(a, b):
    return round(100.0 * a / b, 2) if b else None


def main():
    crawl_path = sys.argv[1]
    revisit_path = sys.argv[2] if len(sys.argv) > 2 else None
    s2, n2 = load_banlist(sys.argv[3] if len(sys.argv) > 3 else "ban_list.txt")
    s1, n1 = load_banlist(sys.argv[4] if len(sys.argv) > 4 else "ban_list_v1.txt")
    banned_v2, banned_v1 = make_checker(s2, n2), make_checker(s1, n1)

    recs = load_records(crawl_path)
    ok = [r for r in recs if r.get("ok")]
    cls = {id(r): classify(r, banned_v2, banned_v1) for r in ok}

    res = {}
    res["attempted"] = len(recs)
    res["errors"] = Counter(r.get("error", "?").split(":")[1]
                            if r.get("error") else "?" for r in recs
                            if not r.get("ok"))
    res["ok"] = len(ok)

    mism = [r for r in ok if cls[id(r)]["mismatch"]]
    res["mismatch"] = len(mism)
    res["mismatch_pct_of_ok"] = pct(len(mism), len(ok))
    res["ping_unknown"] = sum(1 for r in ok if cls[id(r)]["ping_unknown"])
    res["self_banned_v2_ok"] = sum(1 for r in ok if cls[id(r)]["self_banned_v2"])
    res["mismatch_not_on_v2"] = sum(
        1 for r in mism if not cls[id(r)]["self_banned_v2"])
    res["mismatch_not_on_v2_ips"] = sorted(
        {r["ip"] for r in mism if not cls[id(r)]["self_banned_v2"]})[:50]

    honest = [r for r in ok if not cls[id(r)]["mismatch"]
              and not cls[id(r)]["self_banned_v2"]]
    res["honest"] = len(honest)

    def adoption(subset, key):
        with_peers = [r for r in subset if cls[id(r)]["n_peers"] > 0]
        enf = [r for r in with_peers if cls[id(r)][key] == 0]
        return {"denominator": len(with_peers), "enforcing": len(enf),
                "pct": pct(len(enf), len(with_peers))}

    res["adoption_v2_all_honest"] = adoption(honest, "n_banned_v2")
    res["adoption_v1_all_honest"] = adoption(honest, "n_banned_v1")
    honest_big = [r for r in honest if cls[id(r)]["n_peers"] >= 20]
    res["honest_min20"] = len(honest_big)
    res["adoption_v2_min20"] = adoption(honest_big, "n_banned_v2")
    res["adoption_v1_min20"] = adoption(honest_big, "n_banned_v1")

    # ProbeLab-comparable headline: adoption across ALL ok nodes, and
    # across ok-minus-mismatch (their "excluding spy nodes" set also
    # included ping-unknown nodes and did not remove self-banned IPs
    # separately; mismatch and self-banned overlap almost completely).
    res["adoption_v2_all_ok"] = adoption(ok, "n_banned_v2")
    nonmism = [r for r in ok if not cls[id(r)]["mismatch"]]
    res["adoption_v2_nonmismatch"] = adoption(nonmism, "n_banned_v2")

    # distribution of banned entries in honest nodes' peer lists
    dist = Counter()
    for r in honest:
        n = cls[id(r)]["n_banned_v2"]
        band = ("0" if n == 0 else "1" if n == 1 else "2" if n == 2
                else "3-5" if n <= 5 else "6-20" if n <= 20 else ">20")
        dist[band] += 1
    res["honest_banned_v2_distribution"] = dict(
        sorted(dist.items(), key=lambda kv: ["0", "1", "2", "3-5", "6-20", ">20"].index(kv[0])))

    # peer-list saturation overall
    tot_slots = sum(cls[id(r)]["n_peers"] for r in ok)
    tot_banned = sum(cls[id(r)]["n_banned_v2"] for r in ok)
    res["peer_slots_total"] = tot_slots
    res["peer_slots_banned_v2"] = tot_banned
    res["peer_slots_banned_pct"] = pct(tot_banned, tot_slots)
    hon_slots = sum(cls[id(r)]["n_peers"] for r in honest)
    hon_banned = sum(cls[id(r)]["n_banned_v2"] for r in honest)
    res["honest_peer_slots_banned_pct"] = pct(hon_banned, hon_slots)

    # mismatch concentration by /24
    subnets = Counter(".".join(r["ip"].split(".")[:3]) + ".0/24" for r in mism)
    res["mismatch_top_subnets"] = subnets.most_common(12)
    res["mismatch_unique_ips"] = len({r["ip"] for r in mism})
    res["ok_unique_ips"] = len({r["ip"] for r in ok})

    heights = sorted(r["height"] for r in ok if r.get("height"))
    if heights:
        res["height_median"] = heights[len(heights) // 2]
        res["height_max"] = heights[-1]

    # revisit stability
    if revisit_path:
        rev = [r for r in load_records(revisit_path) if r.get("ok")]
        rev_cls = {}
        for r in rev:
            rev_cls[(r["ip"], r["port"])] = classify(r, banned_v2, banned_v1)
        both = agree = enf_both = enf_first = enf_second = 0
        for r in honest:
            key = (r["ip"], r["port"])
            if key not in rev_cls:
                continue
            both += 1
            a = cls[id(r)]["n_banned_v2"] == 0
            b = rev_cls[key]["n_banned_v2"] == 0
            enf_first += a
            enf_second += b
            enf_both += (a and b)
            agree += (a == b)
        res["revisit"] = {"honest_revisited_ok": both,
                          "classification_agreement": agree,
                          "enforcing_first": enf_first,
                          "enforcing_second": enf_second,
                          "enforcing_both": enf_both}

    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
