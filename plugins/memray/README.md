# Flyte Memray plugin

Profile a Flyte 2 task's Python and native memory allocations with
[Memray](https://bloomberg.github.io/memray/) and view the generated flame graph or table in the task report.

## Install

```bash
pip install flyteplugins-memray
```

The package must also be installed in the task image.

## Usage

```python
import flyte
from flyteplugins.memray import memray_profile

env = flyte.TaskEnvironment(name="memory-profile")


@memray_profile(reporter="flamegraph", trace_python_allocators=True)
@env.task
async def allocate(size: int) -> int:
    values = [bytearray(1024) for _ in range(size)]
    return len(values)
```

The profiling decorator must be above `@env.task`. It automatically enables the Flyte report and does not change
the task's inputs or outputs.

Useful options:

- `reporter="flamegraph"` or `"table"`.
- `reporter_args=["--leaks"]` passes arguments safely to the Memray reporter CLI.
- `native_traces=True` includes native C/C++ frames.
- `follow_fork=True` captures forked child processes.
- `attach_capture=True` attaches the capture directory as a downloadable trace output.
- `include_source=False` is the default and asks flamegraph reports not to embed source lines.
- `strict=True` makes profiler failures fail an otherwise successful task. The default is best-effort.

`memray_profiling` remains available as an alias for the Flyte 1 decorator name, but Flyte 2 decorator ordering is
still required.

Memray permits only one active tracker per process. Concurrent local or reusable-container invocations therefore
run unprofiled when another tracker is active. Remote task pods normally execute in separate processes.
