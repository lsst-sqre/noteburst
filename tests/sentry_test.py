"""Tests for the Sentry SDK configuration.

These are regression tests for DM-55927. The bound they pin is
`noteburst.sentry.SENTRY_MAX_VALUE_LENGTH`, whose docstring explains why it
exists and what it costs.
"""

import importlib.util
import json
import sys
from collections.abc import Awaitable, Callable, Iterator
from typing import Any

import pytest
import safir.logging
import sentry_sdk
from rubin.nublado.client import MockJupyter, MockJupyterAction
from safir.sentry import before_send_handler
from safir.testing.sentry import (
    Captured,
    capture_events_fixture,
    sentry_init_fixture,
)
from sentry_sdk.utils import event_from_exception

from noteburst import __version__
from noteburst.exceptions import NbexecTaskError
from noteburst.sentry import SENTRY_MAX_VALUE_LENGTH, init_sentry
from noteburst.worker.functions.nbexec import nbexec
from noteburst.worker.identity import IdentityModel

SENTRY_INGEST_LIMIT = 1_048_576
"""Largest event Sentry's ingest API accepts, in bytes (1 MiB)."""

MAX_EVENT_SIZE = SENTRY_INGEST_LIMIT // 2
"""Largest acceptable serialized event.

Half of `SENTRY_INGEST_LIMIT`, so the test fails while there is still ample
headroom rather than at the point where real events start being dropped.
"""

MIN_IPYNB_SIZE = 100_000
"""Smallest notebook `_large_ipynb` may return, in bytes.

Several frames on the ``nbexec`` path each hold the whole notebook, so an
unbounded event is about nine times the size of the notebook and only grows
past `MAX_EVENT_SIZE` once the notebook is larger than roughly 60 KB. A filler
that silently shrank below that would leave the test passing whether or not
the values are bounded.
"""


def _large_ipynb(sample_ipynb: str) -> str:
    """Return a notebook large enough that unbounded serialization of the
    frame locals holding it overflows Sentry's event size limit.
    """
    notebook = json.loads(sample_ipynb)
    filler = [
        f"Filler line {i:04d} of a deliberately enormous markdown cell.\n"
        for i in range(2000)
    ]
    notebook["cells"].insert(
        1,
        {
            "cell_type": "markdown",
            "id": "9d4b2f16-0000-4000-8000-000000000000",
            "metadata": {},
            "source": filler,
        },
    )
    ipynb = json.dumps(notebook)
    assert len(ipynb.encode()) > MIN_IPYNB_SIZE
    return ipynb


