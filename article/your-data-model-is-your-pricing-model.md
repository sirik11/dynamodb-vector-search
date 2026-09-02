# Your Data Model Is Your Pricing Model

*AWS just made the embedding a column. The interesting consequence is not speed. It is that one data modeling decision, made on day one, now sets your query surface, your latency, and your bill at the same time.*

On August 5, 2026, AWS made vector search generally available in Amazon DynamoDB. The announcement led with the numbers you would expect: single-digit millisecond latency, 99 percent plus recall, a design that reaches trillions of vectors, no servers to provision or patch, no maintenance windows.

Within a day, most of the commentary had compressed into one sentence. You do not need a vector database anymore.

I want to argue that this reading misses the launch almost entirely, and that the actual story is buried in the pricing page. And that the hardest question this raises is not a vector question at all, which is where I end up at the bottom.

## What shipped

Vector search in DynamoDB is a new index type created on an attribute that holds an embedding.

You generate the embedding with whatever model you prefer, Titan Text Embeddings on Bedrock, Cohere Embed, an OpenAI embedding model, and write it into the item with an ordinary `PutItem` or `UpdateItem`. DynamoDB [replicates it into the index at 32-bit float precision](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.Requirements.html), so anything you store at higher precision loses precision on the way in. No schema migration. That is easy to skim past and it is most of why adoption will be fast.

You then create the index, declaring dimensions, distance function, and any non-vector attributes you want available as filters. It supports [up to 4096 dimensions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/ServiceQuotas.html) and Euclidean, Cosine, and Dot product distance. Queries go through a new `SearchVectors` API that takes a query vector, a top K of up to 100, and optional filters, and returns results ranked by similarity.

One detail to get right before you write a threshold anywhere, because the direction flips: for Cosine and Euclidean, lower scores mean more similar, with zero meaning identical. For dot product, higher means more similar. [AWS calls Cosine the safe default](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.html) when you are unsure, since it compares direction and ignores magnitude, and points to Euclidean when magnitude carries meaning. Reverse that comparison and you ship a system that confidently returns the least relevant result available, which is the class of bug that survives a demo and dies in production.

## The pipeline you get to delete

![Before and after architecture diagram. Before: an application reads and writes to DynamoDB, a sync pipeline built from CDC, ETL, or Lambda copies data into a separate vector database, and results return to the application across two round trips, with annotations noting a second service to pay for, data movement charges, a sync lag, two sets of IAM permissions, and one more thing on call. After: the application calls SearchVectors against a single DynamoDB table holding operational attributes and a vector index on the same item, with the embedding model as the only remaining separate component.](../figures/fig1-pipeline-that-disappears.png)

Before this, if your operational data lived in DynamoDB and you wanted semantic retrieval over it, you copied that data into a dedicated vector store and maintained a synchronization pipeline between the two. AWS says this plainly in the launch post. It is worth reading the full bill for that pipeline rather than nodding past it.

It costs a service to run. It costs data movement. It costs a second set of IAM permissions and a second failure domain. It puts one more thing on call.

And it introduces a lag, which is the line item people underestimate, because that lag means the embedding always describes a slightly older version of the row than the one your application just read. Most stale-retrieval behavior I have seen traces to that gap rather than to anything the model did.

Putting the vector on the same item shrinks that gap. It does not close it: AWS is explicit that [vector indexing happens asynchronously](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.html) after the write is applied, in every Region including the one you wrote to, so a delay still separates an acknowledged write from a searchable vector. What changes is whose problem that delay is. That is a real architectural win, and it is why this launch matters. But it is not the part that will decide whether your system is affordable.

## The decision that prices everything

![Diagram titled One decision, three consequences. A central dark box reads Vector index partition key, chosen once at index creation, with three arrows leading to three panels. Query surface: every search runs inside a single value of the key, so a catalog keyed by marketplace searches one marketplace and never the whole index, and global nearest-neighbor across the entire corpus is not on the menu, making this a tenanted retrieval index rather than a general vector database. Latency: the key controls how vectors distribute across partitions, which is what lets the index scale out while latency stays predictable, so single-digit milliseconds is a consequence of scoping and the speed is bought with the scope. Unit economics: search is billed on bytes processed with no capacity units and no fixed per-request fee, and a search touches only the portion of the index holding that partition key value, so narrowing the partition shrinks the bill. A closing banner notes you cannot tune your way out of a partition key, because changing it means building a new index and backfilling the corpus behind it.](../figures/fig2-partition-key-lever.png)

Here is the part that did not make anyone's headline.

The vector index takes its own partition key. AWS describes what it does in two separate places, and the two descriptions are usually read separately. Put them side by side and something falls out.

