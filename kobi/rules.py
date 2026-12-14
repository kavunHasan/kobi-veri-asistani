"""Rule-based text-to-SQL baseline (no LLM).

Keyword intent detection plus slot filling: pick a fact table, a measure, an optional
group-by dimension, filters (time, category, product, customer, village) and an
optional top-N. It is the floor an LLM has to beat, and what the offline mock serves
when no recorded generation exists. Anything outside its patterns (margins, expiry
dates, growth rates, anti-joins) comes back wrong or as a refusal, on purpose.
"""

from __future__ import annotations

import re
from functools import lru_cache

from kobi.config import SNAPSHOT_DATE

CATEGORY_WORDS = {"gübre": "gübre", "tohum": "tohum", "yem": "yem", "sulama": "sulama", "ilaç": "zirai ilaç"}
SUBCATEGORY_WORDS = ["herbisit", "insektisit", "fungisit", "akarisit"]
NUM_WORDS = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "on": 10}


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


@lru_cache(maxsize=1)
def _entities() -> dict[str, list[str]]:
    from kobi.db import connect

    con = connect()
    try:
        return {
            "customers": [r[0] for r in con.execute("SELECT full_name FROM customers").fetchall()],
            "villages": [r[0] for r in con.execute("SELECT DISTINCT village FROM customers").fetchall()],
            "products": [r[0] for r in con.execute("SELECT product_name FROM products").fetchall()],
        }
    finally:
        con.close()


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


