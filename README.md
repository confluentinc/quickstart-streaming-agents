# Streaming Agents on Confluent Cloud Quickstart

[![Sign up for Confluent Cloud](https://img.shields.io/badge/Sign%20up%20for%20Confluent%20Cloud-007BFF?style=for-the-badge&logo=apachekafka&logoColor=white)](https://www.confluent.io/get-started/?utm_campaign=tm.pmm_cd.q4fy25-quickstart-streaming-agents&utm_source=github&utm_medium=demo)

<div align="center">
  <a href="https://www.youtube.com/watch?v=3fWMD3qqBR8">
    <img src="https://img.youtube.com/vi/3fWMD3qqBR8/maxresdefault.jpg" alt="Watch Demo Video" style="width:100%;max-width:800px;">
  </a>
</div>

Build real-time AI agents with [Confluent Cloud Streaming Agents](https://docs.confluent.io/cloud/current/ai/streaming-agents/overview.html) across four hands-on labs.

## Prerequisites

- A Confluent Cloud account (use the sign-up badge above)
- **[Confluent CLI](https://docs.confluent.io/confluent-cli/current/overview.html)** (logged in)
- **[Git](https://github.com/git/git)**
- **[Terraform](https://github.com/hashicorp/terraform)**
- **[uv](https://github.com/astral-sh/uv)**
- **Python**

<details>
<summary>Install commands (macOS / Windows)</summary>
**macOS:**

```bash
brew install uv git python && brew tap hashicorp/tap && brew install hashicorp/tap/terraform && brew install --cask confluent-cli
```

**Windows:**

```powershell
winget install astral-sh.uv Git.Git Hashicorp.Terraform ConfluentInc.Confluent-CLI Python.Python
```

</details>

## Quick Start

1. Clone the repository and enter the directory:

   ```bash
   git clone https://github.com/confluentinc/quickstart-streaming-agents.git
   cd quickstart-streaming-agents
   ```

2. Deploy and choose a lab:

   ```bash
   uv run deploy
   ```

Workshop hosts: see [Workshop Mode Setup](./assets/pre-setup/Workshop-Mode-Setup.md) for API key auto-generation and workshop tips.

## Labs

<table>
<tr>
<th width="25%">Lab</th>
<th width="75%">Description</th>
</tr>
<tr>
<td><a href="./LAB1-Walkthrough.md"><strong>Lab 1: Price Matching Orders with MCP Tool Calling</strong></a></td>
<td>A Flink agent compares each order with a competitor's price and emails you when it finds a lower price.<br><br><img src="./assets/lab1/lab1-architecture.png" alt="Lab 1 architecture diagram"></td>
</tr>
<tr>
<td><a href="./LAB2-Walkthrough.md"><strong>Lab 2: Vector Search / RAG</strong></a></td>
<td>Retrieval augmented generation over included Flink documentation chunks.<br><br><img src="./assets/lab2/00_lab2_architecture.png" alt="Lab 2 architecture diagram"></td>
</tr>
<tr>
<td><a href="./LAB3-Walkthrough.md"><strong>Lab 3: Agentic Fleet Management Using Confluent Intelligence</strong></a></td>
<td>Detect a ride-request surge with <a href="https://docs.confluent.io/cloud/current/ai/builtin-functions/detect-anomalies.html">anomaly detection</a>, explain it with vector search, and an agent dispatches boats via MCP tools.<br><br><img src="./assets/lab3/lab3-architecture.png" alt="Lab 3 architecture diagram"></td>
</tr>
<tr>
<td><a href="./LAB4-Walkthrough.md"><strong>Lab 4: Screen Disaster Claims Using Confluent Intelligence</strong></a></td>
<td>Detect a claims spike by city, retrieve FEMA policy context with vector search, and an agent screens each claim.<br><br><img src="./assets/lab4/lab4-architecture.png" alt="Lab 4 architecture diagram"></td>
</tr>
</table>


## Cleanup

Destroy all deployed resources when you are done:

```bash
uv run destroy
```

## Directory Structure

```
quickstart-streaming-agents/
├── terraform/
│   ├── core/                           # Shared Confluent Cloud infra
│   ├── lab1-tool-calling/              # Lab 1 infra
│   ├── lab2-vector-search/             # Lab 2 infra
│   ├── lab3-agentic-fleet-management/  # Lab 3 infra
│   └── lab4-pubsec-fraud-agents/       # Lab 4 infra
├── deploy.py                           # Deployment entry point (uv run deploy)
└── scripts/                            # Python utilities run with uv
```

## Sign Up for Early Access to Flink AI Features

For early access to new Flink AI features, [fill out this form to join early access previews](https://events.confluent.io/early-access-flink-features).
