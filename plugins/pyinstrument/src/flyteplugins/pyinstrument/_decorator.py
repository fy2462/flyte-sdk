from __future__ import annotations

import functools
import logging
import threading
from inspect import iscoroutinefunction
from typing import Any, Callable, Literal, Optional, TypeVar, cast

from flyte._task import AsyncFunctionTaskTemplate

from pyinstrument import Profiler

from . import _report

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])
AsyncMode = Literal["enabled", "disabled", "strict"]
_PROFILER_LOCK = threading.Lock()


def _handle_profile_error(message: str, error: BaseException, *, strict: bool, body_failed: bool = False) -> None:
    if strict and not body_failed:
        raise error
    logger.warning("%s: %s", message, error, exc_info=(type(error), error, error.__traceback__))


def _profiler(*, interval: float, async_mode: AsyncMode, use_timing_thread: Optional[bool]) -> Profiler:
    return Profiler(interval=interval, async_mode=async_mode, use_timing_thread=use_timing_thread)


def pyinstrument_profile(
    _task: Optional[F] = None,
    *,
    interval: float = 0.001,
    async_mode: AsyncMode = "enabled",
    use_timing_thread: Optional[bool] = None,
    resample_interval: Optional[float] = None,
    attach_session: bool = False,
    max_inline_report_bytes: int = 10 * 1024 * 1024,
    enabled: bool = True,
    strict: bool = False,
) -> F:
    """Profile a Flyte task with Pyinstrument and add interactive HTML to its Flyte report."""
    if interval <= 0:
        raise ValueError("interval must be greater than zero")
    if async_mode not in ("enabled", "disabled", "strict"):
        raise ValueError(f"Unsupported Pyinstrument async_mode {async_mode!r}")
    if resample_interval is not None and resample_interval <= 0:
        raise ValueError("resample_interval must be greater than zero")
    if max_inline_report_bytes <= 0:
        raise ValueError("max_inline_report_bytes must be greater than zero")

    def decorator(task: F) -> F:
        if not isinstance(task, AsyncFunctionTaskTemplate):
            raise TypeError("@pyinstrument_profile must be applied above a Flyte @env.task decorator")
        if not enabled:
            return task

        task.report = True
        original_fn = task.func

        def make_profiler() -> Profiler:
            return _profiler(interval=interval, async_mode=async_mode, use_timing_thread=use_timing_thread)

        if iscoroutinefunction(original_fn):

            @functools.wraps(original_fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                if not _PROFILER_LOCK.acquire(blocking=False):
                    logger.warning("another Pyinstrument profiler is active in this process; running task unprofiled")
                    return await original_fn(*args, **kwargs)
                try:
                    profiler = make_profiler()
                    try:
                        profiler.start()
                    except Exception as e:
                        _handle_profile_error("failed to start Pyinstrument profiler", e, strict=strict)
                        return await original_fn(*args, **kwargs)

                    body_failed = False
                    try:
                        result = await original_fn(*args, **kwargs)
                    except BaseException:
                        body_failed = True
                        raise
                    finally:
                        stopped = False
                        try:
                            profiler.stop()
                            stopped = True
                        except Exception as e:
                            _handle_profile_error(
                                "failed to stop Pyinstrument profiler", e, strict=strict, body_failed=body_failed
                            )
                        if stopped:
                            try:
                                await _report.finalize(
                                    profiler,
                                    resample_interval=resample_interval,
                                    attach_session=attach_session,
                                    max_inline_report_bytes=max_inline_report_bytes,
                                )
                            except Exception as e:
                                _handle_profile_error(
                                    "failed to finalize Pyinstrument report", e, strict=strict, body_failed=body_failed
                                )
                    return result
                finally:
                    _PROFILER_LOCK.release()

            task.func = async_wrapper
        else:

            @functools.wraps(original_fn)
            def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
                if not _PROFILER_LOCK.acquire(blocking=False):
                    logger.warning("another Pyinstrument profiler is active in this process; running task unprofiled")
                    return original_fn(*args, **kwargs)
                try:
                    profiler = make_profiler()
                    try:
                        profiler.start()
                    except Exception as e:
                        _handle_profile_error("failed to start Pyinstrument profiler", e, strict=strict)
                        return original_fn(*args, **kwargs)

                    body_failed = False
                    try:
                        result = original_fn(*args, **kwargs)
                    except BaseException:
                        body_failed = True
                        raise
                    finally:
                        stopped = False
                        try:
                            profiler.stop()
                            stopped = True
                        except Exception as e:
                            _handle_profile_error(
                                "failed to stop Pyinstrument profiler", e, strict=strict, body_failed=body_failed
                            )
                        if stopped:
                            try:
                                _report.finalize_sync(
                                    profiler,
                                    resample_interval=resample_interval,
                                    attach_session=attach_session,
                                    max_inline_report_bytes=max_inline_report_bytes,
                                )
                            except Exception as e:
                                _handle_profile_error(
                                    "failed to finalize Pyinstrument report", e, strict=strict, body_failed=body_failed
                                )
                    return result
                finally:
                    _PROFILER_LOCK.release()

            task.func = sync_wrapper
        return cast(F, task)

    if _task is None:
        return cast(F, decorator)
    return decorator(_task)


pyinstrument_profiling = pyinstrument_profile
