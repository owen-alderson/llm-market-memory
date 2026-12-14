import pytest

from market_memory.redact import mask_company, name_forms


@pytest.mark.parametrize(
    "name, forms",
    [
        ("DELCATH SYSTEMS, INC.", ["DELCATH SYSTEMS", "DELCATH"]),
        ("ESTABLISHMENT LABS HOLDINGS INC.", ["ESTABLISHMENT LABS", "ESTABLISHMENT"]),
        ("The Coca-Cola Company", ["Coca-Cola"]),
        ("CATERPILLAR INC /DE/", ["CATERPILLAR"]),
        ("First Solar, Inc.", ["First Solar"]),
    ],
)
def test_name_forms_drop_suffixes_and_generic_first_words(name, forms):
    assert name_forms(name) == forms


def test_the_full_name_with_its_suffix_is_one_marker():
    text = "Delcath Systems, Inc. (Nasdaq: DCTH) reported. Delcath: growth."
    assert mask_company(text, "DELCATH SYSTEMS, INC.", "DCTH") == (
        "[COMPANY] (Nasdaq: [COMPANY]) reported. [COMPANY]: growth."
    )


def test_a_suffix_written_differently_from_the_registered_one_is_masked():
    text = "Target Corporation (NYSE: TGT) said."
    assert mask_company(text, "TARGET CORP", "TGT") == "[COMPANY] (NYSE: [COMPANY]) said."


def test_the_name_as_an_ordinary_lowercase_word_is_kept():
    text = "Target hit its sales target."
    assert mask_company(text, "TARGET CORP", "TGT") == "[COMPANY] hit its sales target."


def test_web_and_email_addresses_built_from_the_name_are_masked():
    text = "Contact jane@establishmentlabs.com or visit www.ford.com/investors today."
    masked = mask_company(text, "ESTABLISHMENT LABS HOLDINGS INC.", "ESTA")
    assert masked == "Contact [COMPANY] or visit www.ford.com/investors today."
    assert mask_company("visit www.ford.com/investors.", "FORD MOTOR CO", "F") == (
        "visit [COMPANY]."
    )


def test_a_short_ticker_is_masked_only_next_to_its_exchange():
    text = "Ford Motor Company (NYSE: F) sold F-150s."
    assert mask_company(text, "FORD MOTOR CO", "F") == "[COMPANY] (NYSE: [COMPANY]) sold F-150s."


def test_a_longer_ticker_is_masked_anywhere_in_capitals():
    assert mask_company("ESTA shares rose", "X Y INC", "ESTA") == "[COMPANY] shares rose"
