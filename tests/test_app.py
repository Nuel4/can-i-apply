"""Offline tests: a small fake embedder and a fake LLM, so no download and no API key are needed."""
import hashlib
import json
import os
from types import SimpleNamespace

import pytest
from chromadb import EmbeddingFunction
from fastapi.testclient import TestClient

from canapply.answering import NOT_STATED, answer
from canapply.api import create_app
from canapply.evaluate import FIELDS, load, reading_score, search_score
from canapply.extract import ROOT, Requirements, keep_proven, read_post, read_with_rules
from canapply.fit import Needs, check_fit
from canapply.jobs import load_jobs, parse_job
from canapply.llm import LLM
from canapply.retrieval import Retriever, tokenize
from canapply.seed import add_samples
from canapply.store import Store

JOBS = {job.id: job for job in load_jobs(ROOT / "data" / "jobs")}


class WordHash(EmbeddingFunction):
    """Puts each word in one of 256 slots. Enough to test the code, not the search quality."""

    def __init__(self):
        pass

    def __call__(self, input):
        vectors = []
        for text in input:
            vector = [0.01] * 256
            for word in tokenize(text):
                vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 256] += 1
            vectors.append(vector)
        return vectors


def fake_llm(reply, **options):
    def create(**kwargs):
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])
    return LLM(SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), **options)


@pytest.fixture(scope="module")
def retriever():
    return Retriever([chunk for job in JOBS.values() for chunk in job.chunks], embedder=WordHash())


@pytest.fixture
def store(tmp_path):
    """Set TEST_DATABASE_URL to run the same tests on Postgres."""
    store = Store(os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}")
    yield store
    with store.engine.begin() as db:
        db.exec_driver_sql("DELETE FROM applications")
    store.engine.dispose()


def verdict(job_id, **needs):
    return check_fit(read_with_rules(JOBS[job_id].text), Needs(**needs), JOBS[job_id].info)


def test_bad_file_gives_a_clear_error(tmp_path):
    path = tmp_path / "bad.md"
    path.write_text("---\ntitle: X\n---\n## A\ntext")
    with pytest.raises(ValueError, match="missing company, location, workplace"):
        parse_job(path)


def test_remote_graduate_in_portugal_gets_the_expected_answers():
    assert {job_id: verdict(job_id)["status"] for job_id in JOBS} == {
        "quillstone-intern": "fail", "brasswren-python": "pass", "tidewren-backend": "fail",
        "lanternfish-data": "ask", "orchard-fullstack": "fail", "mossgrove-ai": "ask",
        "fernhollow-ml": "fail", "saltmarsh-support": "fail"}


def test_needs_change_the_answer():
    assert verdict("saltmarsh-support", country="Nigeria")["status"] == "pass"
    assert verdict("tidewren-backend", country="United States")["status"] == "pass"
    assert verdict("tidewren-backend", country="United States", sponsorship=True)["status"] == "fail"
    assert verdict("quillstone-intern", country="United States", workplace="any", study="student")["status"] == "pass"
    assert "Not really remote" in [check["title"] for check in verdict("orchard-fullstack")["checks"]]


def test_every_failed_check_has_a_reason_for_the_admin_page():
    for job_id in JOBS:
        for country in ("Portugal", "India", "United States"):
            checks = verdict(job_id, country=country, sponsorship=True)["checks"]
            assert all(check["reason"] for check in checks if check["status"] == "fail")


def test_message_asks_only_what_is_missing():
    assert "while living in Portugal?" in verdict("lanternfish-data")["message"]
    assert verdict("brasswren-python")["message"] == ""


def test_country_short_names_are_understood():
    post = Requirements(workplace="remote", countries=["USA"], study="graduates_ok")
    assert check_fit(post, Needs(country="United States"))["status"] == "pass"


def test_values_without_real_proof_are_dropped():
    post = "This is a remote job. We like good writing."
    found = keep_proven(Requirements(workplace="remote", workplace_quote="This is a  REMOTE job.",
                                     sponsorship="yes", sponsorship_quote="We sponsor visas."), post)
    assert (found.workplace, found.sponsorship) == ("remote", "unknown")


def test_llm_is_used_and_rules_are_the_fallback():
    post = "This is a remote job."
    good = json.dumps({"workplace": "remote", "workplace_quote": post})
    assert read_post(post, fake_llm(good))[1] == "ai"
    for broken in ("not json", '{"workplace": "moon"}', RuntimeError("down")):
        found, read_by = read_post(post, fake_llm(broken))
        assert (found.workplace, read_by) == ("remote", "rules")


def test_llm_calls_are_limited():
    llm = fake_llm("hello", calls_per_minute=2)
    assert [llm.ask("s", "u") for _ in range(3)] == ["hello", "hello", None]


