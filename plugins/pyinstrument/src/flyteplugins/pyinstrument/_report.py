from __future__ import annotations

import asyncio
import html
import tempfile
from pathlib import Path
from typing import Optional

import flyte
import flyte.report as report
from flyte.io import Dir, File

from pyinstrument import Profiler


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


def generate_report(profiler: Profiler, directory: Path, *, resample_interval: Optional[float]) -> tuple[Path, Path]:
    report_path = directory / "pyinstrument.html"
    session_path = directory / "profile.pyisession"
    report_path.write_text(profiler.output_html(resample_interval=resample_interval), encoding="utf-8")
    profiler.last_session.save(session_path)
    return report_path, session_path


def _add_to_report(report_path: Path, max_inline_report_bytes: int) -> bool:
    size = report_path.stat().st_size
    title = "Pyinstrument CPU Profile"
    tab = report.get_tab(title)
    if size > max_inline_report_bytes:
        tab.log(
            f"<p>Pyinstrument report is {size:,} bytes, above the inline limit of "
            f"{max_inline_report_bytes:,} bytes. It is attached as a trace output.</p>"
        )
        return False
    tab.log(report_fragment(report_path.read_text(encoding="utf-8"), title=title))
    return True


def finalize_sync(
    profiler: Profiler,
    *,
    resample_interval: Optional[float],
    attach_session: bool,
    max_inline_report_bytes: int,
) -> None:
    with tempfile.TemporaryDirectory(prefix="flyte-pyinstrument-") as temp_dir:
        directory = Path(temp_dir)
        report_path, _ = generate_report(profiler, directory, resample_interval=resample_interval)
        inlined = _add_to_report(report_path, max_inline_report_bytes)
        report.flush()
        if attach_session:
            attach_profile_dir_sync(str(directory))
        elif not inlined:
            attach_html_report_sync(str(report_path))


async def finalize(
    profiler: Profiler,
    *,
    resample_interval: Optional[float],
    attach_session: bool,
    max_inline_report_bytes: int,
) -> None:
    with tempfile.TemporaryDirectory(prefix="flyte-pyinstrument-") as temp_dir:
        directory = Path(temp_dir)
        report_path, _ = await asyncio.to_thread(
            generate_report,
            profiler,
            directory,
            resample_interval=resample_interval,
        )
        inlined = _add_to_report(report_path, max_inline_report_bytes)
        await report.flush.aio()
        if attach_session:
            await attach_profile_dir(str(directory))
        elif not inlined:
            await attach_html_report(str(report_path))
