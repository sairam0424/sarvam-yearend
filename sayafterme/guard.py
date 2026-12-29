"""Limits for the public copy: who may call, how often, and how much it may spend.

None of this applies on a person's own computer. Money is counted before a call is made,
in a counter that survives restarts, and a call that was made is never given back. If the
counter cannot be reached, nothing is spent.
"""

import contextlib
import datetime
import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from . import config

log = logging.getLogger("sayafterme")

MICRO = 1_000_000  # one credit, in the whole numbers the counter adds up
# What a call is charged before it is made: above list price plus 18% tax.
RECORDING_COST = 400_000  # 0.40 credits: speech to text and both chat attempts
SPEECH_COST_PER_CHAR = 2_500  # 0.0025 credits for each character read aloud
# 0.30 credits to check one say-back: a clip of up to 30 seconds, the most Sarvam takes.
HEARD_COST = 300_000
# English letters and meanings: Translate lists at Rs 2 per 1,000 characters, and English
# letters come from the chat model, about half a paisa a line with its reply capped.
READING_COST_PER_CHAR = 2_500
# A rewrite's reply is capped (rewrite.MAX_TOKENS), and even a tiny line pays for a full one.
REWRITE_MIN_COST = 15_000
# The same for a post kit, which has a longer reply (postkit.MAX_TOKENS) and four lines in.
POSTKIT_MIN_COST = 60_000

DAY_KEY = "sayafterme:day:"
TOTAL_KEY = "sayafterme:total"
DAY_KEY_SECONDS = 2 * 86400
COUNTER_TIMEOUT_SECONDS = 5
MAX_BUCKETS = 10_000

# (how many calls, in how many seconds): for one visitor, then for everyone together.
RATES = {
    "lines": (((3, 60), (10, 86400)), (10, 60)),
    "speak": (((12, 60), (40, 86400)), (40, 60)),
    "heard": (((12, 60), (40, 86400)), (40, 60)),
    # English letters and line writing share the chat model's 60 a minute, and one
    # recording can ask it twice, so everyone together reads at most 40 a minute.
    "reading": (((16, 60), (48, 86400)), (40, 60)),
}

TOO_FAST = "That was a lot at once. Wait a minute and try again."
TOO_MANY_TODAY = "This connection has reached today's limit. Try again later."
CROWDED = "Many people are using this right now. Try again in a minute."
BUSY = "The demo is busy. Try again in a few seconds."
DAY_USED_UP = (
    "Today's free limit is used up. It resets at 5:30 in the morning, India time."
)
ALL_USED_UP = (
    "This demo's free limit is used up. You can still run it yourself: "
    "the project's README shows how."
)
PAUSED = (
    "The demo cannot check its spending limit right now, so it is paused. "
    "Try again later."
)
# Waiting a minute will not help with these, so the page does not offer to send again.
FINAL = (TOO_MANY_TODAY, DAY_USED_UP, ALL_USED_UP)


class Refused(Exception):
    """A request we will not serve, with a sentence for the person."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class StoreError(Exception):
    """The counter could not be read or added to."""


class SetupError(Exception):
    """The public copy is missing a setting, so it must not start."""


def post_once(url: str, body: bytes, headers: dict, timeout: float) -> bytes:
    request = urllib.request.Request(url, data=body, method="POST")
    for name, value in headers.items():
        # Unredirected: the token must never follow a redirect to another address.
        request.add_unredirected_header(name, value)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


class UpstashCounter:
    """Whole-number counters in an Upstash Redis database, over its REST address."""

    def __init__(self, url: str, token: str, send=post_once):
        self._url = url.rstrip("/") + "/pipeline"
        self._token = token
        self._send = send

    def add(self, key: str, amount: int, expire_seconds: int = 0) -> int:
        """Add `amount` to `key` and return the new total."""
        commands = [["INCRBY", key, str(amount)]]
        if expire_seconds:
            commands.append(["EXPIRE", key, str(expire_seconds)])
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }
        body = json.dumps(commands).encode()
        try:
            reply = self._send(self._url, body, headers, COUNTER_TIMEOUT_SECONDS)
            total = json.loads(reply)[0]["result"]
        except urllib.error.HTTPError as error:
            error.close()
            raise StoreError(f"HTTP {error.code}") from error
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
        ) as error:
            raise StoreError(type(error).__name__) from error
        if not isinstance(total, int):
            raise StoreError("no number in the counter's reply")
        return total


class RateLimiter:
    """Sliding windows kept in memory. A restart forgets them; the spending cap does not."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._calls = {}  # bucket -> the times of the calls it allowed
        self._lock = threading.Lock()

    def admit(self, rules: list):
        """Count the call, but only if every (bucket, limit, seconds, message) allows it."""
        with self._lock:
            now = self._clock()
            for bucket, limit, seconds, message in rules:
                times = self._calls.get(bucket, ())
                if sum(now - at < seconds for at in times) >= limit:
                    raise Refused(429, message)
            for bucket in {rule[0] for rule in rules}:
                longest = max(rule[2] for rule in rules if rule[0] == bucket)
                times = self._calls.get(bucket, ())
                self._calls[bucket] = (
                    *(at for at in times if now - at < longest),
                    now,
                )
            if len(self._calls) > MAX_BUCKETS:
                self._calls = {
                    bucket: times
                    for bucket, times in self._calls.items()
                    if now - times[-1] < 86400
                }


