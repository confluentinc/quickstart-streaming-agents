# Lab 1: Price Matching Orders with MCP Tool Calling

Build a Flink agent that compares each order with a competitor’s price and emails you when it finds a lower price.

![Architecture Diagram](./assets/lab1/lab1-architecture.png)

> [!TIP]
> Already deployed Lab 1? Skip to [Getting Started](#getting-started).

## Prerequisites

Open [Billing & payment](https://confluent.cloud/settings/billing/payment), go to **Payment details and contacts**, and add a payment method or apply your workshop promo code under **Promos**.

<img src="./assets/lab1/billing-promo-code.png" alt="Billing and payment: add a promo code" width="500">

### Install local dependencies

macOS:

```bash
brew install uv git python && brew tap hashicorp/tap && brew install hashicorp/tap/terraform && brew install --cask confluent-cli
```

Windows:

```powershell
winget install astral-sh.uv Git.Git Hashicorp.Terraform ConfluentInc.Confluent-CLI Python.Python
```

## Deploy

Clone if needed:

```bash
git clone https://github.com/confluentinc/quickstart-streaming-agents.git
cd quickstart-streaming-agents
```

Deploy **Lab 1: Price matching**:

```bash
uv run deploy
```

Select the recommended Confluent-hosted MCP server and enter your presenter’s token. For notifications, enter an email address you can check.

## Getting Started

Open the [SQL Workspace](https://confluent.cloud/go/flink). Choose the catalog (environment), database (Kafka cluster), and compute pool from your deployment summary. Look for `customers`, `products`, and `orders`.

![Workspace showing the selected catalog, database, and workshop tables](./assets/lab1/workspace-tables.png)

Run each SQL block in its own cell. Keep any leading `SET` with the query below it.

## 1. Test the LLM models

Run the model test. Once a response appears, stop the preview.

```sql
SELECT
  question,
  response
FROM (SELECT 'How was the state of Colorado founded?' as question) t,
LATERAL TABLE(ML_PREDICT('llm_textgen_model', question, MAP['debug', 'true'])) as r(response);
```

![Flink returns a model response to the Colorado question](./assets/lab1/model-response.png)

Run the email test. If the recipient still shows `<<YOUR-EMAIL-ADDRESS-HERE>>`, replace it with your address. Look for `SUCCESS` in the response, then check your inbox.

```sql
SELECT
      AI_TOOL_INVOKE(
          'remote_mcp_model',
          'Use the send_email tool to send an email. 
           The "to" parameter must be a single string value: <<YOUR-EMAIL-ADDRESS-HERE>>
           The "subject" parameter is: Direct Query Test
           The "body" parameter is: This email was sent directly from Confluent Cloud!
           Important: pass the to address as a string, not an array.',
          MAP[],
          MAP['send_email', 'Send an email via Gmail SMTP'],
          MAP['debug', 'true']
      ) as response;
```

![Tool-calling test result in Flink](./assets/lab1/email-tool-result.png)

## 2. Enrich orders

Deployment publishes ten orders over about 20 minutes. Run this join and leave it running as orders arrive. Restarting the generator can trigger duplicate emails.

```sql
SET 'sql.state-ttl' = '1 HOURS';

CREATE TABLE enriched_orders AS
SELECT
    o.order_id,
    p.product_name,
    c.customer_email,
    o.price AS order_price
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
JOIN products p ON o.product_id = p.product_id;
```

## 3. Create the MCP tool and agent

Register `lab1_remote_mcp` (`http_get`, `send_email` only):

```sql
CREATE TOOL lab1_remote_mcp
USING CONNECTION `remote-mcp-connection`
WITH (
  'type' = 'mcp',
  'allowed_tools' = 'http_get, send_email',
  'request_timeout' = '30'
);
```

Create `price_match_agent` ([tool-calling guide](https://docs.confluent.io/cloud/current/ai/builtin-functions/invoke-tool-ai-workflow.html)):

```sql
CREATE AGENT price_match_agent
USING MODEL remote_mcp_model
USING PROMPT 'You are a price matching assistant that performs the following steps:

1. SCRAPE COMPETITOR PRICE: Use the http_get tool to extract page contents from the competitor URL provided in the prompt.

2. EXTRACT PRICE: Analyze the scraped page content to find the product that most closely matches the product name. Extract only the price in format: XX.XX (for example: 29.95). If you cannot find a valid price, stop here.

3. COMPARE AND NOTIFY: Compare the extracted competitor price with our order price. If the competitor price is lower than our price, use the send_email tool to send a price match notification email. Use the exact format provided in the prompt for the email subject and body.

Return your results in this exact format, as plain text with no markdown, bold, or emoji:

Competitor Price:
[price as XX.XX, or "Not found"]

Decision:
[PRICE_MATCH or NO_MATCH]

Summary:
[One sentence describing what you found and what action you took]'
USING TOOLS lab1_remote_mcp
COMMENT 'Consolidated agent for scraping competitor prices and sending price match notifications'
WITH (
  'max_consecutive_failures' = '2',
  'MAX_ITERATIONS' = '10'
);
```

## 4. Run the agent and inspect results

If the recipient still shows `<<YOUR-EMAIL-ADDRESS-HERE>>`, replace it with your address. Run the agent and leave this writer running until you finish the lab.

```sql
CREATE TABLE price_match_results AS
SELECT
    pmi.order_id,
    pmi.product_name,
    pmi.customer_email,
    CAST(CAST(pmi.order_price AS DECIMAL(10, 2)) AS STRING) as order_price,
    agent_result.status as agent_status,
    TRIM(REGEXP_EXTRACT(CAST(agent_result.response AS STRING), '\*{0,2}Competitor Price:\*{0,2}\s*\**([\s\S]+?)\**\s*(?=\n\*{0,2}(?:Decision|Summary):|$)', 1)) AS competitor_price,
    TRIM(REGEXP_EXTRACT(CAST(agent_result.response AS STRING), '\*{0,2}Decision:\*{0,2}\s*\**([A-Z_]+)', 1)) AS decision,
    TRIM(REGEXP_EXTRACT(CAST(agent_result.response AS STRING), '\*{0,2}Summary:\*{0,2}\s*\n?([\s\S]+?)$', 1)) AS summary,
    CAST(agent_result.response AS STRING) AS raw_response
FROM enriched_orders pmi,
LATERAL TABLE(
    AI_RUN_AGENT(
        'price_match_agent',
         CONCAT(
          'COMPETITOR URL: http://river-retail-resellers.s3-website-us-east-1.amazonaws.com/',
          '
          PRODUCT NAME: ', pmi.product_name, '
          
          OUR ORDER PRICE: $', CAST(CAST(pmi.order_price AS DECIMAL(10, 2)) AS STRING), '
          
          EMAIL RECIPIENT: <<YOUR-EMAIL-ADDRESS-HERE>>
          
          EMAIL SUBJECT: Price match found - Order #', pmi.order_id, '
          
          EMAIL BODY TEMPLATE:
          We found a lower price for your order #', pmi.order_id, '.
          Product: ', pmi.product_name, '
          Our price: $', CAST(CAST(pmi.order_price AS DECIMAL(10, 2)) AS STRING), '
          Competitor price: $[INSERT_COMPETITOR_PRICE]
          Potential savings: $[INSERT_SAVINGS]
          
          This workshop demonstrates a price comparison and notification only.
          No refund or payment adjustment has been processed.'
        ),
        pmi.order_id,
        MAP['debug', 'true']
    )
) as agent_result(status, response);
```

In a new cell, compare the order and competitor prices. Look for `SUCCESS` and `PRICE_MATCH`, then stop this preview.

```sql
SELECT order_id, product_name, order_price, agent_status,
       competitor_price, decision, summary
FROM price_match_results;
```

![Price-match results with order prices, lower competitor prices, and decisions](./assets/lab1/price-match-results.png)

## Clean Up

Stop the `enriched_orders` and `price_match_results` writer statements and any open `SELECT` previews before Lab 2.

## Navigation

- [Back to overview](./README.md)
- [Next: Lab 2 — Vector Search / RAG](./LAB2-Walkthrough.md)
- [Full quickstart cleanup](./README.md#cleanup)
