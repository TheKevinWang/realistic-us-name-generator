"""Versioned public vocabulary and stable constants."""

REFERENCE_POPULATION = "U.S. Census 2020 frequently occurring name tables"

# Public category order. This order is algorithmically significant: a
# pseudorandom draw selects a position in a cumulative distribution, so
# changing this order changes seeded output.
RACE_ETHNICITY_CATEGORIES: tuple[str, ...] = (
    "white",
    "black",
    "aian",
    "api",
    "two_or_more_races",
    "hispanic",
)

SEX_CATEGORIES: tuple[str, ...] = ("male", "female")

# Source column order as written in the Parquet artifacts. Schema validation
# preserves this exact field order.
RACE_COLUMNS: tuple[str, ...] = (
    "pctwhite",
    "pctblack",
    "pctapi",
    "pctaian",
    "pct2prace",
    "pcthispanic",
)

SEX_COLUMNS: tuple[str, ...] = ("pctmale", "pctfemale")

# Maps each public category to its index in RACE_COLUMNS. Internal sampling
# matrices are reordered to the public category order.
RACE_CATEGORY_TO_COLUMN: dict[str, int] = {
    "white": 0,
    "black": 1,
    "aian": 3,
    "api": 2,
    "two_or_more_races": 4,
    "hispanic": 5,
}

SEX_TO_COLUMN: dict[str, int] = {"male": 0, "female": 1}
