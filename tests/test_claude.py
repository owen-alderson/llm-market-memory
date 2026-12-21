import json
from types import SimpleNamespace as NS

from market_memory import claude
from market_memory.tasks import prompt

RELEASES = [
    {"accession": f"0000000000-24-{i:06d}", "redacted": f"filing {i}", "masked": f"masked {i}"}
    for i in range(6)
]


def message(text, stop_reason="end_turn"):
    return NS(
        id="msg_1",
        model="claude-sonnet-5-5",
        content=[NS(type="text", text=text)],
        stop_reason=stop_reason,
        usage=NS(input_tokens=100, output_tokens=3),
    )


class FakeBatches:
    def __init__(self, answers=None, failed=()):
        self.created = []
        self.answers = answers or {}
        self.failed = set(failed)
        self.polls = 0

    def create(self, requests):
        self.created.append(list(requests))
        return NS(id="msgbatch_1")

    def retrieve(self, batch_id):
        self.polls += 1
        status = "ended" if self.polls > 1 else "in_progress"
        return NS(processing_status=status, request_counts=NS(processing=1))

    def results(self, batch_id):
        for request in self.created[-1]:
            custom_id = request["custom_id"]
            if custom_id in self.failed:
                yield NS(custom_id=custom_id, result=NS(type="errored"))
            else:
                text = self.answers.get(custom_id, "no")
                yield NS(custom_id=custom_id, result=NS(type="succeeded", message=message(text)))


def client(batches):
    return NS(messages=NS(batches=batches))


def lines(path):
    return [json.loads(line) for line in open(path)]


def test_request_uses_registered_settings():
    req = claude.request("claude-sonnet-5.5", "t3", RELEASES[0])
    assert req["custom_id"] == "t3-0000000000-24-000000"
    params = req["params"]
    assert params["model"] == "claude-sonnet-5-5"
    assert params["max_tokens"] == 64
    assert params["thinking"] == {"type": "between_tools"}
    assert params["messages"] == [{"role": "user", "content": prompt("t3", RELEASES[0])}]
    assert not {"system", "temperature", "top_p", "top_k"} & params.keys()


def test_submit_records_batch_and_skips_answered(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = claude.result_path("t1", "claude-sonnet-5.5")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"accession": RELEASES[0]["accession"]}) + "\n")
    batches = FakeBatches()
    batch_id = claude.submit(
        client(batches), "claude-sonnet-5.5", ["t1", "t2"], RELEASES, log=lambda *a: None
    )
    assert batch_id == "msgbatch_1"
    ids = [r["custom_id"] for r in batches.created[0]]
    assert len(ids) == 11 and f"t1-{RELEASES[0]['accession']}" not in ids
    record = lines(claude.BATCHES)[0]
    assert record["batch_id"] == "msgbatch_1" and record["requests"] == 11


def test_submit_with_nothing_left_sends_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    batches = FakeBatches()
    assert (
        claude.submit(
            client(batches), "claude-sonnet-5.5", ["t1"], RELEASES, limit=0, log=lambda *a: None
        )
        is None
    )
    assert batches.created == []


def test_collect_writes_parsed_rows_in_run_order_and_skips_failures(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(claude.time, "sleep", lambda s: None)
    failed = f"t1-{RELEASES[1]['accession']}"
    answers = {f"t1-{r['accession']}": "2024-03-05" for r in RELEASES}
    batches = FakeBatches(answers, failed=[failed])
    c = client(batches)
    claude.submit(c, "claude-sonnet-5.5", ["t1", "t2"], RELEASES, log=lambda *a: None)
    written = claude.collect(c, "claude-sonnet-5.5", "msgbatch_1", RELEASES, log=lambda *a: None)
    assert written == 11
    t1 = lines(claude.result_path("t1", "claude-sonnet-5.5"))
    order = [r["accession"] for r in claude.run_order(RELEASES)]
    assert [r["accession"] for r in t1] == [a for a in order if a != RELEASES[1]["accession"]]
    assert t1[0]["parsed"] == "2024-03-05" and t1[0]["batch_id"] == "msgbatch_1"
    t2 = lines(claude.result_path("t2", "claude-sonnet-5.5"))
    assert {r["parsed"] for r in t2} == {False} and t2[0]["model_id"] == "claude-sonnet-5-5"
    # Collecting again writes nothing new.
    assert claude.collect(c, "claude-sonnet-5.5", "msgbatch_1", RELEASES, log=lambda *a: None) == 0


def test_forced_model_fixes_the_answer_format():
    t1 = claude.request("claude-sonnet-5.5-forced", "t1", RELEASES[0])["params"]
    assert t1["model"] == "claude-sonnet-5-5"
    assert t1["messages"] == [{"role": "user", "content": prompt("t1", RELEASES[0])}]
    schema = t1["output_config"]["format"]["schema"]
    assert schema["properties"]["answer"] == {"type": "string", "format": "date"}
    assert schema["required"] == ["answer"] and schema["additionalProperties"] is False
    t2 = claude.request("claude-sonnet-5.5-forced", "t2", RELEASES[0])["params"]
    assert t2["output_config"]["format"]["schema"]["properties"]["answer"]["enum"] == ["yes", "no"]
    assert "output_config" not in claude.request("claude-sonnet-5.5", "t2", RELEASES[0])["params"]


def test_forced_rows_parse_the_answer_field():
    forced = "claude-sonnet-5.5-forced"
    assert claude.row(forced, "b", "t2-x", message('{"answer":"yes"}'))["parsed"] is True
    assert (
        claude.row(forced, "b", "t1-x", message('{"answer":"2024-03-05"}'))["parsed"]
        == "2024-03-05"
    )
    assert claude.row(forced, "b", "t2-x", message('{"answer":'))["parsed"] is None
    assert claude.row(forced, "b", "t2-x", message("no"))["parsed"] is None
