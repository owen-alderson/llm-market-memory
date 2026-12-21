"""Runs a Claude model on the tasks over the sample through Anthropic's Message Batches API.

`submit` sends every release not yet answered as one batch and records the batch id in
results/claude_batches.jsonl. `collect` waits for a batch to end and writes its answers to
results/<task>/<model>.jsonl, one line per release, in the same run order as the local models.
Requests that errored or expired are not written, so submitting again sends only those.

Credentials come from the Anthropic SDK's usual sources (`ant auth login` or ANTHROPIC_API_KEY).
"""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from market_memory.runner import RESULTS_DIR, load_releases, run_order
from market_memory.tasks import PROMPTS, parse, prompt

MODELS = {
    "claude-sonnet-5.5": "claude-sonnet-5-5",
    "claude-sonnet-5.5-forced": "claude-sonnet-5-5",
}
# Amendment 5: thinking off, at most 64 answer tokens, no sampling settings.
MAX_TOKENS = 64
THINKING = {"type": "between_tools"}
BATCHES = RESULTS_DIR / "claude_batches.jsonl"
# Amendment 6: the -forced runs fix the reply to a JSON object whose one field is the answer.
FORCED = {"claude-sonnet-5.5-forced"}
ANSWER_SCHEMA = {
    "t1": {"type": "string", "format": "date"},
    "t2": {"type": "string", "enum": ["yes", "no"]},
    "t3": {"type": "string", "enum": ["yes", "no"]},
}


def result_path(task: str, model: str) -> Path:
    return RESULTS_DIR / task / f"{model}.jsonl"


def answered(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with open(path) as f:
        return {json.loads(line)["accession"] for line in f}


def answer_format(task: str) -> dict:
    schema = {
        "type": "object",
        "properties": {"answer": ANSWER_SCHEMA[task]},
        "required": ["answer"],
        "additionalProperties": False,
    }
    return {"format": {"type": "json_schema", "schema": schema}}


def request(model: str, task: str, release: dict) -> dict:
    params = {
        "model": MODELS[model],
        "max_tokens": MAX_TOKENS,
        "thinking": THINKING,
        "messages": [{"role": "user", "content": prompt(task, release)}],
    }
    if model in FORCED:
        params["output_config"] = answer_format(task)
    return {"custom_id": f"{task}-{release['accession']}", "params": params}


def answer_field(text: str) -> str:
    """The answer field of a forced-format reply, or "" if the reply is not that object."""
    try:
        return str(json.loads(text)["answer"])
    except (ValueError, TypeError, KeyError):
        return ""


def submit(client, model: str, tasks: list[str], releases: list[dict], limit=None, log=print):
    """Send every unanswered release of each task as one batch. Returns the batch id or None."""
    requests = []
    for task in tasks:
        done = answered(result_path(task, model))
        todo = [r for r in run_order(releases)[:limit] if r["accession"] not in done]
        log(f"{model} {task}: {len(todo)} to send")
        requests += [request(model, task, release) for release in todo]
    if not requests:
        return None
    batch = client.messages.batches.create(requests=requests)
    BATCHES.parent.mkdir(parents=True, exist_ok=True)
    with open(BATCHES, "a") as f:
        record = {
            "batch_id": batch.id,
            "model": model,
            "tasks": tasks,
            "requests": len(requests),
            "submitted": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        f.write(json.dumps(record) + "\n")
    log(f"submitted batch {batch.id} with {len(requests)} requests")
    return batch.id


def row(model: str, batch_id: str, custom_id: str, message) -> dict:
    task, accession = custom_id.split("-", 1)
    answer = "".join(block.text for block in message.content if block.type == "text")
    thinking = "".join(
        getattr(block, "thinking", "") or ""
        for block in message.content
        if block.type == "thinking"
    )
    return {
        "accession": accession,
        "task": task,
        "model": model,
        "model_id": message.model,
        "batch_id": batch_id,
        "message_id": message.id,
        "answer": answer,
        "parsed": parse(task, answer_field(answer) if model in FORCED else answer),
        "thinking": thinking,
        "stop_reason": message.stop_reason,
        "prompt_tokens": message.usage.input_tokens,
        "answer_tokens": message.usage.output_tokens,
    }


def collect(client, model: str, batch_id: str, releases: list[dict], poll=60, log=print) -> int:
    """Wait for the batch to end, then write its new answers. Returns the number written."""
    while (batch := client.messages.batches.retrieve(batch_id)).processing_status != "ended":
        log(f"{batch_id}: {batch.processing_status}, {batch.request_counts.processing} processing")
        time.sleep(poll)
    rows, failed = {}, 0
    for result in client.messages.batches.results(batch_id):
        if result.result.type == "succeeded":
            rows[result.custom_id] = row(model, batch_id, result.custom_id, result.result.message)
        else:
            failed += 1
    order = {release["accession"]: n for n, release in enumerate(run_order(releases))}
    written = 0
    for task in PROMPTS:
        path = result_path(task, model)
        done = answered(path)
        new = [r for r in rows.values() if r["task"] == task and r["accession"] not in done]
        if not new:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as out:
            for r in sorted(new, key=lambda r: order[r["accession"]]):
                out.write(json.dumps(r) + "\n")
        written += len(new)
        log(f"{model} {task}: wrote {len(new)}")
    log(f"{batch_id}: {len(rows)} succeeded, {failed} not (submit again to retry those)")
    return written


def main() -> None:
    import anthropic

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    send = sub.add_parser("submit", help="send unanswered releases as one batch")
    send.add_argument("model", choices=MODELS)
    send.add_argument("tasks", nargs="+", choices=PROMPTS)
    send.add_argument("--limit", type=int, help="only the first N releases of the run order")
    get = sub.add_parser("collect", help="wait for a batch and write its answers")
    get.add_argument("model", choices=MODELS)
    get.add_argument("batch_id")
    args = parser.parse_args()
    client = anthropic.Anthropic()
    if args.command == "submit":
        submit(client, args.model, args.tasks, load_releases(), args.limit)
    else:
        collect(client, args.model, args.batch_id, load_releases())


if __name__ == "__main__":
    main()