class RuleBasedProvider:
    name = "rules"

    def phrase_answer(self, question, sql, table_md):
        return None

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _time_conditions(t: str, col: str) -> list[str]:
        y = SNAPSHOT_DATE.year
        conds = []
        if "geçen ay" in t:
            conds.append(f"{col} >= DATE '{y}-10-01' AND {col} < DATE '{y}-11-01'")
        elif "bu ay" in t:
            conds.append(f"{col} >= DATE '{y}-11-01'")
        elif re.search(r"son 30 g[üu]n", t):
            conds.append(f"{col} > DATE '{y}-10-31'")
        years = sorted(set(re.findall(r"\b(20\d\d)", t)))
        if "bu yıl" in t:
            years.append(str(y))
        if "geçen yıl" in t:
            years.append(str(y - 1))
        if len(years) == 1:
            conds.append(f"year({col}) = {years[0]}")
        elif len(years) > 1:
            conds.append(f"year({col}) IN ({', '.join(years)})")
        if "cumartesi" in t:
            conds.append(f"dayofweek({col}) = 6")
        return conds

    @staticmethod
    def _limit(t: str) -> int | None:
        m = re.search(r"en (?:çok|fazla|az|yüksek|düşük)[^0-9]{0,25}?(\d+)", t) or re.search(
            r"(\d+)\s+(?:ürün|müşteri|köy)", t
        )
        if m:
            return int(m.group(1))
        for w, n in NUM_WORDS.items():
            if re.search(rf"\b{w}\s+(?:ürün|müşteri)", t):
                return n
        if re.search(r"\b(hangisi|hangi\s+\w+\b(?!.*hangileri)|kim\b)", t) and "hangileri" not in t:
            return 1
        return None

    # ------------------------------------------------------------- main
    def generate_sql(self, question: str) -> str:
        t = tr_lower(question)
        ents = _entities()

        if "tahsilat" in t:
            return self._payments(t)
        if "borç" in t or "alaca" in t:
            return self._balances(t, ents)
        if "stok" in t or "depoda" in t:
            return self._stock(t, ents)
        if re.search(r"\balış\b|\balış (yap|tutar)", t) and "alışveriş" not in t:
            return self._purchases(t, ents)
        return self._sales(t, ents)

    def _payments(self, t: str) -> str:
        where = self._time_conditions(t, "payment_date")
        w = f" WHERE {' AND '.join(where)}" if where else ""
        if "yöntem" in t:
            return f"SELECT method, SUM(amount) AS tutar FROM payments{w} GROUP BY method"
        return f"SELECT SUM(amount) AS tutar FROM payments{w}"

    def _balances(self, t: str, ents) -> str:
        for name in ents["customers"]:
            if tr_lower(name) in t:
                return f"SELECT balance FROM customer_balance WHERE full_name = {_q(name)}"
        if "limit" in t:
            return (
                "SELECT b.full_name, b.balance, c.credit_limit FROM customer_balance b "
                "JOIN customers c USING (customer_id) WHERE b.balance > c.credit_limit"
            )
        if "en çok" in t or "en fazla" in t:
            n = self._limit(t) or 1
            return f"SELECT full_name, balance FROM customer_balance ORDER BY balance DESC LIMIT {n}"
        if "kooperatif" in t:
            return (
                "SELECT SUM(b.balance) FROM customer_balance b JOIN customers c USING (customer_id) "
                "WHERE c.customer_type = 'kooperatif'"
            )
        return "SELECT SUM(balance) AS acik_alacak FROM customer_balance"

    def _stock(self, t: str, ents) -> str:
        if "biten" in t or "tükenen" in t:
            return "SELECT product_name FROM stock_on_hand WHERE quantity <= 0"
        m = re.search(r"(\d+)\s*birimden az", t)
        if m:
            return f"SELECT product_name, quantity FROM stock_on_hand WHERE quantity < {m.group(1)}"
        prod = self._product(t, ents)
        if prod:
            return f"SELECT quantity FROM stock_on_hand WHERE product_name LIKE {_q(prod + '%')}"
        for w, cat in CATEGORY_WORDS.items():
            if w in t:
                unit = " AND p.unit = 'çuval'" if "çuval" in t else ""
                return (
                    "SELECT SUM(s.quantity) FROM stock_on_hand s JOIN products p USING (product_id) "
                    f"WHERE p.category = {_q(cat)}{unit}"
                )
        return "SELECT product_name, quantity FROM stock_on_hand ORDER BY quantity"

    def _purchases(self, t: str, ents) -> str:
        where = self._time_conditions(t, "l.purchase_date")
        w = f" WHERE {' AND '.join(where)}" if where else ""
        measure = "SUM(l.quantity)" if "miktar" in t else "SUM(l.quantity * l.unit_cost)"
        if "tedarikçi" in t:
            return f"SELECT l.supplier, {measure} FROM purchase_lots l{w} GROUP BY l.supplier"
        if "en çok" in t:
            return (
                f"SELECT p.product_name, {measure} FROM purchase_lots l JOIN products p USING (product_id){w} "
                f"GROUP BY p.product_name ORDER BY 2 DESC LIMIT {self._limit(t) or 1}"
            )
        return f"SELECT {measure} FROM purchase_lots l{w}"

    @staticmethod
    def _product(t: str, ents) -> str | None:
        best = None
        for name in ents["products"]:
            words = tr_lower(name).split()
            for k in (2, 1):
                key = " ".join(words[:k])
                if len(key) >= 3 and re.search(rf"\b{re.escape(key)}", t):
                    cand = " ".join(name.split()[:k])
                    if best is None or len(cand) > len(best):
                        best = cand
                    break
        return best

    def _sales(self, t: str, ents) -> str:
        joins: set[str] = set()
        where = self._time_conditions(t, "s.sale_date")

        # filters
        for w, cat in CATEGORY_WORDS.items():
            if re.search(rf"\b{w}", t) and "kategori" not in t:
                where.append(f"p.category = {_q(cat)}")
                joins.add("p")
                break
        for sub in SUBCATEGORY_WORDS:
            if sub in t:
                where.append(f"p.subcategory = {_q(sub)}")
                joins.add("p")
        prod = self._product(t, ents)
        if prod and not any("p.category" in c for c in where):
            where.append(f"p.product_name LIKE {_q(prod + '%')}")
            joins.add("p")
        for name in ents["customers"]:
            if tr_lower(name) in t:
                where.append(f"c.full_name = {_q(name)}")
                joins.add("c")
        for v in ents["villages"]:
            if re.search(rf"\b{re.escape(tr_lower(v))}", t):
                where.append(f"c.village = {_q(v)}")
                joins.add("c")
        group_by_payment = "peşin ve veresiye" in t or "ödeme tipi" in t
        if "veresiye" in t and not group_by_payment:
            where.append("s.payment_type = 'veresiye'")
        if "kooperatif" in t and "kooperatifi" not in t:
            where.append("c.customer_type = 'kooperatif'")
            joins.add("c")

        # measure
        if "ortalama fatura" in t:
            w = f" WHERE {' AND '.join(where)}" if where else ""
            return f"SELECT AVG(t) FROM (SELECT s.invoice_no, SUM(s.line_total) AS t FROM sales s{w} GROUP BY 1)"
        if "fatura" in t:
            measure = "COUNT(DISTINCT s.invoice_no)"
        elif "kaç müşteri" in t or "müşteri sayısı" in t:
            measure = "COUNT(DISTINCT s.customer_id)"
        elif "iskonto" in t and "tutar" in t:
            measure = "SUM(s.quantity * s.unit_price * s.discount_rate)"
        elif "iskonto" in t:
            where.append("s.discount_rate > 0")
            measure = "COUNT(*)"
        elif re.search(r"miktar|kaç çuval|kaç rulo|adet", t):
            measure = "SUM(s.quantity)"
        else:
            measure = "SUM(s.line_total)"

        # dimension
        dim = None
        if "kategori" in t:
            dim, j = "p.category", "p"
        elif "müşteri tip" in t:
            dim, j = "c.customer_type", "c"
        elif re.search(r"köy(ler)?(e|den)? göre|hangi köy", t):
            dim, j = "c.village", "c"
        elif re.search(r"aylar[ıa]? göre|hangi ay|ay hangisi|ayı hangisi|olduğu ay", t):
            dim, j = "month(s.sale_date)", None
        elif re.search(r"yıllar[ıa]? göre", t):
            dim, j = "year(s.sale_date)", None
        elif group_by_payment:
            dim, j = "s.payment_type", None
        elif re.search(r"en (çok|fazla|az|yüksek|düşük)", t) and "ürün" in t or ("hangisi" in t and joins & {"p"}):
            dim, j = "p.product_name", "p"
        elif re.search(r"en (çok|fazla)", t) and "müşteri" in t:
            dim, j = "c.full_name", "c"
        else:
            j = None
        if j:
            joins.add(j)

        sql = "SELECT " + (f"{dim}, {measure}" if dim else measure) + " FROM sales s"
        if "p" in joins:
            sql += " JOIN products p USING (product_id)"
        if "c" in joins:
            sql += " JOIN customers c USING (customer_id)"
        if where:
            sql += " WHERE " + " AND ".join(where)
        if dim:
            sql += " GROUP BY 1"
            desc = re.search(r"en (çok|fazla|yüksek|yoğun)|yoğun olduğu", t)
            asc = re.search(r"en (az|düşük)", t)
            if desc or asc:
                sql += f" ORDER BY 2 {'DESC' if desc else 'ASC'} LIMIT {self._limit(t) or 1}"
            else:
                sql += " ORDER BY 1"
        return sql
