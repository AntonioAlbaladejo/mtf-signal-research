"""The future-invariance test every feature and signal must pass (PROTOCOL §4)."""

import random
from collections.abc import Callable

import polars as pl
from polars.testing import assert_frame_equal

PERTURBED = ["open", "high", "low", "close", "volume"]


def assert_causal(
    fn: Callable[[pl.DataFrame], pl.DataFrame],
    bars: pl.DataFrame,
    columns: list[str],
    cuts: int = 5,
) -> None:
    """Scramble every bar after a cut, then drop them, and require identical outputs up to the cut.

    Scrambling misses what depends on a later bar existing, whatever its values.
    """
    rng = random.Random(0)
    times = bars["time"].unique().sort()
    expected = fn(bars).sort("symbol", "time")
    for _ in range(cuts):
        cut = times[rng.randrange(len(times) // 10, len(times) * 9 // 10)]
        noise = pl.Series([rng.uniform(0.5, 1.5) for _ in range(bars.height)])
        scrambled = bars.with_columns(
            pl.when(pl.col("time") > cut).then(pl.col(c) * noise).otherwise(pl.col(c))
            for c in PERTURBED
        )
        past = pl.col("time") <= cut
        for change, changed in (("values", scrambled), ("existence", bars.filter(past))):
            got = fn(changed).sort("symbol", "time").filter(past).select(columns)
            want = expected.filter(past).select(columns)
            try:  # up to rounding: the last bit of a logarithm depends on the length of the array
                assert_frame_equal(got, want, rel_tol=1e-12, abs_tol=1e-12)
            except AssertionError as e:
                raise AssertionError(f"{columns} depend on the {change} of data after {cut}") from e
