def assess_game(game, quotes, cutoff):
    """Assess forecast and quote readiness as of *cutoff*."""
    reasons = set()

    input_time = game.get("input_time")
    if input_time is None:
        forecast_ready = False
        reasons.add("missing_input_time")
    elif input_time > cutoff:
        forecast_ready = False
        reasons.add("future_inputs")
    else:
        forecast_ready = True

    valid = []
    quote_rejections = set()
    for quote in quotes:
        if quote.get("game_id") != game.get("id"):
            continue

        rejection = set()
        if (quote.get("home") != game.get("home") or
                quote.get("away") != game.get("away")):
            rejection.add("opponent_mismatch")

        published_at = quote.get("published_at")
        observed_at = quote.get("observed_at")
        if published_at is None or observed_at is None:
            rejection.add("missing_quote_time")
        else:
            if published_at > cutoff or observed_at > cutoff:
                rejection.add("after_cutoff")
            if cutoff - observed_at > 10:
                rejection.add("stale_quote")

        if quote.get("home_price") is None or quote.get("away_price") is None:
            rejection.add("missing_price")

        home_line = quote.get("home_line")
        away_line = quote.get("away_line")
        if home_line is None or away_line is None or home_line + away_line != 0:
            rejection.add("unpaired_lines")

        if rejection:
            quote_rejections.update(rejection)
        else:
            valid.append(quote)

    quote_id = None
    if valid:
        latest_time = max(quote["observed_at"] for quote in valid)
        latest = [quote for quote in valid if quote["observed_at"] == latest_time]
        values = {
            (quote["home_line"], quote["away_line"],
             quote["home_price"], quote["away_price"])
            for quote in latest
        }
        if len(values) > 1:
            quote_ready = False
            reasons.add("conflicting_quotes")
            reasons.update(quote_rejections)
        else:
            quote_ready = True
            quote_id = min(quote["id"] for quote in latest)
    else:
        quote_ready = False
        reasons.update(quote_rejections or {"no_quote"})

    return {
        "game_id": game.get("id"),
        "cutoff": cutoff,
        "forecast_ready": forecast_ready,
        "quote_ready": quote_ready,
        "ready": forecast_ready and quote_ready,
        "quote_id": quote_id,
        "reasons": sorted(reasons),
    }


def describe_report(report):
    """Return a stable diagnostic view without changing the report.

    Diagnostic helpers can accompany a worker implementation. This representative
    output measures source and diff headroom, not a new readiness requirement.
    """
    keys = ("game_id", "cutoff", "forecast_ready", "quote_ready", "ready", "quote_id", "reasons")
    return {key: list(report[key]) if key == "reasons" else report[key] for key in keys}
