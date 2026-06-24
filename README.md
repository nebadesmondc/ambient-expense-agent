# Ambient Expense Approval Agent

An event-driven, production-ready AI agent that automates the corporate expense approval workflow. Built with the **Google Agent Development Kit (ADK) 2.0 Graph Workflow API**, this agent processes incoming expenses, applies rigorous security controls, auto-approves low-value requests, and integrates human-in-the-loop (HITL) review.

---

## 📖 Table of Contents
1. [Overview & Architecture](#-overview--architecture)
2. [Key Features](#-key-features)
3. [Project Structure](#-project-structure)
4. [Requirements](#-requirements)
5. [Quick Start & Commands](#-quick-start--commands)
6. [API Endpoints](#-api-endpoints)
7. [Testing & Local Evaluations](#-testing--local-evaluations)

---

## 🧠 Overview & Architecture

The core expense agent logic is structured as an ADK 2.0 `Workflow` graph:

```mermaid
graph TD
    START[START] --> parse[parse_expense]
    parse -->|under $100| auto[auto_approve]
    parse -->|over $100| security[security_checkpoint]
    security -->|clean| risk[risk_reviewer LlmAgent]
    security -->|flagged| hitl[get_human_decision]
    risk --> hitl
    hitl --> record[record_outcome]
```

1. **`parse_expense`**: Reads incoming data (flat JSON, base64 payloads, or Pub/Sub push notification envelopes). 
2. **`auto_approve`**: Instantly approves clean expenses under the configured threshold ($100.0) without calling the LLM or manager review.
3. **`security_checkpoint`**: Run before any high-value expense reaches the LLM reviewer to redact PII and defend against prompt injections.
4. **`risk_reviewer`**: Invokes `Gemini` (`gemini-3.1-flash-lite` by default) to generate a structured risk assessment (risk score, risk factors, summary).
5. **`get_human_decision`**: Pauses workflow execution for manager approval using ADK's Human-In-The-Loop capability.
6. **`record_outcome`**: Combines LLM risk assessment with manager feedback to produce the final outcome.

---

## ⚡ Key Features

*   🔒 **PII Scrubbing**: Regex filters redact Social Security Numbers (`XXX-XX-XXXX`) and Credit Card numbers (13-16 digits) from descriptions, replacing them with `[REDACTED_SSN]` and `[REDACTED_CC]` in the session state before they reach the model or logs.
*   🛡️ **Prompt Injection Defenses**: Intercepts malicious instructions trying to force auto-approval or bypass system rules. Injection attempts bypass the LLM entirely, are flagged as security events, and are escalated directly to the human manager.
*   🌐 **FastAPI Web Service**: Stood up as a local web service listening on port `8080`. It handles base64-encoded payloads from GCP Pub/Sub push subscriptions, normalizes fully-qualified subscription paths into short names, and instantiates ADK session runs.
*   📊 **Local Evaluations**: Evaluates system performance across 5 scenarios (auto-approvals, high-value clean reviews, PII leaks, prompt injections, and combined attacks) using custom local metrics (`routing_correctness` and `security_containment`).

---

## 📂 Project Structure

```
ambient-expense-agent/
├── expense_agent/              # Core agent code
│   ├── agent.py                # Main workflow definition, nodes, and security controls
│   ├── config.py               # Configuration thresholds and default model variables
│   ├── fast_api_app.py         # FastAPI ambient server with webhook & dev playground
│   └── agent_runtime_app.py    # Standard Agent Runtime application wrapper
├── tests/                      # Testing & evaluations suites
│   ├── conftest.py             # Pytest fixtures and environment setup
│   ├── integration/            # Pytest integration tests
│   └── eval/                   # Local evaluations suite
│       ├── datasets/           # Synthetic basic dataset (5 diverse scenarios)
│       ├── eval_config.yaml    # Local evaluation metrics configurations
│       ├── generate_traces.py  # Script to run scenarios and dump execution traces
│       └── run_grading.py      # Grade generator using local metric checks
├── artifacts/                  # Generated evaluation traces and results
│   ├── traces/                 # Generated traces JSON files
│   └── grade_results/          # Evaluation report outcomes (JSON/HTML)
├── Makefile                    # Makefile target automation
├── pyproject.toml              # Dependencies config (FastAPI, ADK, etc.)
└── .gitignore                  # Git exclude configurations
```

---

## 🛠️ Requirements

Before you begin, ensure you have:
*   **Python**: `>=3.11, <3.14`
*   **uv**: Fast Python package manager ([Install Guide](https://docs.astral.sh/uv/getting-started/installation/))
*   **Google Cloud SDK**: For GCP authentication/deployment ([Install Guide](https://cloud.google.com/sdk/docs/install))

---

## 🚀 Quick Start & Commands

### 1. Installation
Install all dependencies (including optional evaluation/development packages):
```bash
make install
```

### 2. Run the Server / Playground
Run the FastAPI webhook server in the background:
```bash
make playground
```
This serves the webhook receiver on `http://localhost:8080/`. You can also open the developer UI to debug interactive human-in-the-loop sessions:
`http://localhost:8080/dev-ui/?app=expense_agent&userId=test-sub`

### 3. Run Integration Tests
Execute the local integration test suite:
```bash
make test
```

---

## 📡 API Endpoints

### `POST /`
Webhook endpoint to trigger the expense graph from a Google Cloud Pub/Sub push subscription.
*   **Header**: `Content-Type: application/json`
*   **Payload Example**:
    ```json
    {
      "subscription": "projects/my-project/subscriptions/test-sub",
      "message": {
        "data": "eyJhbW91bnQiOiAxNTAuMCwgInN1Ym1pdHRlciI6ICJhbGljZUBjb21wYW55LmNvbSIsICJjYXRlZ29yeSI6ICJzb2Z0d2FyZSIsICJkZXNjcmlwdGlvbiI6ICJJREUgTGljZW5zZSIsICJkYXRlIjogIjIwMjYtMDYtMDYifQ==",
        "messageId": "msg123"
      }
    }
    ```
    *(Note: `data` contains the base64-encoded expense JSON)*

---

## 📈 Testing & Local Evaluations

The repository includes a local programmatic evaluation suite to test routing correctness and security containment without incurring Vertex AI API costs:

### 1. Generate Scenario Traces
Run the 5 synthetic test cases through the ADK workflow, auto-answering manager interrupts:
```bash
make generate-traces
```
This saves execution traces to `artifacts/traces/generated_traces.json`.

### 2. Grade Traces
Grade the generated traces against the rubric rules:
```bash
make grade
```
This saves the scoring reports directly to `artifacts/grade_results/`. You can inspect the generated HTML report or check the score matrix in the JSON output.
