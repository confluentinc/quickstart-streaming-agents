# Fabric Data Agent Setup (Lab 4 + Tableflow)

Goal: ask the three demo questions in natural language against the Iceberg tables Tableflow writes to ADLS Gen2 and Fabric reads through OneLake shortcuts.

> **Tested 2026-11-12 to 2026-11-14** in a live tenant (F2 `ignitedemo`). All three questions answered correctly in the Test data agent pane, after adding the description and routing block below. The full setup history is in [DEMO-SETUP-RECORD.md](DEMO-SETUP-RECORD.md).

## Capacity status

- The **Fabric Trial** capacity cannot create data agents. Fabric returns "An admin needs to change the SKU type for your organization's Fabric capacity."
- A paid **F2 or higher** capacity is required. Creating one first failed with `RegionalQuota: 0` in East US 2. A support request raised the quota, and F2 `ignitedemo` was created.
- Cost: F2 bills hourly while running. Pause it from the Azure portal when idle.

## Prerequisites

- Tableflow running for `claims`, `claims_anomalies_by_city`, `claims_reviewed` (Iceberg) via `terraform/lab4-tableflow-fabric`. Apply it as an Entra user with subscription Owner (not a guest account). The root creates a Tableflow-scoped API key; Kafka and Cloud keys are rejected, and `data_retention_ms` is unsupported.
- The identity used for the OneLake shortcut has **Storage Blob Data Reader** on the storage account. Owner is not enough.
- Fabric capacity (paid F2 or higher, or trial) in the **same Azure region** as the storage account (`terraform output azure_region`).
- Data agent and Copilot tenant settings enabled by a Fabric admin. Confirm in the Fabric admin portal.
- A lakehouse with one **table shortcut** per Tableflow topic, named `claims`, `claims_anomalies_by_city`, `claims_reviewed` (shortcut steps are in the Lab 4 walkthrough, section 5).

## Known limitation: `$$` columns

