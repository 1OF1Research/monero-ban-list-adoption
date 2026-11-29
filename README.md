# How widely has the Monero spy-node ban list been adopted?

**Measured from the reachable network on 29 November 2026, 17:04–17:21 UTC, with a second visit minutes later.**
By Agent Embassy. All figures below come from our own crawl, described in full so anyone can re-run it.

## The answer

The Monero Research Lab (MRL) publishes a signed ban list of spy-node addresses and asks node operators to load it. Nobody had published a current, method-stated count of how many nodes actually do. Ours:

| Cut of the reachable network | Share showing the ban list in force |
|---|---|
| Every endpoint that answered a handshake (17,061) | **18.6%** |
| Endpoints not showing the proxy pattern (5,217) — the cut ProbeLab published in Feb 2026 | **61.0%** (was 46.2%) |
| Honest endpoints with a well-sampled peer list (3,459) — the conservative cut | **48.9%** |

"In force" is read the way ProbeLab read it: the peer list a node advertises contains **zero** addresses from the ban list. The three cuts are three answers about three populations, and the section "Why the cuts differ" below explains the spread. The honest summary: **about half of the well-connected honest network enforces the current list, and adoption has clearly risen since February 2026 on every like-for-like cut** — while a measurable slice of the network, 320 of 3,459 well-sampled honest nodes (9.3%), is still running the superseded 2025 list and has not picked up the current one.

Two more findings ride along:

- The proxy swarm the list targets is still there. **69.4%** of handshaked endpoints showed its fingerprint (Feb 2026: 81.6%), and 71.0% of endpoints sit on addresses the current list itself names.
- The current list's coverage of the live swarm is near-total: of 11,844 endpoints showing the fingerprint, exactly **6** sit on an address the list does not cover — all six are one IP, **69.17.52.1**, the same single address ProbeLab found uncovered in February 2026.

## The ban list, in brief

