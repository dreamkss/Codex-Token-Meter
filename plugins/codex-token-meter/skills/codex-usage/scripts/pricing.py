"""API Standard equivalent in integer billionths of USD. Never contacts a billing API."""
from __future__ import annotations

PRICE_DATE = '2026-12-13'
LONG_INPUT = 272_000
# Official model pages: https://developers.openai.com/api/docs/models/<model-id>
# USD per million multiplied by 1000 = nano-USD per token.
# Ordinary input, cache hit, 30 min cache write, output (includes reasoning).
RATES = {
    'gpt-6.3-astra': (8000, 400, 10000, 40000),
    'gpt-6.2-astra': (8000, 400, 10000, 40000),
    'gpt-6.2-sol':   (2000, 100,  2500, 10000),
    'gpt-6.1-sol':   (2000, 100,  2500, 10000),
    'gpt-6.1-terra': (1000,  50,  1250,  5000),
    'gpt-6-astra':  (10000,1000, 12500, 50000),
    'gpt-6-luna':    (100,   10,   125,   500),
    'gpt-5.6-terra': (2000, 200,  2500, 12000),
}


def estimate(model, inp, cached, write, out, total):
    """Charge individual increments before aggregation, never apply a tier to a whole day."""
    rates = RATES.get(model)
    if not rates or inp + out != total or min(inp-cached-write, cached, write, out) < 0:
        return 0, total, 0
    ordinary, hit, store, output = rates
    long = inp > LONG_INPUT
    inputs = (inp - cached - write) * ordinary + cached * hit + write * store
    nano = inputs * (2 if long else 1) + out * (output * 3 // 2 if long else output)
    return nano, 0, int(long)
