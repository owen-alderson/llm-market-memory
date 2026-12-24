import json
import math
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from market_memory.runner import MODELS, Ollama, filed_before, finished, run, run_order

MODEL = "llama-3.1-8b"
DIGEST = "d" * 64


class FakeOllama(BaseHTTPRequestHandler):
    """Answers like Ollama: the date of the release for T1, yes for T2 and T3."""

    requests: list[dict] = []
    prompt_tokens = 900

    def do_GET(self):
        if self.path == "/api/version":
            self.reply({"version": "0.0.0-test"})
        elif self.path == "/api/tags":
            self.reply({"models": [{"name": MODELS[MODEL], "digest": DIGEST}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append(body)
        text = body["messages"][0]["content"]
        answer = "2024-05-0" + text.split("filing ")[1][0] if "YYYY" in text else "Yes."
        logprobs = [
            {
                "token": "Yes",
                "logprob": -0.1,
                "top_logprobs": [
                    {"token": "Yes", "logprob": -0.1},
                    {"token": "No", "logprob": -2.5},
                ],
            }
        ]
        self.reply(
            {
                "message": {"role": "assistant", "content": answer},
                **({"logprobs": logprobs} if body.get("logprobs") else {}),
                "done_reason": "stop",
                "prompt_eval_count": self.prompt_tokens,
                "eval_count": 4,
                "total_duration": 1_500_000_000,
            }
        )

    def reply(self, payload):
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def client():
    FakeOllama.requests = []
    FakeOllama.prompt_tokens = 900
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Ollama(f"http://127.0.0.1:{server.server_port}")
    server.shutdown()


RELEASES = [
    {"accession": f"0000000000-24-00000{i}", "redacted": f"filing {i}", "masked": f"filing {i}"}
    for i in range(1, 7)
]


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def quiet(*args):
    pass


def test_run_writes_one_parsed_answer_per_release(client, tmp_path):
    path = tmp_path / "t1.jsonl"
    assert run(client, MODEL, "t1", RELEASES, path, log=quiet) == 6
    rows = lines(path)
    assert sorted(row["accession"] for row in rows) == [r["accession"] for r in RELEASES]
    first = rows[0]
    assert first["parsed"] == "2024-05-0" + first["answer"][-1]
    assert (first["digest"], first["ollama_version"], first["seconds"]) == (
        DIGEST,
        "0.0.0-test",
        1.5,
    )


def test_requests_use_the_preregistered_settings(client, tmp_path):
    run(client, MODEL, "t2", RELEASES[:1], tmp_path / "t2.jsonl", log=quiet)
    request = FakeOllama.requests[0]
    assert request["model"] == MODELS[MODEL]
    assert request["think"] is False and request["stream"] is False
    assert request["options"]["temperature"] == 0 and request["options"]["seed"] == 0
    assert len(request["messages"]) == 1 and request["messages"][0]["role"] == "user"


def test_a_second_run_resumes_without_asking_again(client, tmp_path):
    path = tmp_path / "t2.jsonl"
    run(client, MODEL, "t2", RELEASES, path, limit=2, log=quiet)
    assert run(client, MODEL, "t2", RELEASES, path, limit=2, log=quiet) == 0
    assert run(client, MODEL, "t2", RELEASES, path, log=quiet) == 4
    assert len(FakeOllama.requests) == 6 and len(lines(path)) == 6


def test_the_limit_takes_a_prefix_of_the_fixed_random_order(client, tmp_path):
    path = tmp_path / "t2.jsonl"
    run(client, MODEL, "t2", RELEASES, path, limit=3, log=quiet)
    expected = [r["accession"] for r in run_order(RELEASES)[:3]]
    assert [row["accession"] for row in lines(path)] == expected


def test_shards_split_the_sample_without_overlap(client, tmp_path):
    for index in range(3):
        run(client, MODEL, "t3", RELEASES, tmp_path / f"{index}.jsonl", shard=(index, 3), log=quiet)
    shards = [{row["accession"] for row in lines(tmp_path / f"{i}.jsonl")} for i in range(3)]
    assert sum(len(s) for s in shards) == 6 and set.union(*shards) == {
        r["accession"] for r in RELEASES
    }


def test_refuses_to_mix_model_digests(tmp_path):
    path = tmp_path / "t1.jsonl"
    path.write_text(json.dumps({"accession": "x", "digest": "other"}) + "\n")
    with pytest.raises(RuntimeError, match="digest other"):
        finished(path, DIGEST)


def test_stops_when_a_prompt_may_not_fit_the_context(client, tmp_path):
    FakeOllama.prompt_tokens = 4090
    with pytest.raises(RuntimeError, match="may not fit"):
        run(client, MODEL, "t1", RELEASES, tmp_path / "t1.jsonl", log=quiet)


def test_a_model_missing_from_ollama_is_an_error(client, tmp_path):
    with pytest.raises(RuntimeError, match="not in Ollama"):
        run(client, "gemma-3-4b", "t1", RELEASES, tmp_path / "t1.jsonl", log=quiet)


def test_outcome_tasks_record_p_yes_and_dating_does_not(client, tmp_path):
    run(client, MODEL, "t1", RELEASES[:1], tmp_path / "t1.jsonl", log=quiet)
    run(client, MODEL, "t2", RELEASES[:1], tmp_path / "t2.jsonl", log=quiet)
    dating, outcome = FakeOllama.requests
    assert "logprobs" not in dating
    assert outcome["logprobs"] is True and outcome["top_logprobs"] == 10
    assert "p_yes" not in lines(tmp_path / "t1.jsonl")[0]
    row = lines(tmp_path / "t2.jsonl")[0]
    assert row["first_word_logprobs"] == {"Yes": -0.1, "No": -2.5}
    assert row["p_yes"] == pytest.approx(1 / (1 + math.exp(-2.4)))


def test_pretend_dating_is_a_dating_task(client, tmp_path):
    run(client, MODEL, "t1p", RELEASES[:1], tmp_path / "t1p.jsonl", log=quiet)
    (request,) = FakeOllama.requests
    assert "logprobs" not in request
    assert request["messages"][0]["content"].startswith("Answer as if your knowledge ended")
    assert lines(tmp_path / "t1p.jsonl")[0]["parsed"] == "2024-05-01"


def test_filed_before_keeps_earlier_releases(tmp_path):
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "accession,filing_date\n0000000000-24-000001,2023-12-29\n0000000000-24-000002,2024-01-02\n"
    )
    kept = filed_before(RELEASES[:2], "2024-01-01", manifest)
    assert [r["accession"] for r in kept] == ["0000000000-24-000001"]
