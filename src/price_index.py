"""Mix-adjusted price change: what the *same kind of car* costs from one day to another.

The plain median moves when different cars are listed, even if no price changes. Here
log(price) is regressed, per model, on year, mileage, power, engine, fuel and source plus
one term per collection day (a time-dummy hedonic index). The day terms are the market
movement left after the differences between cars are accounted for.
"""

from __future__ import annotations

from collections import Counter
import math

import numpy as np

RIDGE = 2.0  # pulls rare years/fuels towards the general trend instead of fitting single cars
HUBER = 1.345  # damaged or mispriced cars get less weight
ITERATIONS = 8
MIN_ROWS_PER_DAY = 10


def _numeric(values):
    """Standardised column; missing values sit at the mean."""
    column = np.array([math.nan if value is None else value for value in values], dtype=float)
    known = np.isfinite(column)
    if known.sum() < 2 or np.std(column[known]) == 0:
        return np.zeros(len(column))
    return np.where(known, (column - column[known].mean()) / column[known].std(), 0.0)


def _dummies(values):
    levels = [level for level, count in Counter(values).items() if count > 1]
    return [np.array([value == level for value in values], dtype=float) for level in levels]


def day_effects(rows, days):
    """Per day: log-price against the first day, and the 95% margin of the change from it to the last day.

    ``rows`` are mappings with date, price_eur, year, mileage_km, power_hp, engine_cc,
    fuel, source and listing_id. Returns None when some day has too few cars.
    """
    counts = Counter(row["date"] for row in rows)
    if len(days) < 2 or min(counts[day] for day in days) < MIN_ROWS_PER_DAY:
        return None
    target = np.log([row["price_eur"] for row in rows])
    day_columns = [np.array([row["date"] == day for row in rows], dtype=float) for day in days[1:]]
    year, mileage = _numeric([row["year"] for row in rows]), _numeric([row["mileage_km"] for row in rows])
    smooth = [year, year ** 2, mileage, mileage ** 2, year * mileage]
    smooth += [_numeric([math.log(row[key]) if row[key] else None for row in rows]) for key in ("power_hp", "engine_cc")]
    levels = [column for key in ("year", "fuel", "source") for column in _dummies([row[key] for row in rows])]
    design = np.column_stack([np.ones(len(rows)), *day_columns, *smooth, *levels])
    free = 1 + len(day_columns)  # the day terms themselves are never shrunk
    penalty = np.diag([0.0] * free + [0.1] * len(smooth) + [RIDGE] * len(levels))
    weights = np.ones(len(rows))
    for _ in range(ITERATIONS):
        weighted = design * weights[:, None]
        bread = np.linalg.pinv(design.T @ weighted + penalty)
        coefficients = bread @ (weighted.T @ target)
        residuals = target - design @ coefficients
        scale = 1.4826 * np.median(np.abs(residuals - np.median(residuals)))
        if scale < 1e-9:
            break
        weights = np.minimum(1.0, HUBER * scale / np.maximum(np.abs(residuals), 1e-12))
    # One ad seen on several days is one car, not several independent observations.
    _, cars = np.unique([f"{row['source']}:{row['listing_id']}" for row in rows], return_inverse=True)
    scores = np.zeros((cars.max() + 1, design.shape[1]))
    np.add.at(scores, cars, design * (weights * residuals)[:, None])
    covariance = bread @ (scores.T @ scores) @ bread
    effects = [0.0, *coefficients[1:free]]
    # The first day is the reference, so its own effect has no variance.
    days_covariance = np.zeros((free, free))
    days_covariance[1:, 1:] = covariance[1:free, 1:free]
    variance = np.diag(days_covariance)
    margins = 1.96 * np.sqrt(np.maximum(variance + variance[-1] - 2 * days_covariance[:, -1], 0))
    return [(float(effect), float(margin)) for effect, margin in zip(effects, margins)]