From the launch post: the partition key controls how DynamoDB distributes vectors across partitions, letting the index scale out while maintaining predictable latencies, and each search is scoped to a single partition key value.

From the pricing model: a vector index is billed on three dimensions, the data you write into it, the data processed when you search, and the data you store, all metered per byte with no capacity units to provision. And when the index defines a partition key, a search is limited to the portions of the index holding the searched value of that key.

Read those together. The partition key does not just decide what you are allowed to ask. Because search is metered on bytes processed, and the partition key determines how much of the index a search touches, **the partition key is also the single largest lever on your search bill.**

One decision, taken at index creation, before you have real traffic, sets three things simultaneously:

- **Your query surface.** Every search runs inside one value of the key. A catalog partitioned by marketplace searches one marketplace, never the whole catalog. Global nearest-neighbor across the entire corpus is not available.
- **Your latency.** The scoping is what keeps latency predictable as the index grows. The single-digit milliseconds are not free. They are bought with the scope.
- **Your unit economics.** Narrow partitions mean fewer bytes processed per search, which means a smaller bill, directly and proportionally.

Search is the lever people notice. Writes are the one they find on the invoice. The index meters the data you write into it on the same per-byte basis, with the same one kilobyte minimum, and that is charged on top of the write to the table itself. Every `PutItem` or `UpdateItem` that touches the embedded attribute bills the whole vector again, not a delta, so a 768-dimension vector is roughly three kilobytes charged per write, per item, every time. For a corpus you load once and read forever this rounds to nothing. For anything with churn, product descriptions edited daily, documents that get revised, a support corpus that regenerates on every ticket update, it can exceed the search line entirely. Worth modeling before it surprises you, which is what the `--rewrites` argument in the fuller script is for.

I wrote a small model to see how strong that third effect is. Holding corpus, dimensions, throughput, and top K constant and varying only the fraction of the index each search touches, the modeled monthly search cost moves across roughly four orders of magnitude. Same data. Same queries. Same service. One modeling decision.

I am deliberately not quoting dollar figures, because published rates change and mine are placeholders you should replace. The sensitivity is the finding, not the total. That is why the script prints a ratio column next to the dollars: rates rot, ratios do not. The last column is the one to read. The script is at the end so you can run it against live rates and your own access pattern.

This is why I think "you do not need a vector database anymore" is the wrong takeaway. What AWS shipped is not a general-purpose vector database with a convenient location. It is a **tenanted retrieval index**, priced to reward small partitions queried hot. If your access pattern is naturally scoped, per customer, per workspace, per region, per agent session, it is close to ideal. If your access pattern is "search everything," you are about to pay to scan everything, on every query, forever.

## The other constraints worth knowing before you commit

Four more limits shape what you can build, none of which appeared in the coverage I read:

**Inline filters are exact match only.** You can narrow on an attribute equaling a value. [Comparison, range, and set-membership operators](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.html) are, in AWS's words, not yet available, so "semantically similar documents from the last thirty days" is not expressible in the query. The workaround is bucketing, encoding a timestamp as a day key or a price as a tier and matching the bucket exactly. It works, at the cost of granularity and a schema decision you have to make correctly before the index exists.

**Top K caps at 100.** Comfortable for ordinary retrieval, tight for anything that does wide recall and then reranks, since 100 candidates going into a reranker is not much headroom. It also caps how far the over-fetch-and-filter workaround can carry you.

**There is no lexical component.** No BM25, no scoring on literal word matches. Hybrid retrieval, which blends literal and semantic matching and frequently beats either alone on document search, is therefore not a single call. You either run a second system for the lexical half and merge in your application, or you accept semantic-only retrieval.

**[Responses cap at 16 MB with no pagination.](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.Requirements.html)** You cannot ask for the next page. The combination that hits this is a wide projection, large items, and a high top K. If your items are big, narrow the projection or lower the top K.

None of this makes it a weak service. It makes it a specific one, and knowing the specifics before you commit is the entire job.

## Reading the four options by pricing shape

![Four cards comparing where embeddings can live on AWS, each showing what it buys you, what it costs you, its pricing shape, and when to reach for it. DynamoDB vector search: vectors on the same item as operational attributes at single-digit millisecond latency, constrained by partition-scoped search, exact-match-only filters, a top K cap of 100, no lexical component, and a 16 MB response cap; priced purely per byte with no fixed per-request fee, rewarding small partitions queried hot. S3 Vectors: the cheapest place for a very large index at up to two billion vectors per index and up to ninety percent lower total cost, constrained to roughly 100 millisecond to sub-second latency; priced as a fixed fee per million queries plus tiered data processing, rewarding large indexes queried at moderate rates. OpenSearch Service: hybrid keyword and vector scoring in one query plus range filters and aggregations, at the cost of a cluster to size and tune; you pay for capacity whether or not you query it. Aurora or RDS with pgvector: similarity joined to relational data inside one transaction, at the cost of owning index tuning and scaling; you pay for the instance.](../figures/fig3-four-places-by-pricing-shape.png)

