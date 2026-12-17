from backend.app.collectors.registry import ADAPTERS as WORLDWIDE_ADAPTERS

# Names a collection plan may use: the Layer 3 watchlist adapters plus every worldwide contract adapter.
ADAPTERS = {"rss": "Layer 3 RSS adapter", "http": "Layer 3 HTTP adapter", "api": "Layer 3 API adapter",
            **{name: "Worldwide collector adapter" for name in WORLDWIDE_ADAPTERS if name != "rss"}}

def supported(name):
    return name in ADAPTERS
