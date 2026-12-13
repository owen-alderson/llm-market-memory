from market_memory.text import decode, html_to_text


def test_paragraphs_become_lines():
    html = "<html><body><p>Revenue rose.</p><div>Margins&nbsp;held.</div></body></html>"
    assert html_to_text(html) == "Revenue rose.\nMargins held."


def test_table_rows_become_lines_with_cells_spaced():
    html = "<table><tr><td>Net sales</td><td>$ 94,930</td></tr><tr><td>EPS</td></tr></table>"
    assert html_to_text(html) == "Net sales $ 94,930\nEPS"


def test_entities_are_unescaped_and_whitespace_collapsed():
    html = "<p>Apple&#8217;s   board\n declared a dividend &amp; more</p>"
    assert html_to_text(html) == "Apple’s board declared a dividend & more"


def test_styles_scripts_and_head_are_dropped():
    html = "<head><title>ex99</title><style>p {}</style></head><p>Text</p><script>x()</script>"
    assert html_to_text(html) == "Text"


def test_line_breaks_split_lines():
    assert html_to_text("CUPERTINO<br>Apple announced") == "CUPERTINO\nApple announced"


def test_preformatted_text_keeps_its_lines():
    assert html_to_text("<pre>Net sales   94,930\nEPS 1.64</pre>") == "Net sales 94,930\nEPS 1.64"


def test_decode_falls_back_to_windows_1252():
    assert decode("café".encode()) == "café"
    assert decode(b"\x93quoted\x94") == "“quoted”"
