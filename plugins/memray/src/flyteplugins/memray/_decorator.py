from __future__ import annotations

import functools
import logging
import sys
import tempfile
import threading
from inspect import iscoroutinefunction
from pathlib import Path
from typing import Any, Callable, Literal, Optional, Sequence, TypeVar, cast

from flyte._task import AsyncFunctionTaskTemplate

import memray

from . import _report

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])
Reporter = Literal["flamegraph", "table"]
_TRACKER_LOCK = threading.Lock()


def _tracker(
    capture_path: Path,
    *,
    native_traces: bool,
    trace_python_allocators: bool,
    follow_fork: bool,
    memory_interval_ms: int,
    buffered: bool,
):
    destination = memray.FileDestination(capture_path, buffered=buffered)
    return memray.Tracker(
        destination=destination,
        native_traces=native_traces,
        trace_python_allocators=trace_python_allocators,
        follow_fork=follow_fork,
        memory_interval_ms=memory_interval_ms,
    )


def _handle_profile_error(message: str, error: BaseException, *, strict: bool, body_failed: bool = False) -> None:
    if strict and not body_failed:
        raise error
    logger.warning("%s: %s", message, error, exc_info=(type(error), error, error.__traceback__))


def memray_profile(
    _task: Optional[F] = None,
    *,
    reporter: Reporter = "flamegraph",
    reporter_args: Sequence[str] = (),
    native_traces: bool = False,
    trace_python_allocators: bool = False,
    follow_fork: bool = False,
    memory_interval_ms: int = 10,
    buffered: bool = False,
    attach_capture: bool = False,
    max_inline_report_bytes: int = 10 * 1024 * 1024,
    include_source: bool = False,
    enabled: bool = True,
    strict: bool = False,
) -> F:
    """Profile a Flyte task with Memray and add the result to its Flyte report."""
    if reporter not in ("flamegraph", "table"):
        raise ValueError(f"Unsupported Memray HTML reporter {reporter!r}")
    if memory_interval_ms <= 0:
        raise ValueError("memory_interval_ms must be greater than zero")
    if max_inline_report_bytes <= 0:
        raise ValueError("max_inline_report_bytes must be greater than zero")
    if isinstance(reporter_args, str) or not all(isinstance(arg, str) for arg in reporter_args):
        raise TypeError("reporter_args must be a sequence of strings")

    def decorator(task: F) -> F:
        if not isinstance(task, AsyncFunctionTaskTemplate):
            raise TypeError("@memray_profile must be applied above a Flyte @env.task decorator")
        if not enabled:
            return task

        task.report = True
        original_fn = task.func

        def make_tracker(capture_path: Path):
            return _tracker(
                capture_path,
                native_traces=native_traces,
                trace_python_allocators=trace_python_allocators,
                follow_fork=follow_fork,
                memory_interval_ms=memory_interval_ms,
                buffered=buffered,
            )

        if iscoroutinefunction(original_fn):

            @functools.wraps(original_fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                if not _TRACKER_LOCK.acquire(blocking=False):
                    logger.warning("another Memray tracker is active in this process; running task unprofiled")
                    return await original_fn(*args, **kwargs)
                try:
                    with tempfile.TemporaryDirectory(prefix="flyte-memray-") as temp_dir:
                        directory = Path(temp_dir)
                        capture_path = directory / "capture.bin"
                        tracker = make_tracker(capture_path)
                        try:
                            tracker.__enter__()
                        except Exception as e:
                            _handle_profile_error("failed to start Memray tracker", e, strict=strict)
                            return await original_fn(*args, **kwargs)

                        body_failed = False
                        try:
                            result = await original_fn(*args, **kwargs)
                        except BaseException:
                            body_failed = True
                            raise
                        finally:
                            exc_info = sys.exc_info()
                            try:
                                tracker.__exit__(*exc_info)
                            except Exception as e:
                                _handle_profile_error(
                                    "failed to stop Memray tracker", e, strict=strict, body_failed=body_failed
                                )
                            if capture_path.exists():
                                try:
                                    await _report.finalize(
                                        directory,
                                        capture_path,
                                        reporter=reporter,
                                        reporter_args=reporter_args,
                                        include_source=include_source,
                                        attach_capture=attach_capture,
                                        max_inline_report_bytes=max_inline_report_bytes,
                                    )
                                except Exception as e:
                                    _handle_profile_error(
                                        "failed to finalize Memray report", e, strict=strict, body_failed=body_failed
                                    )
                        return result
                finally:
                    _TRACKER_LOCK.release()

            task.func = async_wrapper
        else:

            @functools.wraps(original_fn)
            def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
                if not _TRACKER_LOCK.acquire(blocking=False):
                    logger.warning("another Memray tracker is active in this process; running task unprofiled")
                    return original_fn(*args, **kwargs)
                try:
                    with tempfile.TemporaryDirectory(prefix="flyte-memray-") as temp_dir:
                        directory = Path(temp_dir)
                        capture_path = directory / "capture.bin"
                        tracker = make_tracker(capture_path)
                        try:
                            tracker.__enter__()
                        except Exception as e:
                            _handle_profile_error("failed to start Memray tracker", e, strict=strict)
                            return original_fn(*args, **kwargs)

                        body_failed = False
                        try:
                            result = original_fn(*args, **kwargs)
                        except BaseException:
                            body_failed = True
                            raise
                        finally:
                            exc_info = sys.exc_info()
                            try:
                                tracker.__exit__(*exc_info)
                            except Exception as e:
                                _handle_profile_error(
                                    "failed to stop Memray tracker", e, strict=strict, body_failed=body_failed
                                )
                            if capture_path.exists():
                                try:
                                    _report.finalize_sync(
                                        directory,
                                        capture_path,
                                        reporter=reporter,
                                        reporter_args=reporter_args,
                                        include_source=include_source,
                                        attach_capture=attach_capture,
                                        max_inline_report_bytes=max_inline_report_bytes,
                                    )
                                except Exception as e:
                                    _handle_profile_error(
                                        "failed to finalize Memray report", e, strict=strict, body_failed=body_failed
                                    )
                        return result
                finally:
                    _TRACKER_LOCK.release()

            task.func = sync_wrapper
        return cast(F, task)

    if _task is None:
        return cast(F, decorator)
    return decorator(_task)


memray_profiling = memray_profile
