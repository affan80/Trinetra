from __future__ import annotations

from services.ingestion.scraper.discovery import UrlCandidate
import os

from services.ingestion.scraper.discovery.connectors.base import HttpDiscoveryConnector, env_float, env_int

DEFAULT_ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"


class GdeltConnector(HttpDiscoveryConnector):
    """GDELT DOC 2.0 article search. GDELT asks for at most one request every 5 seconds."""

    source_name = "gdelt"

    def __init__(self, *args, rate_limit_seconds: float | None = None, retries: int | None = None, **kwargs):
        if rate_limit_seconds is None:
            rate_limit_seconds = env_float("GDELT_RATE_LIMIT_SECONDS", 5.0)
        if retries is None:
            retries = env_int("GDELT_RETRIES", 0)  # a refused request is not retried: GDELT blocks hammering IPs
        super().__init__(*args, rate_limit_seconds=rate_limit_seconds, retries=retries, **kwargs)
        self.endpoint = os.getenv("GDELT_ENDPOINT", DEFAULT_ENDPOINT)

    def discover(
        self,
        query: str,
        timespan: str = "1d",
        max_results: int | None = None,
        language: str = "",
    ):
        result = self.new_result(query=query, timespan=timespan)
        limit = max_results or self.max_results
        params = {
            "query": query,
            "mode": "artlist",
            "format": "json",
            "maxrecords": limit,
            "timespan": timespan,
        }
        if language:
            params["sourcelang"] = language

        data = self.request_json(result, self.endpoint, params=params)
        if not data:
            return result

        candidates = []
        for item in data.get("articles", []):
            url = item.get("url", "")
            if not url:
                continue

            candidates.append(
                UrlCandidate(
                    url=url,
                    discovered_from="gdelt",
                    query=query,
                    source_type="news",
                    priority=65,
                    metadata={
                        "provider": "gdelt",
                        "title": item.get("title", ""),
                        "domain": item.get("domain", ""),
                        "published_at": item.get("seendate", "") or item.get("socialimage", ""),
                        "language": item.get("language", ""),
                        "source_country": item.get("sourcecountry", ""),
                    },
                )
            )

        result.candidates = self.limit_candidates(candidates, limit)
        result.metadata["candidate_count"] = len(result.candidates)
        return result
