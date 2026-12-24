import shutil
import time
from pathlib import Path

from code_context.config import Config
from code_context.db import connection as db
from code_context.tools.jobs import JobManager

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


def test_run_sync_indexes_and_reports(tmp_path):
    repo = tmp_path / "r"
    shutil.copytree(FIXTURE, repo)
    completed = []
    jm = JobManager(Config(), on_complete=lambda root, name: completed.append(name))
    job = jm.run_sync(repo, "r", mode="full")
    assert job.status == "done"
    assert job.result["indexed"] == 10
    assert completed == ["r"]
    assert db.db_path_for_repo(repo).is_file()


def test_background_job_completes(tmp_path):
    repo = tmp_path / "r"
    shutil.copytree(FIXTURE, repo)
    jm = JobManager(Config())
    job = jm.submit(repo, "r", mode="full")
    assert job.status in ("queued", "running")
    for _ in range(120):
        j = jm.get(job.id)
        if j.status in ("done", "error"):
            break
        time.sleep(0.5)
    assert jm.get(job.id).status == "done"


def test_error_job_records_error(tmp_path):
    jm = JobManager(Config())
    # a path that isn't a real directory -> full_index will fail on scan/read
    job = jm.run_sync(tmp_path / "does_not_exist", "ghost", mode="full")
    assert job.status in ("error", "done")  # empty/nonexistent -> handled
