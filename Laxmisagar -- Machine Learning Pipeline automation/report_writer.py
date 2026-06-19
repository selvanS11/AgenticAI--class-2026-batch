"""
report_writer.py — Generates the final narrative HTML report from all pipeline outputs.
"""

from __future__ import annotations
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage
#from langchain_openai import OpenAI

REPORT_SYSTEM = """You are a senior data scientist writing a clear, professional analysis report.
Write in HTML using only these tags: <h2>, <h3>, <p>, <b>, <i>, <ul>, <li>, <table>, <tr>, <th>, <td>, <br>, <hr>.
Be specific — always reference actual numbers from the outputs.
Write for a business stakeholder who understands statistics but is not a programmer.
Structure the report with clear sections. Be concise but thorough."""


def generate_final_report(
    steps: list[dict],
    target_col: str,
    method: str,
    api_key: str,
) -> str:
    llm = ChatOpenAI(model="gpt-5.2-chat-latest", api_key=api_key, temperature=0.3)

    outputs = ""
    for s in steps:
        out = s.get("output", "")[:1200]
        outputs += f"\n\n=== {s['title']} ===\n{out}"

    prompt = f"""Based on these data science pipeline execution outputs, write a complete analysis report.

Method: {method}
Target variable: {target_col}

Pipeline Outputs:
{outputs}

Write an HTML report with these sections:
1. <h2>Executive Summary</h2> — 3 sentences max
2. <h2>Dataset Overview</h2> — shape, features, data quality issues found
3. <h2>Data Preprocessing</h2> — what was cleaned, encoded, transformed
4. <h2>Model Configuration</h2> — algorithm used, key hyperparameters chosen
5. <h2>Performance Results</h2> — all metrics with values in a table
6. <h2>Key Findings</h2> — top features, patterns, insights
7. <h2>Interpretation</h2> — what the results mean in plain English
8. <h2>Recommendations & Next Steps</h2> — 3-5 actionable suggestions

Reference specific numbers from the outputs wherever possible."""

    response = llm.invoke([
        SystemMessage(content=REPORT_SYSTEM),
        HumanMessage(content=prompt)
    ])

    html = response.content.strip()
    # Strip markdown fences
    import re
    html = re.sub(r"```html?|```", "", html).strip()
    return html
