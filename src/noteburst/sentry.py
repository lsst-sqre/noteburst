"""Sentry integration helpers."""

from safir.sentry import initialize_sentry

from noteburst import __version__

__all__ = ["SENTRY_MAX_VALUE_LENGTH", "init_sentry"]

SENTRY_MAX_VALUE_LENGTH = 1024
"""Maximum length, in bytes, of a string serialized into a Sentry event.

sentry-sdk applies this bound to every string in an event, not only to the
local variables of stack frames. Values that the ``before_send`` handler adds
from a `~safir.slack.blockkit.SlackException` are added after serialization
and are not bounded. The changelog entry for DM-55927 explains why the bound
exists and what it costs.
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
