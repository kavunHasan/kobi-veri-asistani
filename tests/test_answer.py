from kobi.answer import fmt_number, grounded, numbers_in_text, template_answer
from kobi.db import QueryResult


def test_turkish_number_format():
    assert fmt_number(1234567.891) == "1.234.567,89"
    assert fmt_number(42) == "42"
    assert numbers_in_text("Ciro 1.234.567,89 TL, 3 ürün") == [1234567.89, 3.0]


def test_template_money_and_month():
    res = QueryResult(columns=["toplam"], rows=[(1500.5,)])
    assert template_answer("?", "SELECT SUM(line_total) AS toplam FROM sales", res) == "Cevap: 1.500,50 TL."
    res = QueryResult(columns=["ay"], rows=[(10,)])
    assert template_answer("?", "SELECT month(sale_date) AS ay", res) == "Cevap: Ekim."


def test_grounding_catches_invented_numbers():
    res = QueryResult(columns=["ciro"], rows=[(108293327.93,)])
    q, sql = "2025 cirosu?", "SELECT SUM(line_total) FROM sales WHERE year(sale_date) = 2025"
    assert grounded("2025 yılında ciro 108.293.327,93 TL oldu.", q, sql, res)[0]
    assert grounded("2025'te ciro yaklaşık 108,3 milyon TL.", q, sql, res)[0]
    ok, bad = grounded("Ciro 108.293.327,93 TL, geçen yıla göre %18 arttı.", q, sql, res)
    assert not ok and bad == [18.0]