@pytest.mark.parametrize("method", ["keyword", "vector", "hybrid"])
def test_search_finds_the_section_and_respects_the_job_filter(retriever, method):
    assert retriever.search("Brasswren paid leave laptop learning budget", method=method)[0].section == "Benefits"
    found = retriever.search("salary per year", job_id="mossgrove-ai", method=method)
    assert found and {chunk.job_id for chunk in found} == {"mossgrove-ai"}


def test_citations_are_checked(retriever):
    sources = retriever.search("salary", k=2)
    assert answer("?", sources, fake_llm("Good pay [1]. More [9]."))["answer"] == "Good pay [1]. More."
    assert answer("?", sources, fake_llm("Good pay."))["status"] == "unverified"
    assert answer("?", sources, fake_llm(NOT_STATED))["status"] == "not_stated"
    assert answer("?", sources, LLM())["status"] == "sources_only"


def test_evaluation_data_is_valid(retriever):
    real = {(chunk.job_id, chunk.section) for chunk in retriever.chunks.values()}
    assert all((q["job_id"], q["section"]) in real for q in load("questions.json"))
    for post in load("labelled_posts.json"):
        Requirements(**{field: post[field] for field in FIELDS})
    assert 0 < reading_score(read_with_rules, load("labelled_posts.json")) <= 1
    assert search_score(retriever, load("questions.json"), "keyword")[0] >= 0.6


def test_api(retriever, store):
    with TestClient(create_app(retriever, fake_llm("There is a call [1]."), store)) as client:
        assert client.get("/").status_code == 200
        assert len(client.get("/api/jobs", params={"country": "Nigeria"}).json()) == 8
        assert client.get("/api/jobs", params={"study": "robot"}).status_code == 422
        body = client.post("/api/ask", json={"question": "Is there a call?", "job_id": "brasswren-python"}).json()
        assert body["status"] == "answered" and body["sources"][0]["cited"]
        assert client.post("/api/ask", json={"question": "Is it?", "job_id": "nope"}).status_code == 404
        assert client.post("/api/check", json={"text": "This is a remote job. " * 5}).json()["read_by"] == "rules"
        assert client.post("/api/check", json={"text": "short"}).status_code == 422


def test_apply_list_and_withdraw(retriever, store):
    app = create_app(retriever, LLM(), store)
    with TestClient(app) as one:
        two = TestClient(app)
        assert one.post("/api/applications", json={"job_id": "orchard-fullstack"}).json()["status"] == "fail"
        assert one.post("/api/applications", json={"job_id": "orchard-fullstack"}).status_code == 409
        assert one.post("/api/applications", json={"job_id": "nope"}).status_code == 404
        assert [a["job_id"] for a in one.get("/api/applications").json()["applications"]] == ["orchard-fullstack"]
        assert two.get("/api/applications").json()["applications"] == []
        assert two.delete("/api/applications/orchard-fullstack").status_code == 404
        assert one.delete("/api/applications/orchard-fullstack").status_code == 204
        assert one.get("/api/applications").json()["applications"] == []


def test_admin_needs_the_password_and_counts_correctly(retriever, store, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "right")
    with TestClient(create_app(retriever, LLM(), store)) as client:
        client.post("/api/applications", json={"job_id": "orchard-fullstack"})
        client.post("/api/applications", json={"job_id": "brasswren-python"})
        summary = "/api/admin/summary"
        assert client.get(summary).status_code == 401 and "Admin login" in client.get("/admin").text
        assert client.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
        assert client.get(summary, headers={"Cookie": "admin=9999999999.fake"}).status_code == 401
        assert client.post("/api/admin/login", json={"password": "right"}).status_code == 204
        assert "Latest 10" in client.get("/admin?tab=x").text
        data = client.get(summary).json()
        assert data["totals"] == {"total": 2, "pass": 1, "ask": 0, "fail": 1}
        orchard = next(job for job in data["jobs"] if "Orchard" in job["name"])
        assert orchard["top_reason"] == {"title": "Student wants remote work", "count": 1}
        monkeypatch.setenv("ADMIN_PASSWORD", "changed")
        assert client.get(summary).status_code == 401  # A new password ends old logins.
        monkeypatch.setenv("ADMIN_PASSWORD", "")
        assert client.get(summary).status_code == 401
        assert client.post("/api/admin/login", json={"password": ""}).status_code == 503


def test_samples_can_be_added_twice_and_removed(store):
    added = add_samples(store)
    assert add_samples(store) == added == store.summary()["samples"] == store.summary()["totals"]["total"]
    store.clear_samples()
    assert store.summary()["totals"]["total"] == 0
