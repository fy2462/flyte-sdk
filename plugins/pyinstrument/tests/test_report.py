from __future__ import annotations

import time
from unittest.mock import Mock

from pyinstrument import Profiler

from flyteplugins.pyinstrument import _report


def recorded_profiler() -> Profiler:
    profiler = Profiler(interval=0.0001)
    profiler.start()
    deadline = time.perf_counter() + 0.01
    while time.perf_counter() < deadline:
        sum(value * value for value in range(100))
    profiler.stop()
    return profiler


def test_generate_real_html_and_session(tmp_path):
    report_path, session_path = _report.generate_report(recorded_profiler(), tmp_path, resample_interval=None)

    assert report_path.read_text(encoding="utf-8").lstrip().startswith("<!DOCTYPE html>")
    assert report_path.stat().st_size > 1_000
    assert session_path.stat().st_size > 0


def test_report_fragment_escapes_full_document():
    fragment = _report.report_fragment('<html><script>window.x="quoted"</script></html>', title="Pyinstrument")

    assert fragment.startswith('<iframe title="Pyinstrument"')
    assert "<script>" not in fragment
    assert "&lt;script&gt;" in fragment
    assert "&quot;quoted&quot;" in fragment


def test_large_report_is_not_inlined(monkeypatch, tmp_path):
    report_path = tmp_path / "large.html"
    report_path.write_text("x" * 100, encoding="utf-8")
    tab = Mock()
    monkeypatch.setattr(_report.report, "get_tab", lambda title: tab)

    assert _report._add_to_report(report_path, max_inline_report_bytes=10) is False
    tab.log.assert_called_once()
