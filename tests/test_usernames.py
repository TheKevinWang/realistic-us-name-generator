"""Username template engine tests.

Records are hand-constructed so these tests never load the packaged Census
tables.
"""

from __future__ import annotations

import random
import re

import pytest

from realistic_us_name_generator import GeneratedName, render_username, render_usernames


def _record(first_name: str = "Mary", last_name: str = "Smith") -> GeneratedName:
    return GeneratedName(
        first_name,
        last_name,
        f"{first_name} {last_name}",
        "white",
        "female",
        "U.S. Census 2020 frequently occurring name tables",
        "sha256:test",
    )


def test_first_and_last_tokens_are_verbatim() -> None:
    record = _record(first_name="Mary", last_name="Smith")
    assert render_username(record, "{first} {last}") == "Mary Smith"


def test_initial_tokens_take_first_character() -> None:
    record = _record(first_name="Mary", last_name="Smith")
    assert render_username(record, "{fi}{li}") == "MS"


def test_num_token_zero_pads_to_width() -> None:
    rng = random.Random(0)
    drawn = [render_username(_record(), "{num:3}", rng=rng) for _ in range(50)]
    assert all(re.fullmatch(r"[0-9]{3}", value) for value in drawn)
    assert any(int(value) < 100 for value in drawn)


