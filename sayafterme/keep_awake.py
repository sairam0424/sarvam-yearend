"""Keeps a free public copy from being put to sleep.

Render stops a free service after 15 minutes with no request, and the next visitor then
gets an error page while it starts. So while it runs, the public copy asks for its own
front page, which costs no credits. It does nothing on a person's own computer.
"""

import datetime
import logging
import threading
import urllib.request

from . import config

log = logging.getLogger("sayafterme")


def last_day(environ) -> datetime.date:
    """The last day to stay awake. A past date in KEEP_AWAKE_UNTIL turns it off."""
    value = environ.get(config.KEEP_AWAKE_NAME, "").strip()
    if not value:
        return config.KEEP_AWAKE_UNTIL
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        log.warning(
            "%s is not a date like 2027-01-15, so it is ignored", config.KEEP_AWAKE_NAME
        )
        return config.KEEP_AWAKE_UNTIL


def ask(url: str, opener=urllib.request.urlopen) -> bool:
    request = urllib.request.Request(url, method="HEAD")
    try:
        with opener(request, timeout=config.KEEP_AWAKE_TIMEOUT_S) as reply:
            return reply.status == 200
    except OSError:  # no network, or an error page: try again next time
        return False


def run(url: str, stop, until: datetime.date, today=datetime.date.today, ask=ask):
    """Ask now and then until `stop` is set or the last day has passed."""
    while not stop.wait(config.KEEP_AWAKE_EVERY_S):
        if today() > until:
            return
        if not ask(url):
            log.info("the keep-awake request was not answered")


def start(host: str, environ) -> threading.Event:
    """Start asking in the background. Setting the returned event stops it."""
    stop = threading.Event()
    threading.Thread(
        target=run,
        args=(f"https://{host}/", stop, last_day(environ)),
        name="keep-awake",
        daemon=True,
    ).start()
    return stop
