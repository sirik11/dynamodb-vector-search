# DynamoDB vector search: cost model and latency benchmark

Companion code for the article **[Your Data Model Is Your Pricing Model](article/your-data-model-is-your-pricing-model.md)**.

AWS made vector search generally available in Amazon DynamoDB in August 2026. Most of the coverage led with the latency figure. The more consequential detail is in the pricing model: a vector index is billed on bytes written, bytes processed at search time, and bytes stored, and when the index defines a partition key, a search only touches the portion of the index holding that key value.

Which means the partition key sets your query surface, your latency, and your search bill from a single decision made at index creation.

These two scripts let you check that against your own workload instead of taking my word for it.

## Repository layout

| Path | What it is |
| --- | --- |
| [`article/your-data-model-is-your-pricing-model.md`](article/your-data-model-is-your-pricing-model.md) | The full article |
| [`article/placement-guide.md`](article/placement-guide.md) | Notes on how the figures are laid out in it |
| [`cost_model_short.py`](cost_model_short.py) | Fifty-line cost model, no dependencies |
| [`cost_model.py`](cost_model.py) | Same model with CLI arguments and crossover sweeps |
| [`bench_vector_search.py`](bench_vector_search.py) | Real `SearchVectors` latency benchmark against your own AWS account |
| [`figures/`](figures/) | The four diagrams, PNG for publishing and SVG to edit |

## Before you run anything

**Every rate in these files is a placeholder.** Replace them with live numbers from the AWS pricing pages before you trust any output or quote a figure anywhere:

- https://aws.amazon.com/dynamodb/pricing/
- https://aws.amazon.com/s3/pricing/

Rates change. The shape of the answer does not, which is the point of the exercise.

## `cost_model_short.py`

Fifty lines, no dependencies, no arguments. Edit the constants at the top and run it.

```bash
python3 cost_model_short.py
```

It prints monthly spend under both pricing shapes across a range of partition scopes. The line that matters is:

```python
scanned = index_gb * GB * partition_share
```

Search cost is linear in the fraction of the index a search touches. S3 Vectors charges a fixed fee per query instead, so its column barely moves as you change scope. Somewhere between those two behaviors the columns cross, and where they cross is your architecture decision.

Holding corpus, dimensions, throughput, and top K constant and varying only that fraction, the modeled monthly search cost moves across roughly four orders of magnitude. Same data, same queries, same service, one modeling decision.

## `cost_model.py`

The fuller version. Same model, plus command line arguments and crossover sweeps.

```bash
python3 cost_model.py --vectors 5_000_000 --dims 1024 --qps 50 --topk 20
python3 cost_model.py --sweep partition_share
python3 cost_model.py --sweep qps
```

`--sweep partition_share` is the one worth running first.

## `bench_vector_search.py`

Measures client-observed p50, p95, and p99 latency across top K values and partition scopes.

**This creates billable AWS resources.** It has a `--plan` mode that creates nothing and tells you what it would bill you for, and a `--teardown` that removes everything.

```bash
pip install boto3
python3 bench_vector_search.py --plan
python3 bench_vector_search.py --setup --docs 5000
python3 bench_vector_search.py --bench --queries 300
python3 bench_vector_search.py --teardown
```

Requires an AWS profile with DynamoDB and Bedrock access. Embeddings come from Titan Text Embeddings V2 by default; swap the model if you like, but keep stored and query embeddings from the same model or the scores are meaningless.

It prints a markdown table you can paste straight into a writeup.

## A note on reporting your numbers

What this measures is client-observed round trip, which is what your users feel. It is not the service-side figure AWS quotes, and it will be higher. If you publish your results, say which one you are reporting. That single sentence is what makes the numbers useful to anyone else.

If you run these, I would like to see what you get.

## The short version of the argument

Read the four AWS options by pricing shape rather than by latency and the choice gets much clearer, because the shape tells you what each one was built to reward.

- **DynamoDB vector search** has no fixed per-request fee. Bytes written, processed, and stored, with a 1 KB minimum on writes and searches. Rewards **small partitions queried hot**.
- **S3 Vectors** charges a fixed fee per million queries plus tiered data processing that gets cheaper as the index grows. Rewards **large indexes queried at moderate rates**.
- **OpenSearch Service** gives you keyword and vector scoring in one query, plus the range filters and aggregations the DynamoDB index deliberately omits. You pay for capacity whether or not anyone queries it. Rewards **steady, high-value traffic**.
- **Aurora / RDS with pgvector** is the choice when the answer needs a join rather than a neighbor. You pay for the instance, so retrieval feels free right up until it is the reason you resize.

Four DynamoDB limits worth knowing before you commit: inline filters are exact match only, top K caps at 100, there is no lexical (BM25) component, and responses cap at 16 MB with no pagination.

And whichever store you pick, the hardest question is not a vector question. An embedding is derived data, wrong from the moment its source changes and it does not. Answer these three in writing first:

1. When a source attribute changes, what regenerates its embedding, and how quickly?
2. What staleness is acceptable, stated as a number rather than as "quickly"?
3. Who finds out when regeneration silently stops?

Full reasoning is in [the article](article/your-data-model-is-your-pricing-model.md).

## Figures

`figures/` holds the original diagrams from the article, as PNG for publishing and SVG if you want to edit them. They are mine, drawn from scratch. Reuse them with attribution.

## License

[MIT](LICENSE). Use the code however you like.
