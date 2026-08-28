# Flyte Pyinstrument plugin

Profile a Flyte 2 task's Python execution with Pyinstrument and view the interactive CPU/wall-clock profile in the
task report. Pyinstrument is a statistical profiler, so it adds substantially less overhead than call tracing.

## Install

```bash
pip install flyteplugins-pyinstrument
```

The package must also be installed in the task image.

## Usage

```python
import flyte
from flyteplugins.pyinstrument import pyinstrument_profile

env = flyte.TaskEnvironment(name="cpu-profile")


@pyinstrument_profile(interval=0.001, async_mode="enabled")
@env.task
async def process(items: list[int]) -> int:
    return sum(value * value for value in items)
```

The profiling decorator must be above `@env.task`. It enables the Flyte report without changing task inputs or
outputs.

Useful options:

- `interval=0.001` controls the minimum sampling interval in seconds.
- `async_mode="enabled"`, `"strict"`, or `"disabled"` controls attribution across async contexts.
- `use_timing_thread=True` moves timing into a helper thread when signal-based timing is unsuitable.
- `resample_interval` reduces report detail and size during rendering without changing collection frequency.
- `attach_session=True` attaches the HTML and `.pyisession` files for later analysis.
- `strict=True` makes profiler failures fail an otherwise successful task. The default is best-effort.

`pyinstrument_profiling` is an alias for teams that prefer the same naming style as the Flyte 1 Memray decorator.

Pyinstrument measures wall-clock time, including I/O and waits. Use an out-of-process sampler such as py-spy when a
strict CPU-time flame graph, native stack sampling, or profiling an already-running process is required.
