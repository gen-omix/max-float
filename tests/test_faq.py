from max_float import faq


def test_the_faq_page_is_built_from_its_source():
    assert faq.PAGE.read_text() == faq.build(faq.SOURCE.read_text())


def test_formulas_become_mathml():
    page = faq.build("<p><tex>p_d</tex></p><texblock>x^2</texblock>")
    assert '<math xmlns="http://www.w3.org/1998/Math/MathML" display="inline">' in page
    assert 'display="block"' in page
    assert "<tex" not in page


def test_figure_addresses_change_with_the_figure():
    page = faq.build('<img src="/figures/lockin.png">')
    digest = faq.versioned("lockin.png")
    assert page == f"<img {digest}>"
    assert "?v=" in digest
