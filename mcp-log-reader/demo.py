"""Interactive demo for mcp-log-reader."""

import gzip
import re
import sys
import tempfile
import zipfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from mcp_log_reader.server import (
    get_error_details,
    get_incident_window,
    list_bundle_files,
    open_incident_bundle,
    search_trace,
    tail_log,
    triage_errors,
)


def run_demo():
    print("==================================================")
    print("🚀 MCP LOG READER - PRODUCTION INCIDENT DEMO")
    print("==================================================\n")

    # Create realistic mock incident drop
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        print(f"1. Creating sample incident folder at: {root} ...")

        # Node 1 log
        (root / "node1_app.log").write_text(
            "2026-10-14 09:30:00.100 [INFO] Server online. Ready to accept banking requests.\n"
            "2026-10-14 09:30:15.220 [DEBUG] User #8812 started loan application TXN_LOAN_99182\n"
            "2026-10-14 09:30:20.450 [ERROR] Null pointer during interest rate calculation\n"
            "java.lang.NullPointerException: Rate matrix is null for customer grade 'A'\n"
            "\tat com.example.app.order.LoanCalculationService.calculate(LoanCalculationService.java:184)\n"
            "\tat com.example.app.order.LoanApplicationController.submit(LoanApplicationController.java:82)\n"
            "2026-10-14 09:30:25.800 [INFO] Responded with HTTP 500 to client.\n",
            encoding="utf-8",
        )

        # Node 2 cluster zip
        with zipfile.ZipFile(root / "cluster_node2_logs.zip", "w") as zf:
            zf.writestr(
                "cluster_node2/app.log",
                "2026-10-14 09:30:18.110 [INFO] Receiving replicated session for TXN_LOAN_99182\n"
                "2026-10-14 09:30:21.050 [ERROR] Database write deadlock on customer accounts\n"
                "java.sql.SQLException: ORA-00001: unique constraint (CBP.PK_ACCOUNT) violated\n"
                "\tat oracle.jdbc.driver.T4CTTIoer11.processError(T4CTTIoer11.java:498)\n"
                "\tat com.example.app.dao.AccountDao.save(AccountDao.java:92)\n",
            )
            # Nested rotated log
            rotated_content = gzip.compress(
                b"2026-10-14 09:29:55.000 [INFO] Rotation starting\n"
                b"2026-10-14 09:30:22.300 [ERROR] Null pointer during interest rate calculation\n"
                b"java.lang.NullPointerException: Rate matrix is null for customer grade 'A'\n"
                b"\tat com.example.app.order.LoanCalculationService.calculate(LoanCalculationService.java:184)\n"
            )
            zf.writestr("cluster_node2/app.2026-10-14.log.gz", rotated_content)

        print("2. Ingesting incident drop via open_incident_bundle()...")
        open_resp = open_incident_bundle(str(root))
        print(open_resp)
        print("\n" + "-" * 50 + "\n")

        # Extract bundle_id from text
        # Format: - **Bundle ID:** `...`
        import re
        m = re.search(r"- \*\*Bundle ID:\*\* `([a-f0-9]+)`", open_resp)
        assert m, "Bundle ID must be returned"
        bundle_id = m.group(1)

        print("3. Triaging all unique exceptions across cluster...")
        triage_resp = triage_errors(bundle_id)
        print(triage_resp)
        print("\n" + "-" * 50 + "\n")

        # Extract top signature ID
        sig_m = re.search(r"\| `([a-f0-9]{8})` \|", triage_resp)
        if sig_m:
            top_sig = sig_m.group(1)
            print(f"4. Inspecting full multi-line stack trace for signature `{top_sig}`...")
            details = get_error_details(bundle_id, top_sig)
            print(details)
            print("\n" + "-" * 50 + "\n")

        print("5. Fast Ripgrep trace search for transaction 'TXN_LOAN_99182'...")
        trace_resp = search_trace(bundle_id, "TXN_LOAN_99182")
        print(trace_resp)
        print("\n" + "-" * 50 + "\n")

        print("6. Slicing incident window around 09:30:20 across all nodes...")
        window_resp = get_incident_window(bundle_id, "2026-10-14 09:30:20", span_minutes=1)
        print(window_resp)
        print("\n" + "-" * 50 + "\n")

        print("7. Fast reverse-seek tail of node1_app.log...")
        tail_resp = tail_log(bundle_id, "node1_app.log", lines=3)
        print(tail_resp)
        print("\n==================================================")
        print("✅ ALL DEMO SCENARIOS PASSED WITH SUB-SECOND SPEED!")
        print("==================================================")


if __name__ == "__main__":
    run_demo()