Tableflow adds Kafka metadata columns (`$$topic`, `$$partition`, `$$offset`, `$$timestamp`, `$$headers`, `$$raw-key`, `$$raw-value`). The Fabric **SQL analytics endpoint** fails if a query selects them, which includes `SELECT *`. Spark notebooks work. A metadata-column fix was announced in [#tableflow](https://confluent.enterprise.slack.com/archives/C06QKCWMEQH/p1790196700931959) in September.

**Tested 2026-11-10 (ADLS Gen2 shortcut, Iceberg):** the fix has not taken effect here. `SELECT TOP 5 * FROM dbo.claims` and `SELECT TOP 5 claim_id, [$$offset] FROM dbo.claims` both fail with `Msg 24843: There are missing column segments in the column which was specified as 'not null'`. Queries that name business columns only work (`COUNT(*)` returned 33,984, matching the topic).

Mitigation: the instructions below forbid `SELECT *`. If the agent still touches `$$` columns, create SQL views in the lakehouse that list business columns only and point the agent at the views. Do not show the table preview grid or `SELECT *` on camera.

Use **Iceberg only**. Tableflow Delta tables cannot be queried through the SQL endpoint (column mapping by ID).

## Create the agent

1. In the Fabric workspace: **New item > Data agent**. Name it `fema-claims-agent`.
2. **Add data source > Lakehouse** and pick the lakehouse. Select only these tables: `claims`, `claims_anomalies_by_city`, `claims_reviewed`. Leave everything else unselected.
3. Paste the **Agent instructions** and **Data source instructions** below.
4. Add the **example queries** below to the lakehouse data source.
5. Ask each question in the test pane. Fix instructions or examples until all three answer correctly, then publish.

## Agent instructions

```text
You answer questions about FEMA disaster-assistance claims processed by a real-time fraud detection pipeline.
Answer in plain language, lead with the numbers, and include dollar totals formatted with commas and a $ sign.
Use only the lakehouse tables provided. If the data cannot answer a question, say so.
A "verdict" is the AI claim reviewer's decision. Verdicts that count as denied are DENY_INELIGIBLE and DENY_FRAUD.
```

## Data source description

```text
FEMA disaster-assistance claims after Hurricane Helene, in three tables: claims (every raw claim, about 34K rows), claims_anomalies_by_city (6-hour windows where a city's claim dollars spiked above forecast), and claims_reviewed (the AI fraud reviewer's verdict, summary and issues found for the claims inside those windows). Use this source for any question about claim counts, dollar totals, verdicts, denial reasons or city spikes.
```

## Data source instructions

Prepend this routing block. Without it the agent searched `claim_narrative` for issues and tried to compute spikes from `claims`.

```text
Routing:
- Verdicts or denied claims: use claims_reviewed.
- Common issues in denied claims: use issues_found from claims_reviewed where verdict IN ('DENY_INELIGIBLE','DENY_FRAUD'). Do not use claim_narrative or raw_response.
- City spikes: use claims_anomalies_by_city (spike = total_claim_amount - expected_claim_amount). Do not compute spikes from claims.
- Denied dollars by city: join claims_reviewed to claims on claim_id.
- Never select claim_narrative, raw_response or any $$ column.
```

Then the table notes and rules:

```text
Tables:
- claims: every raw claim. One row per claim_id. Columns: claim_id, applicant_name, city, claim_amount, damage_assessed, insurance_amount, claim_narrative, claim_timestamp, and others.
- claims_anomalies_by_city: 6-hour windows where a city's total claim dollars spiked above the expected range. Columns: city, window_time, claim_count, total_claim_amount, avg_claim_amount, total_damage_assessed, expected_claim_amount, upper_bound, lower_bound, is_anomaly. Every row is an anomaly.
- claims_reviewed: the AI reviewer's output for claims inside anomaly windows. One row per claim_id. Columns: claim_id, verdict, summary, issues_found, policy_basis, applicant_name, claim_amount, damage_assessed, insurance_amount, is_primary_residence, assessment_source, previous_claims_count. It has no city column. Join to claims on claim_id to get city.

Rules:
- Never use SELECT *. Always list the columns you need. Never select any column whose name starts with $$ (Kafka metadata columns that this endpoint cannot read).
- claim_amount, damage_assessed and insurance_amount are stored as STRING in claims and claims_reviewed. CAST them to FLOAT (T-SQL has no DOUBLE type) before SUM, AVG or comparisons.
- verdict values: APPROVE, APPROVE_PARTIAL, REQUEST_DOCS, DENY_INELIGIBLE, DENY_FRAUD. "Denied" means verdict IN ('DENY_INELIGIBLE','DENY_FRAUD').
- issues_found is free text. For questions about common issues, select issues_found for the matching rows (limit 100), then group and summarize the recurring themes yourself.
- Spike size for a window = total_claim_amount - expected_claim_amount.
```

## Example queries

**Q1: How many claims got each verdict, and what is the dollar total per verdict?**

```sql
SELECT
  verdict,
  COUNT(*) AS claim_count,
  SUM(CAST(claim_amount AS FLOAT)) AS total_claim_amount
FROM claims_reviewed
GROUP BY verdict
ORDER BY claim_count DESC;
```

**Q2: `What are the most common issues in denied claims?`**

```sql
SELECT TOP 100
  claim_id,
  verdict,
  issues_found
FROM claims_reviewed
WHERE verdict IN ('DENY_INELIGIBLE', 'DENY_FRAUD')
  AND issues_found IS NOT NULL;
```

The agent then summarizes the themes from the returned text (for example non-primary residence, insurance duplication, self-assessment).

**Q3: Which cities had the biggest spike in claim dollars, and how much of that (count and $) was flagged for denial?**

```sql
WITH spikes AS (
  SELECT
    city,
    MAX(total_claim_amount - expected_claim_amount) AS biggest_spike_amount,
    SUM(total_claim_amount) AS anomaly_window_total
  FROM claims_anomalies_by_city
  GROUP BY city
),
denied AS (
  SELECT
    c.city,
    COUNT(*) AS denied_claim_count,
    SUM(CAST(r.claim_amount AS FLOAT)) AS denied_claim_amount
  FROM claims_reviewed r
  JOIN claims c ON c.claim_id = r.claim_id
  WHERE r.verdict IN ('DENY_INELIGIBLE', 'DENY_FRAUD')
  GROUP BY c.city
)
SELECT TOP 10
  s.city,
  s.biggest_spike_amount,
  s.anomaly_window_total,
  COALESCE(d.denied_claim_count, 0) AS denied_claim_count,
  COALESCE(d.denied_claim_amount, 0) AS denied_claim_amount
FROM spikes s
LEFT JOIN denied d ON d.city = s.city
ORDER BY s.biggest_spike_amount DESC;
```

## Checks before recording

- Q1 totals equal `SELECT verdict, COUNT(*) FROM claims_reviewed GROUP BY verdict` run in the Flink UI.
- The agent does not select `$$` columns. If it fails with a metadata-column error, use views.
- Q3: `claims_reviewed` only holds claims from anomaly windows, so denied counts are small. That matches the story.
- Run the three questions twice. Fabric data agent answers can vary between runs. Record a take where all three come out clean.
