"""Source primitives, the vendor error taxonomy, and symbol normalization.

Vendor error taxonomy
---------------------
``SourceError`` stays the base of the hierarchy, so every existing
``except SourceError`` call site keeps catching everything it used to::

    SourceError                     (alias: VendorError)
    |- NoMarketDataError            no usable rows (empty result OR stale data)
    |- VendorRateLimitError         transient throttle -> skip to the next vendor
    |- VendorNotConfiguredError     missing API key/config -> vendor unavailable

The design principle: **the number of exception types equals the number of
distinct caller reactions, not the number of human-describable causes.** An
empty payload and a stale payload are two causes but one reaction -- the caller
must not emit an empty string into the data channel and pretend it analysed
something -- so they share ``NoMarketDataError`` and differ only in the
free-text ``detail``. Adding a type is justified only when a caller would write
a genuinely different ``except`` branch for it.

``VendorNotConfiguredError`` also inherits ``ValueError`` so callers that
already catch ``ValueError`` for missing configuration keep working.

Symbol normalization
--------------------
``normalize_symbol`` maps broker / TradingView / MT5 style symbols onto the
vendor (Yahoo) convention -- ``XAUUSD+`` -> ``GC=F``, ``EURUSD`` -> ``EURUSD=X``,
``US500`` -> ``^GSPC`` -- because passing the raw broker symbol to the vendor
returns an empty result that agents would otherwise receive as free text.
A symbol that cannot be resolved is **not** an error: it is returned unchanged.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from abc import ABC, abstractmethod
from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class SourceError(Exception):
    """Base for any condition where a source cannot return normalized data."""


# Readability alias -- the taxonomy is about vendors, the base name is historic.
VendorError = SourceError


class NoMarketDataError(SourceError):
    """A vendor returned no usable rows for a symbol (empty result or stale data).

    Carries the symbol the caller requested, the canonical symbol the vendor was
    actually queried with, and a free-text ``detail``, so callers can build a
    clear message instead of emitting an empty payload into the data channel.

    ``vendor_cost_usd`` is paid-vendor spend already incurred before the vendor
    came back empty (an Exa search that found nothing still costs credits), so
    the orchestrator can meter it even though no items are returned.
    """

    def __init__(
        self,
        symbol: str,
        canonical: str | None = None,
        detail: str = "",
        *,
        vendor_cost_usd: float = 0.0,
    ) -> None:
        self.symbol = symbol
        self.canonical = canonical or symbol
        self.detail = detail
        self.vendor_cost_usd = vendor_cost_usd
        message = f"No market data for {symbol!r}"
        if canonical and canonical != symbol:
            message += f" (queried as {canonical!r})"
        if detail:
            message += f": {detail}"
        super().__init__(message)


class VendorRateLimitError(SourceError):
    """A vendor throttled the request; the caller should skip to the next vendor."""


class VendorNotConfiguredError(SourceError, ValueError):
    """A vendor was selected but its API key/configuration is missing.

    Also a ``ValueError`` so existing callers catching ``ValueError`` keep
    working while newer callers can treat it as "vendor unavailable".
    """


_THROTTLE_STATUS_CODES = frozenset({429})


def raise_for_throttle(
    response: Any,
    *,
    vendor: str,
    symbol: str | None = None,
    statuses: frozenset[int] | None = None,
) -> None:
    """Raise ``VendorRateLimitError`` when ``response`` is a documented throttle.

    Duck-typed on ``status_code`` so it works with any HTTP client response.
    ``statuses`` overrides the default (429) for vendors that throttle with a
    different code -- SEC EDGAR answers excessive traffic with 403.
    """
    status = getattr(response, "status_code", None)
    if status in (statuses or _THROTTLE_STATUS_CODES):
        target = f" for {symbol}" if symbol else ""
        msg = f"{vendor} rate-limited (HTTP {status}){target}"
        raise VendorRateLimitError(msg)


def stub_reason_for(exc: BaseException) -> str:
    """Map an exception onto a short, stable ``stub_reason`` tag.

    Keeps the *cause* legible in the emitted payload even while the caller's
    reaction (fall back to a labelled stub) stays the same.
    """
    if isinstance(exc, NoMarketDataError):
        return "no_market_data"
    if isinstance(exc, VendorRateLimitError):
        return "vendor_rate_limited"
    if isinstance(exc, VendorNotConfiguredError):
        return "vendor_not_configured"
    return "network_unavailable"


# --------------------------------------------------------------------------
# Symbol normalization
# --------------------------------------------------------------------------

# ISO-4217 codes common enough to appear in retail forex pairs. A bare
# six-letter symbol whose halves are BOTH in this set is a spot forex pair and
# takes Yahoo's ``=X`` suffix.
_FOREX_CURRENCIES = frozenset(
    {
        "USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD",
        "CNY", "CNH", "HKD", "SGD", "SEK", "NOK", "DKK", "PLN",
        "MXN", "ZAR", "TRY", "INR", "KRW", "BRL", "RUB", "THB",
    }
)  # fmt: skip

# Crypto bases brokers quote against USD/USDT/USDC without a separator.
_CRYPTO_BASES = frozenset(
    {"BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "LTC", "BCH", "DOT", "AVAX", "LINK"}
)

# Yahoo lists only ``<BASE>-USD``, not the stablecoin pairs. Longest first so
# ``USDT``/``USDC`` match before the ``USD`` substring.
_CRYPTO_QUOTES = ("USDT", "USDC", "USD")

# Instruments whose broker symbol does not map by rule. Metals/energy resolve to
# their front-month future; index CFD names resolve to the Yahoo index symbol.
# Extend by adding a row -- no call site changes required.
_SYMBOL_ALIASES = {
    # Precious metals (spot names -> COMEX/NYMEX futures)
    "XAUUSD": "GC=F", "XAU": "GC=F", "GOLD": "GC=F",
    "XAGUSD": "SI=F", "XAG": "SI=F", "SILVER": "SI=F",
    "XPTUSD": "PL=F", "XPDUSD": "PA=F",
    # Energy
    "WTICOUSD": "CL=F", "USOIL": "CL=F", "WTI": "CL=F",
    "BCOUSD": "BZ=F", "UKOIL": "BZ=F", "BRENT": "BZ=F",
    "NATGAS": "NG=F", "XNGUSD": "NG=F",
    "COPPER": "HG=F", "XCUUSD": "HG=F",
    # Index CFDs -> Yahoo index symbols
    "SPX500": "^GSPC", "US500": "^GSPC", "SPX": "^GSPC",
    "NAS100": "^NDX", "US100": "^NDX", "USTEC": "^NDX",
    "US30": "^DJI", "DJI30": "^DJI", "WS30": "^DJI",
    "GER40": "^GDAXI", "GER30": "^GDAXI", "DE40": "^GDAXI",
    "UK100": "^FTSE", "JP225": "^N225", "JPN225": "^N225",
    "FRA40": "^FCHI", "EU50": "^STOXX50E", "HK50": "^HSI",
}  # fmt: skip

# Characters a vendor-native symbol may contain once resolved. ``&`` is real in
# NSE symbols (``M&M.NS`` is Mahindra & Mahindra); the API's ticker check allows it.
_VENDOR_SYMBOL_RE = re.compile(r"\^?[A-Z0-9][A-Z0-9.\-=&]{0,15}")


def crypto_base(raw: str) -> str | None:
    """Return the crypto base (``BTC``) for a USD/USDT/USDC-quoted crypto symbol.

    Accepts any form the pipeline may hold -- ``BTC-USD``, ``BTCUSD``,
    ``BTC-USDT`` -- and returns ``None`` for non-crypto symbols. Purely syntactic.
    """
    if not isinstance(raw, str):
        return None
    compact = raw.strip().upper().rstrip("+").replace("-", "")
    for quote in _CRYPTO_QUOTES:
        if compact.endswith(quote):
            base = compact[: -len(quote)]
            return base if base in _CRYPTO_BASES else None
    return None


def normalize_symbol(raw: str) -> str:
    """Map a user/broker symbol onto its canonical vendor (Yahoo) symbol.

    Resolution order, first match wins:

    1. Explicit alias table (metals, energy, index CFDs).
    2. Crypto: a known base quoted in USD/USDT/USDC -> ``BASE-USD``.
    3. Forex: six letters that are two ISO currency codes -> ``PAIR=X``.
    4. Otherwise the upper-cased symbol, unchanged (equities, ETFs, and symbols
       already in vendor form such as ``GC=F`` or ``^GSPC``).

    A trailing ``+`` (broker CFD marker, e.g. ``XAUUSD+``) is stripped before
    matching. No network calls, so it is safe on every request. A symbol that
    cannot be resolved is returned unchanged rather than raising.
    """
    if not isinstance(raw, str) or not raw.strip():
        return raw

    upper = raw.strip().upper()
    symbol = upper.rstrip("+")

    crypto = crypto_base(symbol)
    if symbol in _SYMBOL_ALIASES:
        canonical = _SYMBOL_ALIASES[symbol]
    elif crypto is not None:
        canonical = f"{crypto}-USD"
    elif len(symbol) == 6 and symbol[:3] in _FOREX_CURRENCIES and symbol[3:] in _FOREX_CURRENCIES:
        canonical = f"{symbol}=X"
    else:
        canonical = symbol

    if canonical != upper:
        logger.info("Resolved symbol %r to vendor symbol %r", raw, canonical)
    return canonical


def is_vendor_safe(symbol: str) -> bool:
    """True when ``symbol`` contains only characters vendor symbols use."""
    return bool(symbol) and _VENDOR_SYMBOL_RE.fullmatch(symbol) is not None


def normalize_ticker(ticker: str) -> str:
    """Resolve ``ticker`` to its canonical vendor symbol, validating the result.

    Back-compatible with the original naive implementation: a symbol that cannot
    be expressed in the vendor convention still raises ``SourceError``.
    """
    if not isinstance(ticker, str) or not ticker.strip():
        msg = f"Invalid ticker symbol: {ticker!r}"
        raise SourceError(msg)
    symbol = normalize_symbol(ticker)
    if not is_vendor_safe(symbol):
        msg = f"Invalid ticker symbol: {ticker!r}"
        raise SourceError(msg)
    return symbol


def utc_now() -> datetime:
    return datetime.now(UTC)


def deterministic_seed(ticker: str) -> int:
    digest = hashlib.sha256(ticker.upper().encode()).hexdigest()
    return int(digest[:8], 16)


def ingestion_stub_enabled() -> bool:
    return os.environ.get("QUORUM_INGESTION_STUB", "").lower() in ("1", "true", "yes")


class SourceItem(BaseModel):
    source_ref: str
    span: str
    content: str
    metadata: dict = Field(default_factory=dict)


class SourceResult(BaseModel):
    items: list[SourceItem]
    fetched_at: datetime
    source_type: str = ""
    stub: bool = False
    # Paid-vendor spend for this fetch (e.g. Exa ``costDollars.total``); 0 when free.
    vendor_cost_usd: float = 0.0


class Source(ABC):
    source_type: str

    @abstractmethod
    async def fetch(self, ticker: str, *, since: datetime | None = None) -> SourceResult: ...


def json_safe(obj: Any) -> Any:
    """Recursively convert values for JSON/JSONB storage."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    return str(obj)
