# Lab 3: Agentic Fleet Management Using Confluent Intelligence

Detect a spike in ride requests, find a local event that could explain it, and dispatch boats to the pickup zone.

![Architecture Diagram](./assets/lab3/lab3-architecture.png)

> [!TIP]
> Already deployed Lab 3? Skip to [Open the Flink SQL Workspace](#open-the-flink-sql-workspace).

## Prerequisites

Install the [local dependencies](./LAB1-Walkthrough.md#install-local-dependencies) if this is your first lab.

## Deploy Lab 3

Clone the repository if needed:

```bash
git clone https://github.com/confluentinc/quickstart-streaming-agents.git
cd quickstart-streaming-agents
```

Get your presenter's remote MCP token, then deploy and select **Lab3**:

```bash
uv run deploy
```

Deployment loads a day of ride requests. Replaying the data while the agent is running can dispatch boats twice.

## Open the Flink SQL Workspace

Open the [SQL Workspace](https://confluent.cloud/go/flink) and choose the catalog (environment), database (Kafka cluster), and compute pool from your deployment summary. Run each SQL block in its own cell.

```sql
SHOW TABLES;
```

```sql
SHOW MODELS;
```

Confirm `ride_requests`, `documents_vectordb_lab3`, `llm_textgen_model`, `llm_embedding_model`, and `remote_mcp_model` exist.

Keep `SET 'sql.local-time-zone' = 'America/Chicago';` in the **same cell** as its query.

## Run the pipeline in SQL

### 1. Detect surges with `ML_DETECT_ANOMALIES`

Run the preview, click `anomaly_result` in the results to view the chart, then **stop the preview**:

```sql
SET 'sql.local-time-zone' = 'America/Chicago';

WITH windowed_traffic AS (
    SELECT
        window_start,
        window_end,
        window_time,
        pickup_zone,
        COUNT(*) AS request_count,
        SUM(number_of_passengers) AS total_passengers,
        SUM(CAST(price AS DECIMAL(10, 2))) AS total_revenue
    FROM TABLE(
        TUMBLE(TABLE ride_requests, DESCRIPTOR(request_ts), INTERVAL '5' MINUTE)
    )
    GROUP BY window_start, window_end, window_time, pickup_zone
)
SELECT
    pickup_zone,
    window_time,
    request_count,
    total_passengers,
    total_revenue,
    ML_DETECT_ANOMALIES(
        CAST(request_count AS DOUBLE),
        window_time,
        JSON_OBJECT(
            'minTrainingSize' VALUE 286,
            'maxTrainingSize' VALUE 7000,
            'confidencePercentage' VALUE 99.9,
            'enableStl' VALUE FALSE
        )
    ) OVER (
        PARTITION BY pickup_zone
        ORDER BY window_time
        RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS anomaly_result
FROM windowed_traffic;
```

![Anomaly Graph](./assets/lab3/lab3-anomaly-graph1.png)

![Anomaly Spike](./assets/lab3/lab3-anomaly-graph2.png)

Start `anomalies_per_zone` (**keep running**):

```sql
SET 'sql.local-time-zone' = 'America/Chicago';

CREATE TABLE anomalies_per_zone AS
WITH windowed_traffic AS (
    SELECT
        window_start,
        window_end,
        window_time,
        pickup_zone,
        COUNT(*) AS request_count,
        SUM(number_of_passengers) AS total_passengers,
        SUM(CAST(price AS DECIMAL(10, 2))) AS total_revenue
    FROM TABLE(
        TUMBLE(TABLE ride_requests, DESCRIPTOR(request_ts), INTERVAL '5' MINUTE)
    )
    GROUP BY window_start, window_end, window_time, pickup_zone
),
anomaly_detection AS (
    SELECT
        pickup_zone,
        window_time,
        request_count,
        total_passengers,
        total_revenue,
        ML_DETECT_ANOMALIES(
            CAST(request_count AS DOUBLE),
            window_time,
            JSON_OBJECT(
                'minTrainingSize' VALUE 286,
                'maxTrainingSize' VALUE 7000,
                'confidencePercentage' VALUE 99.9,
                'enableStl' VALUE FALSE
            )
        ) OVER (
            PARTITION BY pickup_zone
            ORDER BY window_time
            RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS anomaly_result
    FROM windowed_traffic
)
SELECT
    pickup_zone,
    window_time,
    request_count,
    total_passengers,
    total_revenue,
    CAST(ROUND(anomaly_result.forecast_value) AS BIGINT) AS expected_requests,
    anomaly_result.upper_bound AS upper_bound,
    anomaly_result.lower_bound AS lower_bound,
    anomaly_result.is_anomaly AS is_surge
FROM anomaly_detection
WHERE anomaly_result.is_anomaly = true
  AND request_count > anomaly_result.upper_bound;
```

Preview `anomalies_per_zone` (expect `French Quarter`), then **stop the `SELECT` preview**:

```sql
SET 'sql.local-time-zone' = 'America/Chicago';

SELECT * FROM anomalies_per_zone
```

![French Quarter demand surge in the live anomaly table](./assets/lab3/demand-surge.png)

### 2. Enrich surges with vector search and RAG

Start `anomalies_enriched` (**keep running**):

```sql
SET 'sql.local-time-zone' = 'America/Chicago';

CREATE TABLE anomalies_enriched
WITH ('changelog.mode' = 'append') AS
WITH surge_queries AS (
    SELECT
        pickup_zone, window_time, request_count, expected_requests,
        CONCAT(
            'Transportation demand surge in ', pickup_zone,
            ' on ', DATE_FORMAT(window_time, 'yyyy-MM-dd h:mm a'),
            ' America/Chicago. Expected: ', CAST(expected_requests AS STRING),
            ', actual: ', CAST(request_count AS STRING), ' (increase: ',
            COALESCE(CAST(ROUND(
                (CAST(request_count AS DOUBLE) - expected_requests)
                / NULLIF(CAST(expected_requests AS DOUBLE), 0.0) * 100.0,
                1
            ) AS STRING), 'unknown'), '%). Find events active between ',
            DATE_FORMAT(window_time - INTERVAL '1' HOUR, 'yyyy-MM-dd h:mm a'),
            ' and ', DATE_FORMAT(window_time + INTERVAL '1' HOUR, 'yyyy-MM-dd h:mm a'),
            ' America/Chicago that could explain demand in ', pickup_zone, '.'
        ) AS query
    FROM anomalies_per_zone
    WHERE is_surge = TRUE
), embedded_surges AS (
    SELECT sq.*, emb.embedding
    FROM surge_queries AS sq,
    LATERAL TABLE(ML_PREDICT('llm_embedding_model', sq.query)) AS emb
), retrieved_events AS (
    SELECT
        es.pickup_zone, es.window_time, es.request_count, es.expected_requests,
        es.query,
        vs.search_results[1].document_id AS top_document_1,
        vs.search_results[1].chunk AS top_chunk_1,
        vs.search_results[1].score AS top_score_1,
        vs.search_results[2].document_id AS top_document_2,
        vs.search_results[2].chunk AS top_chunk_2,
        vs.search_results[2].score AS top_score_2,
        vs.search_results[3].document_id AS top_document_3,
        vs.search_results[3].chunk AS top_chunk_3,
        vs.search_results[3].score AS top_score_3
    FROM embedded_surges AS es,
    LATERAL TABLE(VECTOR_SEARCH_AGG(
        documents_vectordb_lab3, DESCRIPTOR(embedding), es.embedding, 3
    )) AS vs
)
SELECT
    re.pickup_zone, re.window_time, re.request_count, re.expected_requests,
    TRIM(llm.response) AS anomaly_reason,
    re.top_chunk_1, re.top_chunk_2, re.top_chunk_3
FROM retrieved_events AS re,
LATERAL TABLE(ML_PREDICT(
    'llm_textgen_model',
    CONCAT(
        'Explain this demand surge in 1-2 sentences for a boat dispatcher. ',
        'All query times are local America/Chicago time. Cite an event by name, ',
        'attendance and time only if its documented hours overlap the surge. ',
        'Otherwise state that the cause is uncertain and summarize the zone, ',
        'time and counts. Do not invent an event or require a known cause to dispatch.\n\n',
        'SURGE: ', re.query, '\n\n',
        'SOURCE 1: ', re.top_document_1, ' (score ', CAST(re.top_score_1 AS STRING), ')\n',
        re.top_chunk_1, '\n\n',
        'SOURCE 2: ', re.top_document_2, ' (score ', CAST(re.top_score_2 AS STRING), ')\n',
        re.top_chunk_2, '\n\n',
        'SOURCE 3: ', re.top_document_3, ' (score ', CAST(re.top_score_3 AS STRING), ')\n',
        re.top_chunk_3
    )
)) AS llm;
```

Preview `anomalies_enriched` for surge causes, then **stop the `SELECT` preview**:

```sql
SELECT pickup_zone, request_count, expected_requests, anomaly_reason,
       top_chunk_1, top_chunk_2, top_chunk_3
FROM anomalies_enriched;
```

![French Quarter demand spike alongside the retrieved event context](./assets/lab3/surge-context.png)

### 3. Create the MCP tool and dispatch agent

Create `lab3_remote_mcp`:

```sql
CREATE TOOL lab3_remote_mcp
USING CONNECTION `remote-mcp-connection`
WITH (
  'type' = 'mcp',
  'allowed_tools' = 'http_get, http_post',
  'request_timeout' = '30'
);
```

Create `boat_dispatch_agent`:

```sql
CREATE AGENT `boat_dispatch_agent`
USING MODEL `remote_mcp_model`
USING PROMPT 'You are an intelligent boat dispatch coordinator for a riverboat ride-sharing service.

Your workflow:
1. ANALYZE the surge information provided (zone, time, request count). Use the anomaly reason as background context if available, but do not rely on it to proceed.
2. REVIEW the available vessels list by using the http_get tool to fetch "https://p8jrtzaj78.execute-api.us-east-1.amazonaws.com/prod/api/vessel_catalog"
3. SELECT appropriate boats to dispatch based on:
   - Proximity to the target zone
   - Boat capacity
   - Current availability
   - Surge magnitude (dispatch up to 8 boats for large surges)
4. CREATE a JSON dispatch request with this exact structure:
   {
     "action": "dispatch_boats",
     "zone": "<target_zone>",
     "boats": [
       {
         "vessel_id": "<vessel_id>",
         "new_zone": "<target_zone>",
         "new_availability": "available"
       }
     ]
   }
5. USE the http_post tool to POST the dispatch request to:
   URL: https://p8jrtzaj78.execute-api.us-east-1.amazonaws.com/prod/api/dispatch
   Body: <your generated JSON>

6. FORMAT your final response as plain text with the following sections. Do not add Markdown fences, bold headings, or separators:

Dispatch Summary:
Due to the surge in demand in [zone] as a result of [event], we dispatched [n] additional boats from [list of zones].

Dispatch JSON:
{your dispatch JSON here}

API Response:
{the response from the API call}

CRITICAL INSTRUCTIONS:
- Dispatch boats from nearby zones first
- Dispatch more boats with larger capacities for big surges (up to 8 boats)
- Your response MUST contain the three labeled sections
- The dispatch JSON must be valid and contain only the structure shown above
- Always execute the POST request and include the API response
- Do NOT include any other explanatory text outside these three sections
- The anomaly reason describes the likely cause of the surge but may be uncertain or generic — it is context only, NOT a required input. If it is vague or unclear, proceed with dispatching using the zone and request count alone.
- NEVER ask for clarification. You always have enough information to dispatch: the zone name and surge magnitude are always present. Act immediately.'
USING TOOLS `lab3_remote_mcp`
WITH (
  'max_iterations' = '10'
);
```

### 4. Invoke the agent with `AI_RUN_AGENT`

Start `completed_actions` (**keep running**):

```sql
SET 'sql.local-time-zone' = 'America/Chicago';

CREATE TABLE completed_actions (
    PRIMARY KEY (pickup_zone) NOT ENFORCED
)
WITH ('changelog.mode' = 'append')
AS SELECT
    pickup_zone,
    window_time,
    request_count,
    anomaly_reason,
    TRIM(REGEXP_EXTRACT(CAST(response AS STRING), '(?s)Dispatch Summary:\*{0,2}\s*(.*?)(?=\s*(?:---\s*)?\*{0,2}Dispatch JSON:)', 1)) AS dispatch_summary,
    REGEXP_EXTRACT(CAST(response AS STRING), '(?s)Dispatch JSON:\*{0,2}\s*(?:```(?:json)?\s*)?(\{.*\})(?=\s*(?:```)?\s*(?:---\s*)?\*{0,2}API Response:)', 1) AS dispatch_json,
    REGEXP_EXTRACT(CAST(response AS STRING), '(?s)API Response:\*{0,2}\s*(?:```(?:json)?\s*)?(\{.*\})', 1) AS api_response,
    CAST(response AS STRING) AS raw_response
FROM anomalies_enriched,
LATERAL TABLE(AI_RUN_AGENT(
    `boat_dispatch_agent`,
    JSON_OBJECT(
        'zone' VALUE pickup_zone,
        'surge_time' VALUE CONCAT(
            DATE_FORMAT(window_time, 'yyyy-MM-dd h:mm a'), ' America/Chicago'
        ),
        'request_count' VALUE request_count,
        'expected_requests' VALUE expected_requests,
        'anomaly_reason' VALUE anomaly_reason
    ),
    `pickup_zone`
));
```

Preview `completed_actions` (expect `"status":"SUCCESS"` in `api_response`), then **stop the `SELECT` preview**:

```sql
SELECT pickup_zone, dispatch_summary, dispatch_json, api_response,
       dispatch_json IS JSON OBJECT AS valid_dispatch_json,
       api_response IS JSON OBJECT AS valid_api_json
FROM completed_actions;
```

![Successful French Quarter dispatch in the agent result](./assets/lab3/dispatch-result.png)

## Clean Up

**Stop** all open `SELECT` previews and the three writer statements (`completed_actions`, `anomalies_enriched`, `anomalies_per_zone`) before Lab 4.

## Navigation

- [Back to overview](./README.md)
- [Previous: Lab 2 — Vector Search / RAG](./LAB2-Walkthrough.md)
- [Next: Lab 4 — Screen Disaster Claims](./LAB4-Walkthrough.md)
- [Full quickstart cleanup](./README.md#cleanup)
