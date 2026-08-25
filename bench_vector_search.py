#!/usr/bin/env python3
"""
bench_vector_search.py

Measures p50 / p95 / p99 latency for DynamoDB vector search across top-K values
and partition scopes, so you can publish measured numbers instead of quoting a
launch post.

    THIS CREATES BILLABLE AWS RESOURCES.
    Run --plan first. Run --teardown when you are done. Check your bill.

Requires: boto3, an AWS profile with DynamoDB and Bedrock access.

    pip install boto3
    python3 bench_vector_search.py --plan
    python3 bench_vector_search.py --setup   --docs 5000
    python3 bench_vector_search.py --bench   --queries 300
    python3 bench_vector_search.py --teardown

Notes
  Embeddings come from Bedrock Titan Text Embeddings V2 by default. Swap the
  model if you use something else; just keep the query embeddings and the
  stored embeddings from the SAME model, or the scores are meaningless.

  Latency here is client-observed round trip, which is what your users feel.
  It is not the service-side figure AWS quotes, and it will be higher. Say so
  when you publish it.
"""

import argparse
import json
import random
import statistics
import string
import sys
import time

TABLE = "vector-bench"
INDEX = "vector-bench-idx"
REGION = "us-east-1"
EMBED_MODEL = "amazon.titan-embed-text-v2:0"
DIMS = 1024
PARTITION_VALUES = ["tenant-a", "tenant-b", "tenant-c", "tenant-d"]

WORDS = ("cloud storage latency index retrieval semantic pipeline schema "
         "partition throughput embedding cluster serverless ingestion query "
         "vector recall filter shard replica").split()


def clients():
    try:
        import boto3
    except ImportError:
        sys.exit("pip install boto3")
    return (boto3.client("dynamodb", region_name=REGION),
            boto3.client("bedrock-runtime", region_name=REGION))


def embed(bedrock, text: str) -> list:
    r = bedrock.invoke_model(
        modelId=EMBED_MODEL,
        body=json.dumps({"inputText": text, "dimensions": DIMS,
                         "normalize": True}))
    return json.loads(r["body"].read())["embedding"]


def synth(n: int) -> list:
    random.seed(7)
    return [" ".join(random.choices(WORDS, k=random.randint(12, 40)))
            for _ in range(n)]


def plan(args) -> None:
    print(f"""
Plan
  region          {REGION}
  table           {TABLE}  (on-demand, created then deleted)
  vector index    {INDEX}  cosine, {DIMS} dims, partition key 'tenant'
  documents       {args.docs:,} synthetic docs across {len(PARTITION_VALUES)} tenants
  embeddings      {args.docs:,} Bedrock calls at setup, {args.queries} at bench time

What this bills you for
  Bedrock embedding calls  ({args.docs + args.queries:,} short inputs)
  DynamoDB writes, vector index writes, storage for the run
  DynamoDB vector searches ({args.queries} per configuration)

Nothing has been created. Run with --setup to proceed.
""")


def setup(args) -> None:
    ddb, bedrock = clients()
    print(f"creating table {TABLE}")
    ddb.create_table(
        TableName=TABLE,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "docId", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "docId", "AttributeType": "S"}])
    ddb.get_waiter("table_exists").wait(TableName=TABLE)

    docs = synth(args.docs)
    print(f"embedding and writing {len(docs):,} docs")
    t0 = time.time()
    for i, text in enumerate(docs):
        vec = embed(bedrock, text)
        ddb.put_item(TableName=TABLE, Item={
            "docId": {"S": f"doc-{i:07d}"},
            "tenant": {"S": PARTITION_VALUES[i % len(PARTITION_VALUES)]},
            "category": {"S": random.choice(["alpha", "beta", "gamma"])},
            "body": {"S": text},
            "embedding": {"L": [{"N": f"{v:.6f}"} for v in vec]}})
        if (i + 1) % 250 == 0:
            print(f"  {i+1:,} / {len(docs):,}  ({time.time()-t0:.0f}s)")

    print(f"""
Docs are loaded. Create the vector index now, then run --bench.

The index is created through the DynamoDB console or the API with:
  vector attribute   embedding
  dimensions         {DIMS}
  distance function  COSINE
  partition key      tenant
  inline filters     category
  projection         choose deliberately, it changes both latency and cost

Console: DynamoDB > Tables > {TABLE} > Indexes > Create vector index
Wait for status Active before benchmarking.
""")


