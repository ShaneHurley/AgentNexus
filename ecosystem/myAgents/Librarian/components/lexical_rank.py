"""Baseline lexical title/symbol ranker (preserves the earlier weighted behavior)."""
import re


def score(query, section, relevance):
    terms = set(re.findall(r"\w+", query.casefold()))
    title = set(re.findall(r"\w+", section["title"].casefold()))
    symbol = section["symbol"].casefold()
    exact = query.casefold() in {symbol, symbol.split(".")[-1], section["title"].casefold()}
    return 1000 * exact + 8 * len(terms & title) + relevance