def test_num_token_covers_full_width_range() -> None:
    rng = random.Random(1)
    drawn = {render_username(_record(), "{num:1}", rng=rng) for _ in range(80)}
    assert drawn <= {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9"}
    assert len(drawn) >= 5


def test_year_token_stays_in_range() -> None:
    rng = random.Random(7)
    years = [render_username(_record(), "{year}", rng=rng) for _ in range(50)]
    assert all(re.fullmatch(r"[0-9]{4}", year) for year in years)
    assert all(1955 <= int(year) <= 2006 for year in years)


def test_choice_token_picks_single_option() -> None:
    assert render_username(_record(), "{choice:x}") == "x"


def test_choice_token_includes_empty_option() -> None:
    rng = random.Random(3)
    values = {
        render_username(_record(), "a{choice:.,_,-,}b", rng=rng) for _ in range(60)
    }
    assert values <= {"a.b", "a_b", "a-b", "ab"}
    assert "ab" in values  # the empty option is a real fourth option


def test_lower_and_upper_transforms() -> None:
    record = _record(first_name="Mary", last_name="Smith")
    assert render_username(record, "{first|upper}") == "MARY"
    assert render_username(record, "{last|lower}") == "smith"


def test_alnum_transform_removes_non_alphanumerics() -> None:
    record = _record(first_name="Mary", last_name="O'Neal")
    assert render_username(record, "{last|alnum}") == "ONeal"


def test_truncate_transform_keeps_prefix() -> None:
    record = _record(first_name="Mary", last_name="Smith")
    assert render_username(record, "{last|truncate:3}") == "Smi"


def test_transforms_compose_left_to_right() -> None:
    record = _record(first_name="Mary", last_name="O'Neal")
    assert render_username(record, "{last|lower|alnum}") == "oneal"
    assert render_username(record, "{last|alnum|truncate:4}") == "ONea"
    assert render_username(record, "{last|truncate:4|alnum}") == "ONe"
    assert render_username(record, "{last|lower|truncate:4|alnum}") == "one"


def test_de_la_cruz_through_lower_and_alnum() -> None:
    record = _record(last_name="De La Cruz")
    assert render_username(record, "{last|lower|alnum}") == "delacruz"


def test_escaped_braces_and_lone_close_brace() -> None:
    record = _record(first_name="Mary", last_name="Smith")
    assert render_username(record, "{{") == "{"
    assert render_username(record, "a}b") == "a}b"
    assert render_username(record, "{{first}}") == "{first}}"


def test_multiple_placeholders_draw_independently() -> None:
    record = _record(first_name="Mary", last_name="Smith")
    rng = random.Random(21)
    values = {render_username(record, "{num:1}-{num:1}", rng=rng) for _ in range(60)}
    assert "0-0" in values  # both placeholders drew independently at least once


@pytest.mark.parametrize(
    "template",
    [
        "",
        "{first",
        "{}",
        "{bogus}",
        "{first:3}",
        "{first|bogus}",
        "{first|}",
        "{num}",
        "{num:0}",
        "{num:10}",
        "{num:x}",
        "{num:3.5}",
        "{first|truncate}",
        "{first|truncate:0}",
        "{first|truncate:65}",
        "{first|truncate:x}",
        "{choice}",
        "{choice:a{b}",
        "{choice:a,b{c}",
    ],
)
def test_invalid_templates_raise_value_error(template: str) -> None:
    with pytest.raises(ValueError, match="invalid template:"):
        render_username(_record(), template)


def test_seeded_rng_reproduces_output() -> None:
    record = _record()
    template = "{fi|lower}{last|lower}{num:2}{year}"
    first = [render_username(record, template, rng=random.Random(0)) for _ in range(5)]
    second = [render_username(record, template, rng=random.Random(0)) for _ in range(5)]
    assert first == second


def test_process_global_random_state_untouched() -> None:
    before = random.getstate()
    record = _record()
    for _ in range(10):
        render_username(
            record, "{fi|lower}{last|lower}{num:2}{year}", rng=random.Random(11)
        )
        render_username(record, "{fi|lower}{last|lower}{num:2}")
    assert random.getstate() == before


def test_record_is_not_modified() -> None:
    record = _record(first_name="Mary", last_name="O'Neal")
    snapshot = (
        record.first_name,
        record.last_name,
        record.full_name,
        record.race_ethnicity,
        record.sex,
        record.reference_population,
        record.data_revision,
    )
    render_username(
        record, "{first|upper}{last|lower|alnum}{num:4}", rng=random.Random(1)
    )
    assert (
        record.first_name,
        record.last_name,
        record.full_name,
        record.race_ethnicity,
        record.sex,
        record.reference_population,
        record.data_revision,
    ) == snapshot


def test_one_username_per_record_in_order() -> None:
    records = [_record(first_name="Mary"), _record(first_name="John")]
    result = render_usernames(records, ["{first|lower}"], rng=random.Random(0))
    assert result == ["mary", "john"]


def test_single_template_string_matches_one_element_sequence() -> None:
    records = [_record(), _record()]
    template = "{first|lower}{num:2}"
    assert render_usernames(records, template, rng=random.Random(0)) == (
        render_usernames(records, [template], rng=random.Random(0))
    )


def test_mixed_templates_render_only_given_shapes() -> None:
    records = [_record() for _ in range(12)]
    templates = ["{first|lower}.{last|lower}", "{first|lower}_{last|lower}"]
    result = render_usernames(records, templates, rng=random.Random(5))
    assert len(result) == len(records)
    assert all(re.fullmatch(r"mary\.smith|mary_smith", value) for value in result)


def test_max_length_redraws_until_satisfied() -> None:
    records = [_record(last_name="Featherstonehaugh") for _ in range(8)]
    templates = ["{last|truncate:3}", "{last|truncate:6}"]
    result = render_usernames(records, templates, rng=random.Random(9), max_length=4)
    assert all(len(value) <= 4 for value in result)


def test_pattern_fullmatch_is_enforced() -> None:
    records = [_record() for _ in range(5)]
    templates = ["{first|lower}.{last|lower}.{num:3}", "{first|lower}{last|lower}"]
    result = render_usernames(
        records, templates, rng=random.Random(2), pattern=r"[a-z]+\.[a-z]+\.[0-9]{3}"
    )
    assert all(re.fullmatch(r"[a-z]+\.[a-z]+\.[0-9]{3}", value) for value in result)


def test_unique_is_enforced_by_redraw() -> None:
    records = [_record() for _ in range(6)]
    templates = ["{first|lower}{num:2}", "{first|lower}.{num:2}"]
    result = render_usernames(records, templates, rng=random.Random(4), unique=True)
    assert len(set(result)) == 6


def test_impossible_pattern_raises_value_error() -> None:
    with pytest.raises(ValueError, match="invalid template constraint:.*record 0"):
        render_usernames(
            [_record()], ["{first|lower}"], rng=random.Random(0), pattern=r"[0-9]+"
        )


def test_unique_exhaustion_raises_value_error() -> None:
    with pytest.raises(ValueError, match="invalid template constraint:"):
        render_usernames(
            [_record(), _record(), _record()], ["x"], rng=random.Random(0), unique=True
        )


def test_invalid_regex_raises_value_error() -> None:
    with pytest.raises(ValueError, match="invalid template constraint:"):
        render_usernames([_record()], ["{first}"], rng=random.Random(0), pattern="(")


@pytest.mark.parametrize("max_length", [0, -1])
def test_non_positive_max_length_raises_value_error(max_length: int) -> None:
    with pytest.raises(ValueError, match="invalid template constraint:"):
        render_usernames(
            [_record()], ["{first}"], rng=random.Random(0), max_length=max_length
        )


def test_empty_templates_sequence_raises_value_error() -> None:
    with pytest.raises(ValueError, match="invalid template constraint:"):
        render_usernames([_record()], [], rng=random.Random(0))


def test_frozen_seeded_fixture() -> None:
    # Changing the expected output below requires a package-version change and
    # a CHANGELOG entry: username rendering consumes the seeded rng in a fixed
    # order (template choice, then token draws left to right, then redraws)
    # that is versioned behavior, mirroring the seed=2020 name fixture in
    # tests/test_reproducibility.py.
    records = [
        _record(first_name="Mary", last_name="Smith"),
        _record(first_name="John", last_name="O'Neal"),
        _record(first_name="Ana", last_name="De La Cruz"),
    ]
    templates = [
        "{fi|lower}{last|lower}{num:2}",
        "{first|lower}.{last|lower|alnum}.{num:3}",
    ]
    result = render_usernames(records, templates, rng=random.Random(2020))
    assert result == ["msmith85", "john.oneal.968", "ana.delacruz.485"]
