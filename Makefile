.PHONY: install playground test generate-traces grade

install:
	uv sync

playground:
	uv run uvicorn expense_agent.fast_api_app:app --port 8080 --host 127.0.0.1

test:
	uv run pytest

generate-traces:
	uv run python tests/eval/generate_traces.py

grade:
	uv run python tests/eval/run_grading.py


