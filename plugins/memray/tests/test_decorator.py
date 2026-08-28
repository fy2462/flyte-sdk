from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import flyte
import pytest

import flyteplugins.memray._decorator as decorator_module
from flyteplugins.memray import memray_profile, memray_profiling


class FakeTracker:
    def __init__(self, capture_path):
        self.capture_path = capture_path

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.capture_path.write_bytes(b"capture")


def install_fake_tracker(monkeypatch):
    monkeypatch.setattr(
        decorator_module,
        "_tracker",
        lambda capture_path, **kwargs: FakeTracker(capture_path),
    )


def test_rejects_plain_function():
    with pytest.raises(TypeError, match="must be applied above"):

        @memray_profile()
        def plain():
            return None


def test_rejects_bad_options():
    with pytest.raises(ValueError, match="Unsupported"):
        memray_profile(reporter="summary")
    with pytest.raises(TypeError, match="sequence of strings"):
        memray_profile(reporter_args="--leaks")


def test_sync_task_profiles_and_preserves_result(monkeypatch):
    install_fake_tracker(monkeypatch)
    finalize = Mock()
    monkeypatch.setattr(decorator_module._report, "finalize_sync", finalize)
    env = flyte.TaskEnvironment(name="memray-sync")

    @memray_profile(reporter="table")
    @env.task
    def task(value: int) -> int:
        return value + 1

    assert task.report is True
    assert task.func(4) == 5
    finalize.assert_called_once()


@pytest.mark.asyncio
async def test_async_task_profiles_and_preserves_result(monkeypatch):
    install_fake_tracker(monkeypatch)
    finalize = AsyncMock()
    monkeypatch.setattr(decorator_module._report, "finalize", finalize)
    env = flyte.TaskEnvironment(name="memray-async")

    @memray_profile()
    @env.task
    async def task(value: int) -> int:
        return value + 1

    assert await task.func(4) == 5
    finalize.assert_awaited_once()


def test_body_exception_is_not_masked(monkeypatch):
    install_fake_tracker(monkeypatch)
    finalize = Mock(side_effect=RuntimeError("report failed"))
    monkeypatch.setattr(decorator_module._report, "finalize_sync", finalize)
    env = flyte.TaskEnvironment(name="memray-error")

    @memray_profile(strict=True)
    @env.task
    def task() -> None:
        raise ValueError("body failed")

    with pytest.raises(ValueError, match="body failed"):
        task.func()
    finalize.assert_called_once()


def test_enabled_false_and_v1_alias():
    env = flyte.TaskEnvironment(name="memray-disabled")

    @env.task
    def task() -> int:
        return 1

    assert memray_profile(enabled=False)(task) is task
    assert memray_profiling is memray_profile
