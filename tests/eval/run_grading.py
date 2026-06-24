# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os
import dotenv

dotenv.load_dotenv()
os.environ['GOOGLE_API_KEY'] = os.environ.get('GEMINI_API_KEY', '')

# Mock cloud storage and BigQuery clients to bypass Application Default Credentials requirements
import unittest.mock
from google.cloud import storage, bigquery
storage.Client = unittest.mock.MagicMock()
bigquery.Client = unittest.mock.MagicMock()

import vertexai
from vertexai import types
from google.agents.cli.eval.eval_utils import prepare_eval_metrics, print_results_table, save_evaluation_artifacts
from google.agents.cli.eval.cmd_grade import _load_traces_eval_cases
from rich.console import Console


def main():
    console = Console()
    console.print("[bold]Loading traces and metrics for local grading...[/bold]")

    traces_path = "artifacts/traces/generated_traces.json"
    config_path = "tests/eval/eval_config.yaml"
    output_path = "artifacts/grade_results/"

    # Load traces
    all_cases, file_count = _load_traces_eval_cases(traces_path)
    console.print(f"Loaded {len(all_cases)} total eval cases from {file_count} file(s).")

    # Load metrics
    metrics, local_custom_count, remote_custom_count = prepare_eval_metrics(
        config_path=config_path,
        metrics_str=None,
        console=console
    )
    metric_names = [m.name if hasattr(m, "name") else str(m) for m in metrics]
    console.print(f"Running evaluation for metrics: [cyan]{', '.join(metric_names)}[/cyan]...")

    dataset = types.EvaluationDataset(eval_cases=all_cases)

    # Initialize client using the AI Studio API key
    client = vertexai.Client(api_key=os.environ['GOOGLE_API_KEY'])

    # Execute evaluation
    result = client.evals.evaluate(dataset=dataset, metrics=metrics)

    # Print results table
    print_results_table(result, console)

    # Save artifacts
    save_evaluation_artifacts(result, output_path, console)


if __name__ == "__main__":
    main()
