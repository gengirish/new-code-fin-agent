"""Social sentiment ingestion — Phase 2 stub for Reddit and StockTwits."""

from __future__ import annotations

from datetime import datetime

from quorum.ingestion.base import (
    Source,
    SourceItem,
    SourceResult,
    deterministic_seed,
    normalize_ticker,
    utc_now,
)

_REDDIT_SUBREDDITS = ("wallstreetbets", "stocks", "investing")


class SocialSource(Source):
    """Return labeled stub social posts shaped like Reddit and StockTwits payloads."""

    source_type = "social"

    async def fetch(
        self,
        ticker: str,
        *,
        since: datetime | None = None,
    ) -> SourceResult:
        symbol = normalize_ticker(ticker)
        seed = deterministic_seed(symbol)
        items: list[SourceItem] = []

        for index, subreddit in enumerate(_REDDIT_SUBREDDITS):
            score = (seed + index * 17) % 500
            post_id = f"stub{seed + index:06d}"
            title = f"[STUB] Discussion thread about {symbol} in r/{subreddit}"
            excerpt = (
                f"Synthetic Reddit post mentioning {symbol}. "
                f"Score {score}. Phase 2 stub — not live social data."
            )
            items.append(
                SourceItem(
                    source_ref=f"reddit:{subreddit}:{post_id}",
                    span=f"Reddit r/{subreddit} · score {score} · STUB",
                    content=f"{title}. {excerpt}",
                    metadata={
                        "platform": "reddit",
                        "ticker": symbol,
                        "subreddit": subreddit,
                        "title": title,
                        "score": score,
                        "created_utc": 1_700_000_000 + seed + index,
                        "url": f"https://reddit.com/r/{subreddit}/comments/{post_id}",
                        "selftext_excerpt": excerpt,
                        "stub": True,
                        "stub_reason": "phase2_social_stub",
                    },
                )
            )

        sentiments = ("Bullish", "Bearish", None)
        for index in range(3):
            sentiment = sentiments[(seed + index) % len(sentiments)]
            message_id = seed * 10 + index
            tone = "strong" if sentiment == "Bullish" else "mixed"
            body = (
                f"[STUB] ${symbol} momentum looks {tone} "
                f"heading into earnings. Phase 2 stub message."
            )
            items.append(
                SourceItem(
                    source_ref=f"stocktwits:{symbol}:{message_id}",
                    span=f"StockTwits · {sentiment or 'neutral'} · STUB",
                    content=body,
                    metadata={
                        "platform": "stocktwits",
                        "ticker": symbol,
                        "body": body,
                        "sentiment": sentiment,
                        "created_at": f"2024-{(seed % 12) + 1:02d}-{(index + 5):02d}T15:30:00Z",
                        "username": f"stub_user_{(seed + index) % 1000}",
                        "stub": True,
                        "stub_reason": "phase2_social_stub",
                    },
                )
            )

        return SourceResult(
            items=items,
            fetched_at=utc_now(),
            source_type=self.source_type,
            stub=True,
        )
