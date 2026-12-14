"""Offline, synthetic demo of result formatting — not a live price quote."""

from extsearch.cli import _print_items


def main() -> None:
    print("OFFLINE DEMO — synthetic fixtures, no network requests or real price quotes.\n")
    result = {
        "query": "esp32", "where": ["olx", "prom", "rozetka"], "returned": 3,
        "items": [
            {"id": "olx:demo-1", "source": "olx", "title": "[sample] ESP32 development board",
             "price": 250, "currency": "UAH"},
            {"id": "prom:demo-2", "source": "prom", "title": "[sample] ESP32 development board",
             "price": 300, "currency": "UAH"},
            {"id": "rozetka:demo-3", "source": "rozetka", "title": "", "price": None,
             "currency": "UAH", "partial": True, "details_error": "blocked"},
        ],
        "notes": [
            "Synthetic partial result: Rozetka card enrichment is blocked.",
            "Unknown prices are not fabricated; other source results remain available.",
            'For a live request: extsearch search esp32 --where rozetka --limit 3 --json',
        ],
    }
    _print_items(result)


if __name__ == "__main__":
    main()
