import pytest

from market_memory.redact import redact_dates


@pytest.mark.parametrize(
    "text",
    [
        "March 5, 2024",
        "Feb. 7, 2022",
        "FEBRUARY 7, 2022",
        "March 5th, 2024",
        "March 5-7, 2024",
        "March 5",
        "5 March 2024",
        "March 2024",
        "March of 2024",
        "3/5/2024",
        "03/05/24",
        "2024-03-05",
        "04.27.2022",
        "Q3 2024",
        "Q3'24",
        "3Q24",
        "Q3 FY24",
        "H1 2024",
        "1H24",
        "FY24",
        "FY 2024",
        "fiscal 2024",
        "fiscal year 2024",
        "fiscal '24",
        "third quarter of fiscal 2024",
        "Third Quarter of Fiscal 2024",
        "fourth-quarter 2023",
        "first half of 2024",
        "2024-25",
        "2001",
    ],
)
def test_each_date_form_becomes_one_marker(text):
    assert redact_dates(text) == "[DATE]"


def test_dates_inside_a_sentence():
    text = "BEVERLY, Mass. — Feb. 7, 2022 — results for the year ended December 31, 2021."
    assert redact_dates(text) == "BEVERLY, Mass. — [DATE] — results for the year ended [DATE]."


@pytest.mark.parametrize(
    "text",
    [
        "results for 2 may differ",
        "first quarter 12 stores",
        "$1,995 million",
        "revenue of $2,025 million",
        "up 16% Y/Y",
        "the third quarter",
        "Exhibit 99.1",
        "Phone 952.417.3733",
        "1.980.999.5168",
    ],
)
def test_text_that_is_not_a_year_is_kept(text):
    assert redact_dates(text) == text


def test_years_outside_1990_to_2029_are_kept():
    assert redact_dates("founded in 1985, target for 2035") == "founded in 1985, target for 2035"


def test_the_edgar_header_and_its_file_name_are_dropped():
    text = "EX-99.1 2 tm254756d1_ex99-1.htm EX-99.1\nExhibit 99.1\nNews"
    assert redact_dates(text) == "Exhibit 99.1\nNews"
