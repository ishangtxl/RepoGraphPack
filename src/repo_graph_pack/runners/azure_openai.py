"""Azure OpenAI model runner for benchmark evaluation."""
from __future__ import annotations

import json
import os
import sys
import uuid

from openai import AzureOpenAI, BadRequestError

from repo_graph_pack.schemas import RunRecord, TurnTrace, TurnUsage


def run_task_azure_openai(payload: dict) -> dict:
    """Run a single task using Azure OpenAI."""
    client = AzureOpenAI(
        api_key=os.environ.get("AZURE_OPENAI_API_KEY"),
        api_version=os.environ.get("AZURE_OPENAI_API_VERSION", "2024-02-15-preview"),
        azure_endpoint=os.environ.get("AZURE_OPENAI_ENDPOINT"),
    )

    deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")

    task_id = payload.get("task_id", "unknown")
    benchmark_name = payload.get("benchmark_name", "unknown")
    condition_name = payload.get("condition_name", "unknown")
    model_name = payload.get("model_name", deployment)
    injected_text = payload.get("injected_text", "")
    problem_statement = payload.get("problem_statement", "")

    prompt = f"{injected_text}\n\n{problem_statement}"

    response = create_chat_completion(
        client=client,
        deployment=deployment,
        messages=[
            {"role": "system", "content": "You are an expert software engineer. Analyze the code and problem, then provide a solution."},
            {"role": "user", "content": prompt},
        ],
    )

    choice = response.choices[0]
    usage = response.usage

    trace = TurnTrace(
        turn_index=1,
        prompt_text=prompt,
        assistant_text=choice.message.content or "",
        usage=TurnUsage(
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            cost_usd=0.0,  # Can be calculated based on model pricing
            latency_seconds=0.0,
        ),
    )

    run_record = RunRecord(
        run_id=uuid.uuid4().hex,
        task_id=task_id,
        benchmark_name=benchmark_name,
        condition_name=condition_name,
        model_name=model_name,
        turns=[trace],
        patch_text="",
        patch_applied=False,
    )

    return {
        "run_id": run_record.run_id,
        "task_id": run_record.task_id,
        "benchmark_name": run_record.benchmark_name,
        "condition_name": run_record.condition_name,
        "model_name": run_record.model_name,
        "turns": [
            {
                "turn_index": t.turn_index,
                "prompt_text": t.prompt_text,
                "assistant_text": t.assistant_text,
                "usage": {
                    "input_tokens": t.usage.input_tokens,
                    "output_tokens": t.usage.output_tokens,
                    "cost_usd": t.usage.cost_usd,
                    "latency_seconds": t.usage.latency_seconds,
                },
            }
            for t in run_record.turns
        ],
        "patch_text": run_record.patch_text,
        "patch_applied": run_record.patch_applied,
        "retrieved_artifacts": [],
    }


def create_chat_completion(client: AzureOpenAI, deployment: str, messages: list[dict]):
    """Create a chat completion across Azure OpenAI model generations."""
    try:
        return client.chat.completions.create(
            model=deployment,
            messages=messages,
            max_completion_tokens=4096,
        )
    except BadRequestError as exc:
        message = str(exc)
        if "max_completion_tokens" not in message and "max_tokens" not in message:
            raise
    return client.chat.completions.create(
        model=deployment,
        messages=messages,
        max_tokens=4096,
        temperature=0.0,
    )


def main():
    """Subprocess entry point - reads JSON from stdin, writes JSON to stdout."""
    payload = json.load(sys.stdin)
    result = run_task_azure_openai(payload)
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
