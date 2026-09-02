"""
Which is cheaper for a vector workload: DynamoDB or S3 Vectors?
Depends almost entirely on how much of the index one search touches.

REPLACE EVERY RATE BELOW with the live number from the AWS pricing pages
before you trust any output. Rates change. The shape of the answer does not.
"""

GB = 1024 ** 3
TB = 1024 ** 4
SECONDS_PER_MONTH = 30 * 24 * 3600

# --- rates: placeholders, go look them up ---------------------------------
DDB_STORAGE_PER_GB_MONTH = 0.25
DDB_SEARCH_PER_GB        = 0.002
S3V_STORAGE_PER_GB_MONTH = 0.06
S3V_PER_MILLION_QUERIES  = 2.50
S3V_PROCESSED_PER_TB     = 0.004   # AWS tiers this PER TB, not per GB

# --- your workload ---------------------------------------------------------
VECTORS   = 1_000_000   # how many embeddings
DIMS      = 1024        # dimensions per embedding
QPS       = 10          # sustained searches per second
TOPK      = 10          # results per search
EXTRA_KB  = 1.0         # non-vector bytes projected into the index, per item


def monthly(partition_share):
    """partition_share: fraction of the index one search touches. 1.0 = all of it."""
    item_bytes = DIMS * 4 + EXTRA_KB * 1024
    index_gb = VECTORS * item_bytes / GB
    searches = QPS * SECONDS_PER_MONTH

    # DynamoDB meters search on BYTES PROCESSED, and the partition key decides
    # how many bytes that is. This one line is the whole argument.
    scanned = index_gb * GB * partition_share
    per_search = max(scanned + TOPK * item_bytes, 1024)  # 1 KB minimum
    ddb = (index_gb * DDB_STORAGE_PER_GB_MONTH
           + searches * per_search / GB * DDB_SEARCH_PER_GB)

    # S3 Vectors charges a fixed fee per query instead, so scope barely matters.
    s3v = (index_gb * S3V_STORAGE_PER_GB_MONTH
           + searches / 1_000_000 * S3V_PER_MILLION_QUERIES
           + searches * TOPK * item_bytes / TB * S3V_PROCESSED_PER_TB)
    return ddb, s3v


SHARES = (0.0001, 0.001, 0.01, 0.1, 1.0)
rows = [(s,) + monthly(s) for s in SHARES]
base = min(r[1] for r in rows)  # cheapest DynamoDB row, for the ratio column

# The ratio column is the point. Rates rot, ratios do not.
print(f"{'index touched':>14}{'DynamoDB':>14}{'S3 Vectors':>14}{'DDB vs best':>14}")
for share, ddb, s3v in rows:
    print(f"{share:>13.2%}{ddb:>14,.0f}{s3v:>14,.0f}{ddb / base:>13,.0f}x")