def search(ddb, vec, topk, tenant=None, category=None):
    kwargs = {
        "TableName": TABLE,
        "IndexName": INDEX,
        "QueryVector": {"L": [{"N": f"{v:.6f}"} for v in vec]},
        "TopK": topk,
        "ReturnConsumedCapacity": "TOTAL",
    }
    if tenant:
        kwargs["PartitionKeyValue"] = {"S": tenant}
    if category:
        kwargs["FilterExpression"] = {"category": {"S": category}}
    return ddb.search_vectors(**kwargs)


def bench(args) -> None:
    ddb, bedrock = clients()
    print(f"embedding {args.queries} query strings")
    qvecs = [embed(bedrock, q) for q in synth(args.queries)]

    configs = [
        ("topK=1,  one tenant",   dict(topk=1,   tenant=PARTITION_VALUES[0])),
        ("topK=10, one tenant",   dict(topk=10,  tenant=PARTITION_VALUES[0])),
        ("topK=50, one tenant",   dict(topk=50,  tenant=PARTITION_VALUES[0])),
        ("topK=100, one tenant",  dict(topk=100, tenant=PARTITION_VALUES[0])),
        ("topK=10, +filter",      dict(topk=10,  tenant=PARTITION_VALUES[0],
                                       category="alpha")),
    ]

    print(f"\n| configuration | p50 ms | p95 ms | p99 ms | mean RCU |")
    print(f"|---|---|---|---|---|")
    for label, kw in configs:
        lat, caps, failures = [], [], 0
        for vec in qvecs:
            t0 = time.perf_counter()
            try:
                r = search(ddb, vec, **kw)
                lat.append((time.perf_counter() - t0) * 1000)
                cap = r.get("ConsumedCapacity", {}).get("CapacityUnits")
                if cap is not None:
                    caps.append(cap)
            except Exception as e:  # noqa: BLE001
                failures += 1
                if failures == 1:
                    print(f"| {label} | error: {type(e).__name__} | | | |")
                    break
        if not lat:
            continue
        lat.sort()
        p = lambda q: lat[min(int(len(lat) * q), len(lat) - 1)]  # noqa: E731
        cap_s = f"{statistics.mean(caps):.2f}" if caps else "n/a"
        print(f"| {label} | {statistics.median(lat):.1f} | "
              f"{p(0.95):.1f} | {p(0.99):.1f} | {cap_s} |")

    print("""
Report these as client-observed round trip from your region to the table's
region, and say how many samples. If your numbers differ from the launch post,
that is not a contradiction, it is a different measurement. Explain which.
""")


def teardown(args) -> None:
    ddb, _ = clients()
    print(f"deleting table {TABLE} (this removes the vector index with it)")
    ddb.delete_table(TableName=TABLE)
    ddb.get_waiter("table_not_exists").wait(TableName=TABLE)
    print("gone. confirm in Cost Explorer tomorrow, not today.")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--plan", action="store_true")
    p.add_argument("--setup", action="store_true")
    p.add_argument("--bench", action="store_true")
    p.add_argument("--teardown", action="store_true")
    p.add_argument("--docs", type=int, default=5000)
    p.add_argument("--queries", type=int, default=300)
    a = p.parse_args()

    if a.plan:
        plan(a)
    elif a.setup:
        setup(a)
    elif a.bench:
        bench(a)
    elif a.teardown:
        teardown(a)
    else:
        p.print_help()
        print("\nStart with --plan.")


if __name__ == "__main__":
    main()
