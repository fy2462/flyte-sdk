from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import flyte
import pytest

import flyteplugins.pyinstrument._decorator as decorator_module
from flyteplugins.pyinstrument import pyinstrument_profile, pyinstrument_profiling


class FakeProfiler:
    def __init__(self):
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


def install_fake_profiler(monkeypatch):
    profiler = FakeProfiler()
    monkeypatch.setattr(decorator_module, "_profiler", lambda **kwargs: profiler)
    return profiler


def test_rejects_plain_function():
    with pytest.raises(TypeError, match="must be applied above"):

        @pyinstrument_profile()
        def plain():
            return None


def test_rejects_bad_options():
    with pytest.raises(ValueError, match="interval"):
        pyinstrument_profile(interval=0)
    with pytest.raises(ValueError, match="async_mode"):
        pyinstrument_profile(async_mode="invalid")
    with pytest.raises(ValueError, match="resample_interval"):
        pyinstrument_profile(resample_interval=0)


def test_sync_task_profiles_and_preserves_result(monkeypatch):
    profiler = install_fake_profiler(monkeypatch)
    finalize = Mock()
    monkeypatch.setattr(decorator_module._report, "finalize_sync", finalize)
    env = flyte.TaskEnvironment(name="pyinstrument-sync")

    @pyinstrument_profile(resample_interval=0.01)
    @env.task
    def task(value: int) -> int:
        return value + 1

    assert task.report is True
    assert task.func(4) == 5
    assert profiler.started is True
    assert profiler.stopped is True
    finalize.assert_called_once()


@pytest.mark.asyncio
async def test_async_task_profiles_and_preserves_result(monkeypatch):
    install_fake_profiler(monkeypatch)
    finalize = AsyncMock()
    monkeypatch.setattr(decorator_module._report, "finalize", finalize)
    env = flyte.TaskEnvironment(name="pyinstrument-async")

    @pyinstrument_profile(async_mode="strict")
    @env.task
    async def task(value: int) -> int:
        return value + 1

    assert await task.func(4) == 5
    finalize.assert_awaited_once()


def test_body_exception_is_not_masked(monkeypatch):
    install_fake_profiler(monkeypatch)
    finalize = Mock(side_effect=RuntimeError("report failed"))
    monkeypatch.setattr(decorator_module._report, "finalize_sync", finalize)
    env = flyte.TaskEnvironment(name="pyinstrument-error")

    @pyinstrument_profile(strict=True)
    @env.task
    def task() -> None:
        raise ValueError("body failed")

    with pytest.raises(ValueError, match="body failed"):
        task.func()
    finalize.assert_called_once()


def test_enabled_false_and_alias():
    env = flyte.TaskEnvironment(name="pyinstrument-disabled")

    @env.task
    def task() -> int:
        return 1

    assert pyinstrument_profile(enabled=False)(task) is task
    assert pyinstrument_profiling is pyinstrument_profile