def rules_for(kind: str, visitor: str) -> list:
    own, everyone = RATES[kind]
    (burst, minute), (most, day) = own
    return [
        ((kind, visitor), burst, minute, TOO_FAST),
        ((kind, visitor), most, day, TOO_MANY_TODAY),
        ((kind, None), everyone[0], everyone[1], CROWDED),
    ]


class Guard:
    """Everything a call to Sarvam has to get past on the public copy."""

    def __init__(
        self,
        counter,
        daily_cap: int,
        total_cap: int,
        clock=time.time,
        monotonic=time.monotonic,
        slots: int = 8,
        slot_wait: float = 20,
    ):
        self.daily_cap = daily_cap
        self.total_cap = total_cap
        self._counter = counter
        self._clock = clock
        self._rates = RateLimiter(monotonic)
        self._slots = threading.BoundedSemaphore(slots)
        self._slot_wait = slot_wait
        self._secret = secrets.token_bytes(32)  # new at every start
        # What is known to be used up, so the counter is not asked again. A restart,
        # which changing a cap causes, forgets it.
        self._full_day = None
        self._all_used = False

    @contextlib.contextmanager
    def spend(self, kind: str, visitor: str, cost: int):
        """Allow one call costing `cost`, or raise Refused before anything is spent."""
        self._rates.admit(rules_for(kind, visitor))
        if not self._slots.acquire(timeout=self._slot_wait):
            raise Refused(503, BUSY)
        try:
            self._reserve(cost)
            yield
        finally:
            self._slots.release()

    def _reserve(self, cost: int):
        now = datetime.datetime.fromtimestamp(self._clock(), datetime.timezone.utc)
        day_key = (
            DAY_KEY + now.date().isoformat()
        )  # a day in UTC: 5:30 to 5:30 in India
        if self._all_used:
            raise Refused(429, ALL_USED_UP)
        if self._full_day == day_key:
            raise Refused(429, DAY_USED_UP)
        try:
            # The day first: a call refused for today must not touch the total.
            if self._counter.add(day_key, cost, DAY_KEY_SECONDS) > self.daily_cap:
                self._full_day = day_key
                self._give_back(cost, day_key)
                raise Refused(429, DAY_USED_UP)
            if self._counter.add(TOTAL_KEY, cost) > self.total_cap:
                self._all_used = True
                self._give_back(cost, day_key, TOTAL_KEY)
                raise Refused(429, ALL_USED_UP)
        except StoreError as error:
            log.error("the spending counter failed: %s", error)
            raise Refused(503, PAUSED) from error

    def _give_back(self, cost: int, *keys: str):
        """Take a refused call off the counter: nothing was spent on it."""
        for key in keys:
            try:
                self._counter.add(key, -cost)
            except StoreError as error:
                # Left counted, which only makes the caps stricter.
                log.error("the spending counter failed: %s", error)

    def _digest(self, message: str) -> str:
        data = message.encode("utf-8", "surrogatepass")
        return hmac.new(self._secret, data, hashlib.sha256).hexdigest()

    def sign(self, text: str, language: str) -> str:
        """Mark a line this server wrote, so that only such lines are read aloud."""
        return self._digest(f"line\n{language}\n{text}")

    def signed(self, token, text: str, language: str) -> bool:
        if not isinstance(token, str):
            return False
        given = token.encode("utf-8", "surrogatepass")
        return hmac.compare_digest(given, self.sign(text, language).encode())

    def tag(self, visitor: str) -> str:
        """A short fingerprint for the log, which must not hold addresses."""
        return self._digest(f"visitor\n{visitor}")[:8]


def proxy_address(header: str):
    """The address the proxy's header carries, or None if it carries none."""
    try:
        return ipaddress.ip_address(header.strip())
    except ValueError:
        return None


def visitor_address(header: str, peer: str) -> str:
    """One visitor: from the proxy's header, or else from the connection itself."""
    address = proxy_address(header)
    if address is None:
        address = ipaddress.ip_address(peer)
    if address.version == 4:
        return str(address)
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    # One home or phone gets a whole /64, so count it as one.
    return str(ipaddress.ip_network(f"{address}/64", strict=False))


@dataclass(frozen=True)
class PublicSite:
    """What makes a server the public copy: its address and its limits."""

    host: str
    origin: str
    guard: Guard


def _credits(environ, name: str, default: int) -> int:
    value = environ.get(name, "").strip() or str(default)
    if not (value.isascii() and value.isdigit()):
        raise SetupError(f"{name} must be a whole number of credits.")
    return int(value) * MICRO


def site_from(environ):
    """The public copy's settings, or None on a person's own computer."""
    host = environ.get(config.PUBLIC_HOST_NAME, "").strip()
    if not host:
        return None
    url = environ.get(config.STORE_URL_NAME, "").strip()
    token = environ.get(config.STORE_TOKEN_NAME, "").strip()
    why = "Without the counter nothing limits spending, so the app will not start."
    if not url.startswith("https://"):
        raise SetupError(
            f"Set {config.STORE_URL_NAME} to the counter's https:// address. {why}"
        )
    if not token:
        raise SetupError(f"Set {config.STORE_TOKEN_NAME}. {why}")
    limits = Guard(
        UpstashCounter(url, token),
        _credits(environ, config.DAILY_CAP_NAME, config.DAILY_CAP_CREDITS),
        _credits(environ, config.TOTAL_CAP_NAME, config.TOTAL_CAP_CREDITS),
    )
    return PublicSite(host, f"https://{host}", limits)
