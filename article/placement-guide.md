# Placement guide

Five images total. Four go inside the article. One does not go on Medium at all.

## The order, at a glance

| # | Where | File | What it is |
|---|---|---|---|
| 0 | Very top, under the subtitle | `cover-your-data-model-is-your-pricing-model.png` | Featured image |
| 1 | Under the heading **The pipeline you get to delete** | `fig1-pipeline-that-disappears.png` | Before and after |
| 2 | Under the heading **The decision that prices everything** | `fig2-partition-key-lever.png` | The centerpiece |
| 3 | Under the heading **Reading the four options by pricing shape** | `fig3-four-places-by-pricing-shape.png` | Four stores, 2x2 |
| 4 | Under the heading **How I would choose** | `fig4-how-i-would-choose.png` | Decision flow |
| - | Not on Medium | `cover-social-1200x630.png` | LinkedIn card only |

The markdown file already has every image sitting in the right spot. If you paste the whole thing into Medium, you will see the alt text appear as plain text at each of those four positions. Delete that line and drop the matching image in its place.

---

## Step by step

### 0. Cover

Place it immediately below the subtitle line, before the paragraph beginning "On August 5, AWS made vector search generally available."

No caption. It is the hero, not a figure.

Medium takes the first image in the post as the preview card, so putting it here is what makes it show up on the feed and on Twitter or LinkedIn previews. Confirm it in the publish dialog before you hit publish.

### 1. The pipeline you get to delete

Directly under that heading, above the paragraph beginning "Before this, if your operational data lived in DynamoDB."

**Caption:** The synchronization pipeline you no longer have to run, and the five things it was costing you.

### 2. The decision that prices everything

Directly under that heading, above the paragraph beginning "Here is the part that did not make anyone's headline."

**Caption:** The vector index partition key sets your query surface, your latency, and your bill at the same time.

This is the one people will screenshot, so give it a moment of white space above and below.

### 3. Reading the four options by pricing shape

Directly under that heading, above the paragraph beginning "Once you start reading these stores by pricing shape."

**Caption:** Four stores, read by pricing shape rather than by latency. The shape tells you what each was built to reward.

### 4. How I would choose

Directly under that heading, above the paragraph beginning "The capability questions come first."

**Caption:** Capability questions first, convenience last. A missing capability is expensive to discover in week six.

---

## Alt text

Every image already has full alt text written into the markdown, inside the square brackets. Copy that text into Medium's alt field rather than leaving it empty. Two reasons: screen readers, and Medium indexes it.

To get to the field: click the image, then click the small **ALT** button that appears.

---

## The scripts

Repo: **https://github.com/sirik11/dynamodb-vector-search**

Upload these four files to it if you have not already. Repo page, click "uploading an existing file", drag them in, click Commit changes.

- `README.md`
- `cost_model_short.py`
- `cost_model.py`
- `bench_vector_search.py`

The article does not depend on the repo being populated to make sense. The 50-line cost model is printed in full inside the **Run the numbers yourself** section, so a reader can copy it off the page and run it without leaving Medium. The repo link is there for the fuller version and the latency benchmark.

In Medium, make a code block by typing three backticks on an empty line and pressing enter, then paste the code inside. Do not use the inline-code button in the toolbar, which is for single words and will mangle 50 lines.

## Publishing order

1. Paste the full markdown into a new Medium draft
2. Fix the heading levels, since Medium sometimes flattens `##` to plain text on paste
3. Drop in the five images at the positions above, deleting the alt-text placeholder line each time
4. Add the captions
5. Fill the ALT field on each of the four figures
6. Highlight the pull quote and press the quote button so it renders as a block quote
7. Add tags: AWS, DynamoDB, Data Engineering, Vector Database, RAG
8. Set the subtitle in the preview dialog and confirm the cover is the preview image
9. Submit to the NMD publication
10. Post to LinkedIn with `cover-social-1200x630.png`, repo link in a reply rather than in the body

**Pull quote for step 6:**

> The partition key does not just decide what you are allowed to ask. Because search is metered on bytes processed, it is also the single largest lever on your search bill.