def _capture_sentry_init(
    monkeypatch: pytest.MonkeyPatch,
) -> list[dict[str, Any]]:
    """Replace ``sentry_sdk.init`` with a recorder of its keyword arguments.

    Returns
    -------
    list of dict
        The keyword arguments of each call to ``sentry_sdk.init``, in order.
    """
    calls: list[dict[str, Any]] = []

    def fake_init(**kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(sentry_sdk, "init", fake_init)
    return calls


def _skip_logging_setup(*args: Any, **kwargs: Any) -> None:
    """Stand in for Safir's logging setup while an entrypoint re-executes."""


def _entrypoint_sentry_options(
    monkeypatch: pytest.MonkeyPatch, module_name: str
) -> dict[str, Any]:
    """Return the keyword arguments an entrypoint module passes to
    ``sentry_sdk.init`` when it is imported.

    Each entrypoint initializes Sentry as a module-level side effect, and
    some are already imported, with their init calls already spent, before
    any test runs. The module's file is therefore executed again here under a
    throwaway name, with ``sentry_sdk.init`` replaced by a recorder, so that
    neither the real `sys.modules` entry nor the live Sentry client is
    disturbed. The file is located without importing the real module, so a
    first import cannot add a second recorded call. Asserting on the live
    client instead would only ever describe whichever entrypoint the test
    session imported last.

    Safir's logging setup is skipped during the re-execution: run again in
    the middle of a session, it would replace the handlers of the
    ``noteburst`` and Uvicorn loggers and, through
    `logging.config.dictConfig`, close every handler in the process,
    including pytest's own.
    """
    spec = importlib.util.find_spec(module_name)
    assert spec is not None
    assert spec.origin is not None
    monkeypatch.setattr(
        safir.logging, "configure_logging", _skip_logging_setup
    )
    monkeypatch.setattr(
        safir.logging, "configure_uvicorn_logging", _skip_logging_setup
    )
    calls = _capture_sentry_init(monkeypatch)

    # The probe's dotted name keeps it inside the real package, so the
    # module's relative imports resolve against the already-imported
    # noteburst modules instead of re-executing them.
    probe_name = f"{module_name}__sentry_probe"
    probe_spec = importlib.util.spec_from_file_location(
        probe_name, spec.origin
    )
    assert probe_spec is not None
    assert probe_spec.loader is not None
    probe = importlib.util.module_from_spec(probe_spec)
    monkeypatch.setitem(sys.modules, probe_name, probe)
    probe_spec.loader.exec_module(probe)

    assert len(calls) == 1
    return calls[0]


async def _run_as_arq_job(
    job: Callable[..., Awaitable[Any]], ctx: dict[Any, Any], **kwargs: Any
) -> Any:
    """Run a worker function, reporting any exception it raises to Sentry
    the way arq's Sentry integration does.

    This mirrors ``_wrap_coroutine`` and ``_capture_exception`` in
    `sentry_sdk.integrations.arq`, which the worker gets automatically but
    which only take effect inside a running arq worker.
    """
    try:
        return await job(ctx, **kwargs)
    except Exception:
        event, hint = event_from_exception(
            sys.exc_info(),
            client_options=sentry_sdk.get_client().options,
            mechanism={"type": "arq", "handled": False},
        )
        sentry_sdk.capture_event(event, hint=hint)
        raise


def _iter_strings(value: Any) -> Iterator[str]:
    """Yield every string leaf of a serialized Sentry value."""
    match value:
        case str():
            yield value
        case dict():
            for item in value.values():
                yield from _iter_strings(item)
        case list() | tuple():
            for item in value:
                yield from _iter_strings(item)
        case _:
            pass


def _iter_frame_vars(event: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
    """Yield ``(function, variable, string)`` for every string in the
    serialized local variables of every stack frame of an event.
    """
    for exception in event.get("exception", {}).get("values", []):
        frames = exception.get("stacktrace", {}).get("frames", [])
        for frame in frames:
            function = frame.get("function", "<unknown>")
            for name, value in (frame.get("vars") or {}).items():
                for string in _iter_strings(value):
                    yield function, name, string


@pytest.fixture
def sentry_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set the Sentry environment variables Phalanx gives every process.

    `init_sentry` is a no-op without a DSN, so tests of what it configures
    need a fake one.
    """
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.example.com/1")
    monkeypatch.setenv("SENTRY_ENVIRONMENT", "pytest")


@pytest.fixture
def sentry_events(
    sentry_env: None, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Captured]:
    """Capture the events sent by a Sentry client that Noteburst's own
    `init_sentry` configured.

    With a fake DSN from ``sentry_env``, `init_sentry`'s call to
    ``sentry_sdk.init`` is routed to Safir's test initializer, which
    builds the client from exactly the options `init_sentry` passes and only
    supplies a transport that sends nothing. Nothing here re-states a limit,
    so if `init_sentry` stops bounding the values it serializes, the captured
    events stop being bounded too. The previous global client is restored
    afterwards, and the breadcrumbs recorded during the test are discarded.
    """
    with sentry_init_fixture() as sentry_init:
        monkeypatch.setattr(sentry_sdk, "init", sentry_init)
        init_sentry()
        try:
            yield capture_events_fixture(monkeypatch)()
        finally:
            # Breadcrumbs live on the isolation scope, which outlives the
            # client. Left in place, they would be attached to the events of
            # the next test that uses this fixture.
            sentry_sdk.get_isolation_scope().clear_breadcrumbs()


@pytest.mark.asyncio
async def test_nbexec_error_event_size_is_bounded(
    worker_context: dict[Any, Any],
    mock_jupyter: MockJupyter,
    sample_ipynb: str,
    sentry_events: Captured,
) -> None:
    """An nbexec failure for a large notebook is small enough for Sentry to
    accept.
    """
    identity: IdentityModel = worker_context["identity"]
    # The notebook execution endpoint returns a 500, so the error is raised
    # from inside the real Nublado client, by way of the frames that hold the
    # notebook on its way to JupyterLab.
    mock_jupyter.fail_on(identity.username, MockJupyterAction.RUN_NOTEBOOK)

    with pytest.raises(NbexecTaskError):
        await _run_as_arq_job(
            nbexec,
            worker_context,
            ipynb=_large_ipynb(sample_ipynb),
            enable_retry=False,
        )

    arq_events = [
        event
        for event in sentry_events.errors
        if any(
            value.get("mechanism", {}).get("type") == "arq"
            for value in event.get("exception", {}).get("values", [])
        )
    ]
    assert len(arq_events) == 1

    # The job failure is not the only event: Sentry's logging integration
    # also reports nbexec's own logger.exception call, with the same frames.
    # Either one would be dropped if it were too large.
    oversized = [
        (function, name, len(string.encode()))
        for event in sentry_events.errors
        for function, name, string in _iter_frame_vars(event)
        if len(string.encode()) > SENTRY_MAX_VALUE_LENGTH
    ]
    assert oversized == []

    event_sizes = [
        len(json.dumps(event).encode()) for event in sentry_events.errors
    ]
    assert max(event_sizes) < MAX_EVENT_SIZE


@pytest.mark.usefixtures("sentry_env")
@pytest.mark.parametrize(
    "module_name",
    [
        pytest.param("noteburst.main", id="api"),
        pytest.param("noteburst.worker.main", id="worker"),
        pytest.param("noteburst.periodic_metrics", id="periodic-metrics"),
    ],
)
def test_entrypoint_bounds_serialized_values(
    monkeypatch: pytest.MonkeyPatch, module_name: str
) -> None:
    """Every Noteburst process bounds the values it serializes.

    The bug this pins is asymmetric by nature: an entrypoint that stopped
    going through `init_sentry` would keep sending oversized events even
    though the other entrypoints, and the event-size test, still looked
    correct.
    """
    options = _entrypoint_sentry_options(monkeypatch, module_name)

    assert options.get("max_value_length") == SENTRY_MAX_VALUE_LENGTH
    assert options.get("before_send") is before_send_handler
    assert options.get("release") == __version__


def test_init_sentry_without_dsn_is_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without ``SENTRY_DSN``, `init_sentry` leaves Sentry uninitialized."""
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    calls = _capture_sentry_init(monkeypatch)

    init_sentry()

    assert calls == []
