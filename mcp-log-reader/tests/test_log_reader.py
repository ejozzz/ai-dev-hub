"""Unit tests for mcp-log-reader engine."""

import gzip
import tempfile
import zipfile
from pathlib import Path

import pytest

from mcp_log_reader.cache import IncidentCacheManager, compute_bundle_id
from mcp_log_reader.ingest import BundleIngestor
from mcp_log_reader.parser import ExceptionTriageScanner, MultiLineEventStreamer, extract_timestamp
from mcp_log_reader.search import IncidentSearchEngine
from mcp_log_reader.seeker import extract_incident_window, get_context_around_line, tail_log_file


@pytest.fixture
def sample_incident_dir():
    """Create a temporary directory simulating a production incident drop."""
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)

        # 1. Loose plain log file
        log1 = root / "node1_app.log"
        log1.write_text(
            "2026-10-14 09:30:00 [INFO] Server started on node 1\n"
            "2026-10-14 09:30:15 [DEBUG] Processing transaction TXN_1001\n"
            "2026-10-14 09:30:20 [ERROR] Failed to process loan calculation\n"
            "java.lang.NullPointerException: loan parameter is null\n"
            "\tat com.example.app.order.LoanService.calculate(LoanService.java:184)\n"
            "\tat com.example.app.order.LoanController.submit(LoanController.java:55)\n"
            "2026-10-14 09:30:25 [INFO] Request completed with status 500\n",
            encoding="utf-8",
        )

        # 2. A zip archive with nested logs
        zip1_path = root / "node2_logs.zip"
        with zipfile.ZipFile(zip1_path, "w") as zf:
            # Plain log inside zip
            zf.writestr(
                "node2/server.log",
                "2026-10-14 09:30:10 [INFO] Node 2 health check OK\n"
                "2026-10-14 09:30:22 [ERROR] Database timeout on pool\n"
                "java.sql.SQLException: ORA-00001: unique constraint violated\n"
                "\tat oracle.jdbc.driver.T4CTTIoer11.processError(T4CTTIoer11.java:498)\n"
                "\tat com.example.app.dao.AccountDao.save(AccountDao.java:92)\n"
                "2026-10-14 09:30:28 [WARN] Retrying connection\n",
            )
            # Nested .gz inside zip
            gz_data = gzip.compress(
                b"2026-10-14 09:29:50 [INFO] Rotated log startup\n"
                b"2026-10-14 09:30:21 [ERROR] Another NullPointer\n"
                b"java.lang.NullPointerException: account is null\n"
                b"\tat com.example.app.order.LoanService.calculate(LoanService.java:184)\n"
            )
            zf.writestr("node2/rotated.log.gz", gz_data)

        yield root


def test_bundle_id_determinism(sample_incident_dir):
    id1 = compute_bundle_id(sample_incident_dir)
    id2 = compute_bundle_id(sample_incident_dir)
    assert id1 == id2
    assert len(id1) == 16


def test_parallel_ingestion(sample_incident_dir):
    with tempfile.TemporaryDirectory() as cache_tmp:
        cache_mgr = IncidentCacheManager(Path(cache_tmp))
        ingestor = BundleIngestor(cache_mgr)

        manifest = ingestor.ingest(str(sample_incident_dir))
        assert manifest.total_files == 3  # node1_app.log, node2/server.log, node2/rotated.log
        assert manifest.total_size_bytes > 0
        assert "node2" in manifest.nodes

        # Verify cached hit
        manifest2 = ingestor.ingest(str(sample_incident_dir))
        assert manifest2.bundle_id == manifest.bundle_id


def test_exception_triage_grouping(sample_incident_dir):
    with tempfile.TemporaryDirectory() as cache_tmp:
        cache_mgr = IncidentCacheManager(Path(cache_tmp))
        ingestor = BundleIngestor(cache_mgr)
        manifest = ingestor.ingest(str(sample_incident_dir))

        cache_dir = Path(manifest.cache_path)
        scanner = ExceptionTriageScanner(cache_dir)
        signatures = scanner.triage_all(limit=10)

        # Should find 2 unique signatures:
        # 1. NullPointerException at LoanService.java:184 (occurred twice: in node1 and node2 rotated)
        # 2. SQLException at T4CTTIoer11.java:498
        assert len(signatures) == 2
        top_sig = signatures[0]
        assert top_sig.exception_class == "java.lang.NullPointerException"
        assert top_sig.count == 2
        assert "LoanService.java:184" in top_sig.root_frame


def test_ripgrep_and_fallback_search(sample_incident_dir):
    with tempfile.TemporaryDirectory() as cache_tmp:
        cache_mgr = IncidentCacheManager(Path(cache_tmp))
        ingestor = BundleIngestor(cache_mgr)
        manifest = ingestor.ingest(str(sample_incident_dir))

        cache_dir = Path(manifest.cache_path)
        engine = IncidentSearchEngine(cache_dir)

        # Search for TXN_1001
        matches = engine.search("TXN_1001", context_lines=1)
        assert len(matches) == 1
        assert "TXN_1001" in matches[0].line_text
        assert len(matches[0].context_before) >= 1

        # Search for ORA-00001
        matches_ora = engine.search("ORA-00001", context_lines=0)
        assert len(matches_ora) == 1
        assert "ORA-00001" in matches_ora[0].line_text


def test_reverse_seek_tail(sample_incident_dir):
    with tempfile.TemporaryDirectory() as cache_tmp:
        cache_mgr = IncidentCacheManager(Path(cache_tmp))
        ingestor = BundleIngestor(cache_mgr)
        manifest = ingestor.ingest(str(sample_incident_dir))

        cache_dir = Path(manifest.cache_path)
        target = cache_dir / "node1_app.log"
        tail_lines = tail_log_file(target, lines=3)
        assert len(tail_lines) == 3
        assert "status 500" in tail_lines[-1]


def test_incident_time_window(sample_incident_dir):
    with tempfile.TemporaryDirectory() as cache_tmp:
        cache_mgr = IncidentCacheManager(Path(cache_tmp))
        ingestor = BundleIngestor(cache_mgr)
        manifest = ingestor.ingest(str(sample_incident_dir))

        cache_dir = Path(manifest.cache_path)
        window = extract_incident_window(cache_dir, "2026-10-14 09:30:15", span_minutes=1)
        assert window.total_events > 0
        assert any("09:30:20" in ev for ev in window.events)
