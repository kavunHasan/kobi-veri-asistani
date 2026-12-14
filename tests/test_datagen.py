import pandas as pd

from kobi.datagen import generate


def test_reproducible():
    a, b = generate(seed=7), generate(seed=7)
    for name in a:
        pd.testing.assert_frame_equal(a[name], b[name])


def test_planting_season_drives_seed_sales(con):
    oct_, jul = con.execute(
        """SELECT SUM(s.quantity) FILTER (WHERE month(sale_date) = 10),
                  SUM(s.quantity) FILTER (WHERE month(sale_date) = 7)
           FROM sales s JOIN products p USING (product_id)
           WHERE p.subcategory = 'hububat'"""
    ).fetchone()
    assert oct_ > 20 * max(jul or 0, 1)


def test_integrity(con):
    assert con.execute("SELECT MIN(quantity) FROM stock_on_hand").fetchone()[0] >= 0
    assert con.execute("SELECT COUNT(*) FROM sales WHERE line_total <= 0").fetchone()[0] == 0
    # payments never exceed credit sales beyond rounding
    assert con.execute("SELECT MIN(balance) FROM customer_balance").fetchone()[0] >= 0
    assert con.execute("SELECT COUNT(DISTINCT full_name) = COUNT(*) FROM customers").fetchone()[0]
