"""Human-readable progress: percent, ETA, and summary in job status."""

import time

from code_context.tools.jobs import Job, _fmt_duration


def test_fmt_duration():
    assert _fmt_duration(5) == "5s"
    assert _fmt_duration(65) == "1m 5s"
    assert _fmt_duration(120) == "2m"
    assert _fmt_duration(3661) == "1h 1m"


def test_percent_and_eta():
    j = Job(id="x", repo_path="/r", repo_name="r", mode="full")
    j.status = "running"
    j.started_at = time.time() - 10
    j.set_phase("embedding", done=0, total=0)
    # simulate 100 of 500 done over ~10s -> ~40s left, 20%
    j.phase_started_at = time.time() - 10
    j.done, j.total = 100, 500
    dd = j.to_dict()
    assert dd["percent"] == 20
    assert "eta_seconds" in dd and dd["eta_seconds"] > 0
    assert "20%" in dd["summary"] and "left" in dd["summary"]


def test_summary_states():
    j = Job(id="x", repo_path="/r", repo_name="r", mode="full")
    j.status = "done"
    assert "done" in j.to_dict()["summary"]

    j2 = Job(id="y", repo_path="/r", repo_name="r", mode="full")
    j2.status = "error"
    j2.error = "boom"
    assert "error" in j2.to_dict()["summary"]


def test_queryable_shown_while_embedding():
    j = Job(id="z", repo_path="/r", repo_name="r", mode="full")
    j.status = "running"
    j.started_at = time.time()
    j.queryable = True
    j.set_phase("embedding", done=1, total=10)
    j.phase_started_at = time.time() - 1
    assert "queryable now" in j.to_dict()["summary"]
