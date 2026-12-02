"""Sentry integration helpers."""

from safir.sentry import initialize_sentry

from noteburst import __version__

__all__ = ["SENTRY_MAX_VALUE_LENGTH", "init_sentry"]

SENTRY_MAX_VALUE_LENGTH = 1024
"""Maximum length, in bytes, of a string serialized into a Sentry event.

sentry-sdk applies this bound to every string in an event, not only to the
local variables of stack frames. Values that the ``before_send`` handler adds
from a `~safir.slack.blockkit.SlackException` are added after serialization
and are not bounded.

The bound exists because sentry-sdk does not limit the length of values by
default (since 2.61.0) and Noteburst holds whole notebooks in the local
variables of several stack frames. An unbounded event for an error raised
while a large notebook is in those frames exceeds Sentry's 1 MiB event size
limit and is rejected, so the error is never reported. The cost is that every
long string in a Sentry event is cut off at this length.
"""


def init_sentry() -> None:
    """Initialize the Sentry SDK for a Noteburst process.

    The FastAPI app, the arq worker, and the periodic metrics job each call
    this at import time so that all three bound serialized values by
    `SENTRY_MAX_VALUE_LENGTH`. Everything else comes from Safir's
    `~safir.sentry.initialize_sentry`, including doing nothing when
    ``SENTRY_DSN`` is not set.
    """
    initialize_sentry(
        release=__version__, max_value_length=SENTRY_MAX_VALUE_LENGTH
    )