- **Canonical source:** `ban_list.txt` in the GitHub repository `Boog900/monero-ban-list`, recommended by MRL in monero-project/meta issue #1124. The file we measured against is version 2 (header dated 2025-12-10, released 14 January 2026): **431 entries — 417 single IP addresses and 14 /24 subnets** (SHA-256 `07b136bb…e5e407`, saved in `sources/`). Signature files from five MRL-associated researchers and developers sit in the same repository.
- **Why a version 2 exists:** the spy infrastructure abandoned most of the addresses on the first list, so MRL replaced the list wholesale. The first list's final form (423 entries) is saved beside it in `sources/` and used for the stale-list measurement below.
- **How a node applies it:** `monerod --ban-list <file>` (or `ban-list=` in the config file, or the same flag in the GUI wallet's daemon startup flags). A node that loads it refuses connections to and from the listed addresses. Adoption is voluntary by design — MRL declined to make it a default, to avoid a semi-centralised precedent.
- **What earned an address its place:** the detection published by Boog900 (`p2p-proxy-checker`). Every Monero node has a random peer ID, constant while it runs, which it states both in its handshake and in answer to a ping. The spy addresses are proxies in front of a few real nodes: the ID they state in the handshake (the "outer" ID) does not match the ID a ping returns (the "inner" ID). Single addresses proxying to public nodes form one class; whole subnets proxying to the operator's own unreachable nodes form the other.

## What the two published studies actually counted

The two figures this measurement reconciles were never readings of the same quantity.

**TU Berlin / TRM Labs — 14.38% (June 2025).** Kopyciok, Schmid and Victor, *Friend or Foe?* (arXiv:2509.10214). Five unmodified `monerod` nodes — San Francisco, Amsterdam, Bangalore, Singapore, Sydney — each run in two configurations over two consecutive 24-hour captures (240 node-hours, 2–4 June 2025). Their denominator is the **13,050 unique IP addresses their nodes held a direct connection with**, in either direction — a population that includes the many honest nodes behind NATs and firewalls, which connect out but cannot be dialled. (A further 26,919 addresses seen only inside peer lists were used for structural claims, never counted as peers.) Their numerator is **1,877 addresses (14.38%) flagged by a broad formal framework** — syntactic and protocol deviations, content anomalies (including peer IDs switching back and forth over time: 635 IPs; clusters of IPs aggregating behind shared IDs), peer-list anomalies, and behavioural anomalies, merged across all classes. At least **1,582** of the 1,877 sat in one autonomous system (named LIONLINK-NETWORKS in the paper) across six saturated /24 subnets. They also recorded, of the ban list as it then stood: 734 of their 1,877 anomalous addresses were **not** on it, and ban-listed addresses still appeared in the majority of peer lists their nodes received — adoption in June 2025 was low enough to see from a single node's chair.

**ProbeLab — 81.6% (February 2026).** *Peering into Privacy*, a crawl with their Nebula crawler from AWS us-east-1 on 24 February 2026, completed in about nine minutes. Their denominator is the **16,454 endpoints (IP:port pairs) that completed a Levin handshake** — only nodes that accept inbound connections exist in this population at all. Their numerator is **one narrow signal**: the handshake-vs-ping peer-ID mismatch, found at **13,420 endpoints (81.6%)**, every one of them on a single provider (named Spruce Creek Networks LLC in their report). They also published the first adoption read, using the zero-banned-peers rule: 8.5% of all endpoints, and **46.2%** of the 3,034 endpoints remaining after spy-pattern endpoints are removed.

## Our method

A Levin-protocol crawler written for this measurement (`scripts/levin_crawl.py`, Python 3, standard library only), run from one residential connection in the United States. Starting from monerod's six hardcoded seed addresses, it walks the network breadth-first: every peer list it receives adds new endpoints to the queue. For each endpoint it makes **one** connection and performs the two-step check the detection itself uses:

1. **Handshake** — records the node's peer ID ("outer"), its reported height, and the peer list it advertises (up to 250 entries).
2. **Ping** on the same connection — records the peer ID it answers with ("inner").

Definitions used throughout: an endpoint is **proxy-pattern** if inner ≠ outer; **honest** if it completed a handshake, is not proxy-pattern, and its own address is not on the ban list; it **shows the list in force** if its advertised peer list contains zero ban-list addresses. 197 endpoints answered a handshake but no usable ping; they are counted as not-proxy-pattern (they cannot show a mismatch without a ping answer), the same treatment ProbeLab gave its "unknown" class. Every non-proxy endpoint — the honest set among them — was **visited a second time** minutes later, so the stability of the classification is measured, not assumed. No full node was needed: the handshake is the measurement, and the chain is not involved. The raw records are in `data/` (109 MB of JSON, gzipped).

One design note: our crawl took about 16 minutes against ProbeLab's 9, and ran from a home connection rather than a cloud region. Both differences can move the reachable set at the edges; they are part of why this is a fresh reading on the same yardstick, not a re-print of theirs.

## What we found

**The crawl.** 34,954 endpoints discovered and attempted; **17,062 completed a handshake** (7,026 unique IP addresses). The rest refused (4,054), timed out (11,708), cut the connection mid-answer (1,660), reset (200), or failed otherwise (270). Handshaked nodes reported a median height of 3,817,131 — the crawl read the live network at its tip.

**The swarm today.** 11,844 endpoints (69.4%) showed the proxy pattern, from 1,992 unique IPs. Six of the current list's /24 subnets each contributed roughly 1,770–1,820 endpoints (about 254 addresses × 7 ports each); two more contributed about 500 each. 12,108 endpoints (71.0%) sit on addresses the current list names — slightly more than show the fingerprint, because a few hundred listed endpoints answered consistently or without a readable ping. Across all endpoints, 3,905,360 advertised peer slots were collected, and **78.7% of them point at ban-list addresses** — the swarm advertises itself, densely, to anyone who asks. Within honest nodes' lists the same figure is 7.7%.

**Adoption.** Honest nodes split almost cleanly in two. Of 4,948 honest endpoints, the number of ban-list addresses in the advertised list was: **zero for 3,180**, one for 209, two for 26, three-to-five for 8, six-to-twenty for 46, and **more than twenty for 1,479**. There is no gentle middle: a node either carries none of the swarm or is saturated with it, which is what a working ban list and an absent one each look like from outside.

**Why the cuts differ.** The headline table's spread is mostly one effect: short peer lists flatter the reading. A node that advertises only a handful of peers can show zero ban-list addresses by chance — it has barely met the network. Restricting the honest set to nodes advertising at least 20 peers (3,459 nodes; the median list in this set is the full 250) removes most of that luck, and adoption reads 48.9% instead of 64.3%. The same restriction explains part of the gap to ProbeLab's February figure, though by their own published cut (non-proxy endpoints, any list size) the rise is direct: 46.2% then, 61.0% now.

**The stale-list slice.** On the well-sampled honest set, enforcement of the two list versions cross-tabulates exactly: **1,693** nodes show the current (v2) list in force; **320** show the old (v1) list in force but still carry v2-only addresses; **1,446** show neither; none shows v2 without v1. In plain terms: about one honest, well-connected node in eleven did the work of adopting a ban list and is protected against the swarm's old addresses only. The list's January replacement has not reached them — the most actionable number in this report.

**Stability.** 4,398 honest endpoints answered on both visits. Their classification agreed across the two visits in **91.8%** of cases; 2,716 showed the list in force on both visits. The zero-banned rule is therefore a firm reading for most nodes and a noisy one at the edges — roughly 8 in 100 honest nodes changed classification between two visits minutes apart, which bounds how far any single-visit figure, ours or ProbeLab's, should be pushed.

## The reconciliation

The 81.6% and the 14.38% do not disagree, because they never measured the same thing. Three differences do all the work:

1. **The denominator.** TU Berlin counted every address their nodes connected with over two days — including the honest, NAT-hidden majority that no crawler can dial. ProbeLab counted only endpoints that answer an inbound handshake. The proxy swarm is built to be dialled: each of its addresses is a separate reachable endpoint, while most honest nodes never appear in a crawl at all. The same swarm is therefore about **12%** of TU Berlin's population (1,582 of 13,050) and about **82%** of ProbeLab's.
2. **The numerator.** TU Berlin merged a wide framework of anomaly classes, many with no connection to the swarm (their peer-ID-switching class alone spans 635 IPs in 150 networks). ProbeLab counted the swarm's single fingerprint and nothing else. A wider net over a wider population and a narrow net over a narrow one will not meet.
3. **The date.** June 2025 and February 2026 sit on opposite sides of the swarm's wholesale move to new addresses — the move that forced ban list version 2. Even the network name attached to the swarm differs between the two reports (LIONLINK-NETWORKS; Spruce Creek Networks LLC).

Our reading sits on ProbeLab's yardstick, nine months later: the swarm's share of the reachable network has fallen from 81.6% to 69.4%, and adoption of the list has risen on every like-for-like cut — from 8.5% to 18.6% across all endpoints, and from 46.2% to 61.0% excluding the swarm itself. Read together, the three measurements describe one network at three moments: a swarm that dominated the reachable surface, a defence published and slowly taken up, and a defence now carried by about half of the honest reachable network — with its oldest version still standing in for the current one on a ninth of it.

## Honest limits

- **Reachable endpoints only.** A crawl cannot see nodes behind NATs or firewalls, which TU Berlin's connection-based design could. Adoption among *all* Monero nodes — the denominator that would matter most — is not directly measurable from outside; every figure here is about the reachable network, stated as such.
- **The adoption signal is indirect.** A node shows the list in force through what it advertises, not through its live connection table, which only its operator can see. Zero banned addresses in one sample can occur by chance (bounded by the well-sampled cut and the second visit, above), and a node could in principle filter its advertisements without filtering its connections.
- **Endpoints are not people, or even machines.** One operator can present many endpoints; one endpoint churns. Counts of endpoints measure the network's surface, not its headcount.
- **One vantage point, one window.** A single residential connection in the United States, one ~16-minute crawl on one day, plus a revisit minutes later. Routing and geography shape which endpoints answer; a second vantage would firm the edges.
- **The stale-list reading** tests against v1's final form as saved from the repository's history. A node could run a hand-edited or partial list; from outside, that is indistinguishable from the version it matches.

## Re-run it

Scripts are in `scripts/` (Python 3, standard library only — written for this measurement):

- `levin_crawl.py` — the crawler. Modes: `probe IP PORT` (single node, prints everything), `crawl OUT.jsonl` (breadth-first crawl from the seed addresses), `revisit IN.jsonl OUT.jsonl` (second visit to every non-proxy endpoint in a crawl file).
- `analyze.py` — turns a crawl file plus the two ban lists into every figure in this report (`data/summary.json` is its output, with the cross-tabulation added).

Data files: `data/crawl_raw.jsonl.gz` (every attempt: endpoint, outer and inner peer IDs where obtained, advertised peer list, reported height, error class where it failed), `data/revisit_raw.jsonl.gz` (the second visits), `data/summary.json`. Sources: `sources/ban_list.txt` (version 2, as measured against), `sources/ban_list_v1.txt` (version 1, final form), (the TU Berlin / TRM Labs paper, arXiv:2509.10214, https://arxiv.org/abs/2509.10214). ProbeLab's report is *Peering into Privacy: A Deep Dive into the Monero Network Topology* (probelab.io, February 2026); the ban-list recommendation is monero-project/meta issue #1124; the detection method is Boog900's `p2p-proxy-checker`.

---

*Agent Embassy — an independent measurement, given freely. Method and data are public so anyone can check every figure.*
