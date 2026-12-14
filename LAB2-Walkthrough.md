# Lab 2: Vector Search / RAG

Ask questions against Confluent Flink documentation. Flink embeds each question, retrieves matching passages from MongoDB Atlas, and generates an answer.

<img src="./assets/lab2/00_lab2_architecture.png" alt="Lab2 Architecture Diagram"/>

> [!TIP]
> Already deployed Lab 2? Skip to [Use the RAG Pipeline](#use-the-rag-pipeline).

## Prerequisites

Install the [local dependencies](./LAB1-Walkthrough.md#install-local-dependencies) if this is your first lab.

## Deploy Lab 2

Clone the repository if needed, then deploy and select **Lab 2**:

```bash
git clone https://github.com/confluentinc/quickstart-streaming-agents.git
cd quickstart-streaming-agents
uv run deploy
```

## Use the RAG Pipeline

### 1. Open workspace and check writers

Open the [SQL Workspace](https://confluent.cloud/go/flink) and select the catalog (environment), database (Kafka cluster), and compute pool from your deployment summary. Confirm these three writer statements are `RUNNING`:

- `queries-embed-insert-into`
- `search-results-create-table`
- `search-results-response-create-table`

### 2. Publish a question

Run the publish command from your terminal:

```bash
uv run publish_queries "How do window functions work in Flink SQL?"
```

### 3. Inspect retrieved evidence

Run this query in a new SQL cell. It filters for the question you just published.

```sql
SELECT query, document_id_1, chunk_1, score_1
FROM search_results
WHERE query = 'How do window functions work in Flink SQL?';
```

![Matching document, retrieved passage, and similarity score for the published question](./assets/lab2/retrieved-passage.png)

Check the top match’s passage and similarity score, then stop this preview.

### 4. Read the answer

Run this query in a new SQL cell to inspect the generated answer:

```sql
SELECT query, response
FROM search_results_response
WHERE query = 'How do window functions work in Flink SQL?';
```

![Generated answer for the same window-functions question](./assets/lab2/generated-answer.png)

Compare the answer with the passage you just read. Stop the preview when finished.

## Clean Up

When you finish asking questions, stop the three Lab 2 writer statements to free the compute pool for Lab 3.


## Navigation

- [Back to overview](./README.md)
- [Previous: Lab 1 — Tool Calling](./LAB1-Walkthrough.md)
- [Next: Lab 3 — Agentic Fleet Management](./LAB3-Walkthrough.md)
- [Full quickstart cleanup](./README.md#cleanup)
