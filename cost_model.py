#!/usr/bin/env python3
"""
cost_model.py

Models the monthly bill for a vector retrieval workload under two pricing
SHAPES: DynamoDB vector search (pure per-byte, no fixed per-request fee) and
S3 Vectors (fixed fee per million queries plus tiered data processing).

The point of this script is not the numbers. It is the SHAPE. DynamoDB is
priced to reward small partitions queried hot. S3 Vectors is priced to reward
large indexes queried at moderate rates. This finds the crossover for YOUR
workload.

    IMPORTANT
    Every rate below is a placeholder you must replace with the live rate from
    the AWS pricing pages before you quote a number anywhere. Rates change.
    Shapes do not.

      https://aws.amazon.com/dynamodb/pricing/
      https://aws.amazon.com/s3/pricing/

Usage:
    python3 cost_model.py
    python3 cost_model.py --vectors 5_000_000 --dims 1024 --qps 50 --topk 20
    python3 cost_model.py --sweep qps
"""

import argparse
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# RATES - VERIFY ALL OF THESE AGAINST THE LIVE PRICING PAGE BEFORE PUBLISHING
# ---------------------------------------------------------------------------
DDB_VECTOR_STORAGE_PER_GB_MONTH = 0.25
DDB_VECTOR_SEARCH_PER_GB        = 0.002
DDB_VECTOR_WRITE_PER_GB         = 0.10   # PLACEHOLDER, look this up
DDB_MIN_BILLED_BYTES            = 1024   # 1 KB minimum on writes and searches

S3V_QUERY_PER_MILLION           = 2.50
S3V_STORAGE_PER_GB_MONTH        = 0.06   # PLACEHOLDER, look this up
S3V_DATA_PROCESSED_PER_TB       = 0.004  # PLACEHOLDER. AWS tiers this PER TB

SECONDS_PER_MONTH = 30 * 24 * 3600
GB = 1024 ** 3
TB = 1024 ** 4


@dataclass
class Workload:
    vectors: int          # total vectors in the corpus
    dims: int             # embedding dimensions
    qps: float            # search queries per second, sustained
    topk: int             # results requested per search
    projected_kb: float   # non-vector bytes projected into the index, per item
    partition_share: float  # fraction of the index one search touches (0-1]
    rewrites_per_month: int  # embeddings regenerated per month (refresh churn)

    @property
    def vector_bytes(self) -> int:
        """4 bytes per float32 dimension. A 768-dim vector is about 3 KB."""
        return self.dims * 4

    @property
    def item_index_bytes(self) -> float:
        return self.vector_bytes + self.projected_kb * 1024

    @property
    def index_gb(self) -> float:
        return self.vectors * self.item_index_bytes / GB

    @property
    def searches_per_month(self) -> float:
        return self.qps * SECONDS_PER_MONTH


def billed(nbytes: float) -> float:
    return max(nbytes, DDB_MIN_BILLED_BYTES)


def dynamodb_cost(w: Workload) -> dict:
    storage = w.index_gb * DDB_VECTOR_STORAGE_PER_GB_MONTH

    # Search is metered on bytes processed. The partition key limits a search
    # to the portion of the index holding that partition key value. This is the
    # whole reason the data model is the pricing model.
    bytes_scanned = w.index_gb * GB * w.partition_share
    bytes_returned = w.topk * w.item_index_bytes
    per_search = billed(bytes_scanned + bytes_returned)
    search = w.searches_per_month * per_search / GB * DDB_VECTOR_SEARCH_PER_GB

    write = w.rewrites_per_month * billed(w.item_index_bytes) / GB * DDB_VECTOR_WRITE_PER_GB

    return {"storage": storage, "search": search, "write": write,
            "total": storage + search + write}


def s3_vectors_cost(w: Workload) -> dict:
    storage = w.index_gb * S3V_STORAGE_PER_GB_MONTH
    fixed = w.searches_per_month / 1_000_000 * S3V_QUERY_PER_MILLION
    processed = (w.searches_per_month * w.topk * w.item_index_bytes / TB
                 * S3V_DATA_PROCESSED_PER_TB)
    write = 0.0  # folded into S3 PUT pricing, look up for your access pattern
    return {"storage": storage, "search": fixed + processed, "write": write,
            "total": storage + fixed + processed}


def show(w: Workload) -> None:
    d, s = dynamodb_cost(w), s3_vectors_cost(w)
    print(f"\nCorpus {w.vectors:,} vectors at {w.dims} dims "
          f"({w.vector_bytes/1024:.1f} KB each), index {w.index_gb:,.1f} GB")
    print(f"{w.qps:g} qps sustained, top K {w.topk}, "
          f"each search touching {w.partition_share:.2%} of the index")
    print(f"{w.rewrites_per_month:,} embedding regenerations per month\n")

    rows = [("storage", "search", "write", "total")]
    print(f"{'':<22}{'storage':>12}{'search':>12}{'write':>12}{'total':>12}")
    for name, c in (("DynamoDB vector idx", d), ("S3 Vectors", s)):
        print(f"{name:<22}{c['storage']:>12,.2f}{c['search']:>12,.2f}"
              f"{c['write']:>12,.2f}{c['total']:>12,.2f}")
    cheaper = "DynamoDB" if d["total"] < s["total"] else "S3 Vectors"
    ratio = max(d["total"], s["total"]) / max(min(d["total"], s["total"]), 1e-9)
    print(f"\n{cheaper} is cheaper here by {ratio:.1f}x. "
          f"USD per month, before the base table and the embedding model.\n")


def sweep(w: Workload, axis: str) -> None:
    print(f"\nCrossover sweep on {axis}. Everything else held constant.\n")
    print(f"{axis:>14}{'DynamoDB':>14}{'S3 Vectors':>14}{'cheaper':>14}")
    values = {
        "qps": [0.1, 1, 5, 10, 50, 100, 500, 1000],
        "vectors": [10_000, 100_000, 1_000_000, 10_000_000, 100_000_000],
        "partition_share": [0.0001, 0.001, 0.01, 0.1, 0.5, 1.0],
        "topk": [1, 5, 10, 25, 50, 100],
    }[axis]
    for v in values:
        setattr(w, axis, v)
        d, s = dynamodb_cost(w)["total"], s3_vectors_cost(w)["total"]
        label = "DynamoDB" if d < s else "S3 Vectors"
        fmt = f"{v:,.4g}" if isinstance(v, float) else f"{v:,}"
        print(f"{fmt:>14}{d:>14,.2f}{s:>14,.2f}{label:>14}")
    print()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--vectors", type=int, default=1_000_000)
    p.add_argument("--dims", type=int, default=1024)
    p.add_argument("--qps", type=float, default=10)
    p.add_argument("--topk", type=int, default=10)
    p.add_argument("--projected-kb", type=float, default=1.0)
    p.add_argument("--partition-share", type=float, default=0.001,
                   help="fraction of the index one search touches; 1.0 means no partition key")
    p.add_argument("--rewrites", type=int, default=100_000)
    p.add_argument("--sweep", choices=["qps", "vectors", "partition_share", "topk"])
    a = p.parse_args()

    w = Workload(a.vectors, a.dims, a.qps, a.topk, a.projected_kb,
                 a.partition_share, a.rewrites)
    if a.sweep:
        sweep(w, a.sweep)
    else:
        show(w)
        print("Try --sweep partition_share. That column is the article.")


if __name__ == "__main__":
    main()
