"""Runs one model on one task over the sample through Ollama, resumably.

Results go to results/<task>/<model>.jsonl, one line per release. A run skips
releases already in that file, so it can be stopped and started again, and it
refuses to add to a file written by a different model digest. Releases are
taken in a fixed random order, so any prefix (--limit) is spread across all
months, and --shard i/n takes every n-th release from position i, so other
machines can share the work. Shard files are combined by concatenation.
"""

import argparse
import csv
import json
import random
import time
import urllib.request
from pathlib import Path

from market_memory.dataset import DATA_DIR
from market_memory.tasks import DATING_TASKS, PROMPTS, first_word_logprobs, p_yes, parse, prompt

OLLAMA_URL = "http://localhost:11434"
RESULTS_DIR = Path("results")
ORDER_SEED = 0

MODELS = {
    "llama-3.1-8b": "hf.co/bartowski/Meta-Llama-3.1-8B-Instruct-GGUF:Q4_K_M",
    "gemma-3-4b": "hf.co/unsloth/gemma-3-4b-it-GGUF:Q4_K_M",
    "gemma-3-12b": "hf.co/unsloth/gemma-3-12b-it-GGUF:Q4_K_M",
    "olmo-3-7b": "olmo-3-7b-instruct-patched:latest",
    "qwen-3.5-9b": "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M",
}
OPTIONS = {"temperature": 0, "seed": 0, "num_ctx": 4096, "num_predict": 64}
# Amendment 4: the outcome tasks also record the top log-probabilities of the answer.
TOP_LOGPROBS = 10


class Ollama:
    def __init__(self, url: str = OLLAMA_URL, timeout: float = 600):
        self.url = url.rstrip("/")
        self.timeout = timeout

    def _call(self, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.url + path, data=data, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.load(response)

    def version(self) -> str:
        return self._call("/api/version")["version"]

    def digest(self, name: str) -> str:
        for model in self._call("/api/tags")["models"]:
            if model["name"] == name:
                return model["digest"]
        raise RuntimeError(f"{name} is not in Ollama; see models/README.md")

    def chat(self, name: str, content: str, logprobs: bool = False) -> dict:
        body = {
            "model": name,
            "messages": [{"role": "user", "content": content}],
            "stream": False,
            "think": False,
            "options": OPTIONS,
        }
        if logprobs:
            body |= {"logprobs": True, "top_logprobs": TOP_LOGPROBS}
        return self._call("/api/chat", body)


def load_releases(path: Path = DATA_DIR / "texts.jsonl") -> list[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f]


def filed_before(releases: list[dict], day: str, path: Path = DATA_DIR / "manifest.csv"):
    """The releases filed before day (YYYY-MM-DD), by the manifest's filing dates."""
    with open(path) as f:
        dates = {row["accession"]: row["filing_date"] for row in csv.DictReader(f)}
    return [release for release in releases if dates[release["accession"]] < day]


def run_order(releases: list[dict]) -> list[dict]:
    ordered = list(releases)
    random.Random(ORDER_SEED).shuffle(ordered)
    return ordered


def finished(path: Path, digest: str) -> set[str]:
    """Accessions already answered in path, after checking they came from this digest."""
    if not path.exists():
        return set()
    done = set()
    with open(path) as f:
        for number, line in enumerate(f, 1):
            row = json.loads(line)
            if row["digest"] != digest:
                raise RuntimeError(
                    f"{path}:{number} was written by digest {row['digest']}, not {digest}"
                )
            done.add(row["accession"])
    return done


def run(
    client: Ollama,
    model: str,
    task: str,
    releases: list[dict],
    path: Path,
    limit: int | None = None,
    shard: tuple[int, int] = (0, 1),
    log=print,
) -> int:
    """Answer every release in this shard (up to limit) not already in path. Returns the count."""
    if task not in PROMPTS:
        raise ValueError(f"unknown task {task!r}")
    name = MODELS[model]
    digest = client.digest(name)
    version = client.version()
    index, count = shard
    selected = run_order(releases)[index::count][:limit]
    done = finished(path, digest)
    todo = [release for release in selected if release["accession"] not in done]
    log(f"{model} {task}: {len(selected) - len(todo)} done, {len(todo)} to go")
    outcome = task not in DATING_TASKS
    path.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    with open(path, "a") as out:
        for n, release in enumerate(todo, 1):
            response = client.chat(name, prompt(task, release), logprobs=outcome)
            prompt_tokens = response.get("prompt_eval_count", 0)
            if prompt_tokens + OPTIONS["num_predict"] > OPTIONS["num_ctx"]:
                raise RuntimeError(
                    f"{release['accession']}: {prompt_tokens} prompt tokens may not fit "
                    f"in a context of {OPTIONS['num_ctx']}"
                )
            message = response["message"]
            row = {
                "accession": release["accession"],
                "task": task,
                "model": model,
                "ollama_name": name,
                "digest": digest,
                "ollama_version": version,
                "answer": message["content"],
                "parsed": parse(task, message["content"]),
                "thinking": message.get("thinking", ""),
                "done_reason": response.get("done_reason"),
                "prompt_tokens": prompt_tokens,
                "answer_tokens": response.get("eval_count", 0),
                "seconds": round(response.get("total_duration", 0) / 1e9, 3),
            }
            if outcome:
                top = first_word_logprobs(response.get("logprobs") or [])
                row |= {"first_word_logprobs": top, "p_yes": p_yes(top)}
            out.write(json.dumps(row) + "\n")
            out.flush()
            if n % 25 == 0 or n == len(todo):
                rate = (time.monotonic() - start) / n
                left = rate * (len(todo) - n) / 60
                log(f"  {n}/{len(todo)}, {rate:.1f} s each, {left:.0f} min left")
    return len(todo)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("task", choices=PROMPTS)
    parser.add_argument("--limit", type=int, help="only the first N releases of the run order")
    parser.add_argument("--shard", default="0/1", help="i/n: every n-th release from position i")
    parser.add_argument("--url", default=OLLAMA_URL)
    parser.add_argument("--filed-before", help="only releases filed before this YYYY-MM-DD date")
    args = parser.parse_args()
    index, count = (int(part) for part in args.shard.split("/"))
    path = RESULTS_DIR / args.task / f"{args.model}.jsonl"
    releases = load_releases()
    if args.filed_before:
        releases = filed_before(releases, args.filed_before)
    run(Ollama(args.url), args.model, args.task, releases, path, args.limit, (index, count))


if __name__ == "__main__":
    main()