Once you start reading these stores by pricing shape rather than by latency, the choice gets much clearer, because the shape tells you what each one was built to reward.

**DynamoDB vector search** has no fixed per-request fee at all. You pay purely for bytes written, processed, and stored, with a one kilobyte minimum on writes and searches. For scale, a 768-dimension vector is roughly three kilobytes, so most vector payloads bill purely per byte. The shape rewards small partitions queried at high rates.

**S3 Vectors**, generally available since December 2025, is the opposite shape. It charges a fixed fee per million queries plus tiered data processing that gets cheaper as the index grows. It holds up to two billion vectors per index and ten thousand indexes per bucket, and AWS puts the reduction in total cost to upload, store, and query at up to ninety percent. Latency lands roughly between a hundred milliseconds and a second. The shape rewards large indexes queried at moderate rates.

Those two sentences are the whole comparison. Not "which is faster."

**OpenSearch Service** stays the answer when retrieval quality depends on literal terms as much as meaning, because it gives you keyword and vector scoring in one query along with the range filtering and aggregations the DynamoDB index deliberately omits. You pay for capacity whether or not anyone queries it, which rewards steady, high-value traffic.

**Aurora or RDS with pgvector** is the choice when the answer needs a join rather than a neighbor. Similarity, joins, ranges, and aggregates in one transactional query is a combination none of the others offer. You pay for the instance, so retrieval feels free right up until it is the reason you resize.

There is also vector search in MemoryDB if your working set already lives in memory.

These are leanings rather than walls. AWS positions more than one of them for agentic workloads and the overlap is real.

## How I would choose

![A four-step decision flow, answered in order, stopping at the first yes. First, does retrieval quality depend on literal term matching, range filters, or aggregations as much as on semantics, which leads to OpenSearch Service. Second, does the answer need to be joined to relational data inside a single transaction, which leads to Aurora or RDS with pgvector. Third, is the index very large, the query volume modest, and sub-second latency acceptable, which leads to S3 Vectors. Fourth, does the operational data already live in DynamoDB and is the read on a latency-sensitive path, which leads to DynamoDB vector search. A closing note reads that whichever branch you land on, you still own the refresh contract, because embeddings are derived data.](../figures/fig4-how-i-would-choose.png)

The capability questions come first and the convenience question comes last, deliberately.

A missing capability is expensive to discover late. Build on a store that cannot express a range filter, then learn in week six that users want recency weighting, and you are not tuning a parameter, you are migrating. Convenience is cheap to discover late, because the worst case is that you did slightly more work than necessary.

So I would rather rule out capability constraints first and land on the convenient option because nothing disqualified it, than start from the convenient option and negotiate backwards.

And if you land on DynamoDB, the very next thing to write down, before any code, is the partition key and why. Not the embedding model. Not the chunking strategy. The partition key, because it is the one choice you cannot tune your way out of. Changing it means building a new index and backfilling the corpus behind it.

## The question that has nothing to do with vectors

Whichever branch you take, the hardest question is still unanswered, and it is not a vector question.

An embedding is derived data. It has the same properties as a materialized view: computed from a source at a point in time, and wrong from the moment the source changes and it does not.

Storing the vector beside the source shrinks the transport gap. It does not remove the recompute question, and in one specific way it makes the failure quieter. If the description changes and nothing regenerates the embedding, you now have an item whose vector misrepresents its own attributes, from inside your source of truth. There is no lagging pipeline to point at. Nothing in the architecture looks broken. There is just a row that retrieves for the wrong queries, indefinitely.

Model changes have the same shape and almost nobody plans for them on day one. Embeddings from two different models are not comparable, so changing your embedding model is a full backfill of the corpus. Put a model version attribute on the item before you need one.

Before choosing any store, I would answer three questions in writing:

1. When a source attribute changes, what regenerates its embedding, and how quickly?
2. What staleness is acceptable, stated as a number rather than as "quickly"?
3. Who finds out when regeneration silently stops?

Every one of the four stores can serve a system with good answers to those. None of them can save a system without them.

## Run the numbers yourself

I want to be careful here. Every rate on the AWS pricing pages can change, and I am not going to publish a dollar figure that someone screenshots six months from now. So instead of my numbers, here is the model. Fill in the live rates and your own access pattern, and it will tell you which side of the crossover you are on.

