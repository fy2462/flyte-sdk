from __future__ import annotations

import asyncio
import html
import logging
import subprocess
import sys
from pathlib import Path
from typing import Sequence

import flyte
from flyte.io import Dir, File

logger = logging.getLogger(__name__)


def reporter_command(
    reporter: str,
    capture_path: Path,
    report_path: Path,
    reporter_args: Sequence[str],
    *,
    include_source: bool,
) -> list[str]:
    args = list(reporter_args)
    if (
        reporter == "flamegraph"
        and not include_source
        and not any(arg.startswith("--confidential-files") for arg in args)
    ):
        args.append("--confidential-files=all")
    return [
        sys.executable,
        "-m",
        "memray",
        reporter,
        "-o",
        str(report_path),
        *args,
        str(capture_path),
    ]


def generate_report(
    reporter: str,
    capture_path: Path,
    report_path: Path,
    reporter_args: Sequence[str],
    *,
    include_source: bool,
) -> None:
    completed = subprocess.run(
        reporter_command(reporter, capture_path, report_path, reporter_args, include_source=include_source),
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or f"exit status {completed.returncode}"
        raise RuntimeError(f"Memray {reporter} reporter failed: {detail}")


def report_fragment(content: str, *, title: str) -> str:
    escaped = html.escape(content, quote=True)
    return (
        f'<iframe title="{html.escape(title, quote=True)}" sandbox="allow-scripts allow-downloads" '
        f'srcdoc="{escaped}" style="width:100%;height:900px;border:0"></iframe>'
    )


@flyte.trace
async def attach_profile_dir(path: str) -> Dir:
    return await Dir.from_local(path)


@flyte.trace
def attach_profile_dir_sync(path: str) -> Dir:
    return Dir.from_local_sync(path)


@flyte.trace
async def attach_html_report(path: str) -> File:
    return await File.from_local(path)


@flyte.trace
def attach_html_report_sync(path: str) -> File:
    return File.from_local_sync(path)


def _add_to_report(report_path: Path, reporter: str, max_inline_report_bytes: int) -> bool:
    size = report_path.stat().st_size
    title = f"Memray {reporter.capitalize()}"
    tab = flyte.report.get_tab(title)
    if size > max_inline_report_bytes:
        tab.log(
            f"<p>Memray report is {size:,} bytes, above the inline limit of "
            f"{max_inline_report_bytes:,} bytes. It is attached as a trace output.</p>"
        )
        return False
    tab.log(report_fragment(report_path.read_text(encoding="utf-8"), title=title))
    return True


def finalize_sync(
    directory: Path,
    capture_path: Path,
    *,
    reporter: str,
    reporter_args: Sequence[str],
    include_source: bool,
    attach_capture: bool,
    max_inline_report_bytes: int,
) -> None:
    report_path = directory / f"{reporter}.html"
    generate_report(reporter, capture_path, report_path, reporter_args, include_source=include_source)
    inlined = _add_to_report(report_path, reporter, max_inline_report_bytes)
    flyte.report.flush()
    if attach_capture:
        attach_profile_dir_sync(str(directory))
    elif not inlined:
        attach_html_report_sync(str(report_path))


async def finalize(
    directory: Path,
    capture_path: Path,
    *,
    reporter: str,
    reporter_args: Sequence[str],
    include_source: bool,
    attach_capture: bool,
    max_inline_report_bytes: int,
) -> None:
    report_path = directory / f"{reporter}.html"
    await asyncio.to_thread(
        generate_report,
        reporter,
        capture_path,
        report_path,
        reporter_args,
        include_source=include_source,
    )
    inlined = _add_to_report(report_path, reporter, max_inline_report_bytes)
    await flyte.report.flush.aio()
    if attach_capture:
        await attach_profile_dir(str(directory))
    elif not inlined:
        await attach_html_report(str(report_path))
