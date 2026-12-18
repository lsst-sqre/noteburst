"""Sentry integration helpers."""

from typing import Any

from safir.sentry import initialize_sentry

from noteburst import __version__

__all__ = ["SENTRY_MAX_VALUE_LENGTH", "init_sentry"]

SENTRY_MAX_VALUE_LENGTH = 1024
"""Maximum length, in bytes, of a string serialized into a Sentry event.

sentry-sdk applies this bound to every string in an event. Values that the
``before_send`` handler adds from a `~safir.slack.blockkit.SlackException`
are added after serialization and are not bounded.

sentry-sdk does not limit the length of values by default. The bound was
added because Noteburst holds whole notebooks in the local variables of
several stack frames, and an event for an error raised while a large notebook
was in those frames exceeded Sentry's 1 MiB event size limit and was
rejected, so the error was never reported. Safir's
`~safir.sentry.initialize_sentry` no longer sends the values of local
variables at all, which removes that source of oversized events.

The bound is kept for the strings that are still sent. Noteburst's log
messages are JSON documents that include every value bound to the logger
and, for ``logger.exception``, the formatted traceback. Messages logged at
the error level become Sentry events, and messages at the info level and
above are attached to later events as breadcrumbs. Exception messages can
also be long; for the ``run_python`` task, they include the code that failed
and its error output. The cost is that every long string in a Sentry event
is cut off at this length.
"""


def init_sentry(**additional_kwargs: Any) -> None:
    """Initialize the Sentry SDK for a Noteburst process.

    The FastAPI app, the arq worker, and the periodic metrics job each call
    this at import time so that all three bound serialized values by
    `SENTRY_MAX_VALUE_LENGTH`. Everything else comes from Safir's
    `~safir.sentry.initialize_sentry`, including not sending the values of
    local variables and doing nothing when ``SENTRY_DSN`` is not set.

    Parameters
    ----------
    **additional_kwargs
        Additional arguments to pass to ``sentry_sdk.init``. Tests need this
        to use `~safir.testing.sentry.capture_sentry`.
    """
    initialize_sentry(
        release=__version__,
        max_value_length=SENTRY_MAX_VALUE_LENGTH,
        **additional_kwargs,
    )