```python
"""
Which is cheaper for a vector workload: DynamoDB or S3 Vectors?
Depends almost entirely on how much of the index one search touches.

REPLACE EVERY RATE BELOW with the live number from the AWS pricing pages
before you trust any output. Rates change. The shape of the answer does not.
"""

GB = 1024 ** 3
SECONDS_PER_MONTH = 30 * 24 * 3600

# --- rates: placeholders, go look them up ---------------------------------
DDB_STORAGE_PER_GB_MONTH = 0.25
DDB_SEARCH_PER_GB        = 0.002
S3V_STORAGE_PER_GB_MONTH = 0.06
S3V_PER_MILLION_QUERIES  = 2.50
S3V_PROCESSED_PER_GB     = 0.004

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
           + searches * TOPK * item_bytes / GB * S3V_PROCESSED_PER_GB)
    return ddb, s3v


SHARES = (0.0001, 0.001, 0.01, 0.1, 1.0)
rows = [(s,) + monthly(s) for s in SHARES]
base = min(r[1] for r in rows)  # cheapest DynamoDB row, for the ratio column

# The ratio column is the point. Rates rot, ratios do not.
print(f"{'index touched':>14}{'DynamoDB':>14}{'S3 Vectors':>14}{'DDB vs best':>14}")
for share, ddb, s3v in rows:
    print(f"{share:>13.2%}{ddb:>14,.0f}{s3v:>14,.0f}{ddb / base:>13,.0f}x")
```

The one line that matters is `scanned = index_gb * GB * partition_share`. DynamoDB meters search on bytes processed, so search cost is linear in the fraction of the index a search touches. Cut that fraction by a factor of a hundred and your search cost falls by roughly the same factor. S3 Vectors charges a fixed fee per query instead, so its column barely moves at all as you change scope.

Run it across a range of `partition_share` values and the two columns cross. Where they cross is your architecture decision, and it is not a decision about vectors. It is a decision about your partition key.

A fuller version with command line arguments and crossover sweeps is here, along with everything below: **[github.com/sirik11/dynamodb-vector-search](https://github.com/sirik11/dynamodb-vector-search)**

```bash
python3 cost_model.py --sweep partition_share
```

The second thing worth measuring is latency. There is a benchmark script in the same repo that stands up a table of embedded documents across several partition key values and times `SearchVectors` at top K of 1, 10, 50, and 100, with and without an inline filter, then prints p50, p95, and p99 as a markdown table. It creates billable resources, so it has a `--plan` mode that creates nothing and a `--teardown` that removes everything.

```bash
python3 bench_vector_search.py --plan
```

If your figures come in above the launch post, that is not a contradiction. AWS quotes service-side latency and this measures client-observed round trip. State which one you are reporting and the numbers become useful to everyone else.

I would rather see ten engineers publish their own measured numbers than read one more post quoting the same press release. If you run this, I would like to see what you get.

## What I would watch next

**Range conditions on inline filters.** If exact-match filtering grows range support, a meaningful share of today's OpenSearch cases collapse back into DynamoDB.

**A lexical component.** Hybrid scoring in one call is currently the clearest reason to stay on OpenSearch, so it is where I would expect pressure next.

**Local development.** Reports around the launch point to vector search arriving via a DynamoDB-compatible adapter for local and self-managed use. Confirm the state of it before committing a team, because a retrieval path nobody can exercise locally is a retrieval path nobody refactors with confidence.

**Whether the partition key gets easier to change.** Right now it does not, which is precisely why it deserves the whiteboard time.

---

The real shift is not that a vector database became unnecessary. It is that "where do the embeddings live" stopped being an infrastructure question and went back to being a data modeling question, which is where it always belonged.

The embedding is a column now. The partition key is the product. Pick it on purpose.

---

### Sources

- [Amazon DynamoDB now supports real-time vector search at any scale](https://aws.amazon.com/blogs/aws/amazon-dynamodb-now-supports-real-time-vector-search-at-any-scale/), AWS News Blog, August 5, 2026
- [Build semantic search with native vector support in Amazon DynamoDB](https://aws.amazon.com/blogs/database/build-semantic-search-with-native-vector-support-in-amazon-dynamodb/), AWS Database Blog
- [Amazon DynamoDB pricing](https://aws.amazon.com/dynamodb/pricing/)
- [Amazon S3 Vectors is now generally available with 40 times the scale of preview](https://aws.amazon.com/about-aws/whats-new/2025/12/amazon-s3-vectors-generally-available/), AWS What's New, December 2, 2025
- [AWS Introduces Native Vector Search for DynamoDB](https://www.infoq.com/news/2026/08/aws-dynamodb-vector-search/), InfoQ
- [Amazon DynamoDB Developer Guide: Vector search](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.html)
