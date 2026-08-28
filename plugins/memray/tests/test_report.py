import subprocess
import sys
from pathlib import Path

import pytest

from flyteplugins.memray._report import generate_report, report_fragment, reporter_command


def test_reporter_command_is_shell_free_and_hides_source():
    command = reporter_command(
        "flamegraph",
        Path("/tmp/a capture.bin"),
        Path("/tmp/a report.html"),
        ["--leaks"],
        include_source=False,
    )

    assert command[:4] == [sys.executable, "-m", "memray", "flamegraph"]
    assert "--leaks" in command
    assert "--confidential-files=all" in command
    assert command[-1] == "/tmp/a capture.bin"


def test_report_fragment_escapes_full_document():
    fragment = report_fragment('<html><script>window.x="quoted"</script></html>', title="Memray")

    assert fragment.startswith('<iframe title="Memray"')
    assert "<script>" not in fragment
    assert "&lt;script&gt;" in fragment
    assert "&quot;quoted&quot;" in fragment


def test_generate_report_surfaces_stderr(monkeypatch, tmp_path):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 2, stdout="", stderr="bad capture"),
    )

    with pytest.raises(RuntimeError, match="bad capture"):
        generate_report("table", tmp_path / "capture.bin", tmp_path / "report.html", [], include_source=True)
