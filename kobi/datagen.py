"""Synthetic data for a small Turkish agricultural-input dealer.

Everything here is invented: names, villages, products and suppliers are
generated from generic word lists and a fixed seed, so the dataset is
reproducible and contains no real customer data.

Run:  python -m kobi.datagen
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import duckdb
import numpy as np
import pandas as pd

from kobi.config import DATA_DIR, DB_PATH, SEED, SNAPSHOT_DATE, START_DATE

# --------------------------------------------------------------------------
# Seasonality profiles: relative demand by month (index 0 = January).
# Rough Central Anatolia calendar: winter wheat sown Oct-Nov, top dressing
# Feb-Apr, spring crops sown Apr-May, spraying May-Jul, irrigation in summer.
# --------------------------------------------------------------------------
SEASON = {
    "autumn_seed": [0.0, 0.0, 0.05, 0.05, 0.0, 0.0, 0.0, 0.1, 0.8, 3.0, 2.4, 0.3],
    "base_fert": [0.1, 0.3, 1.0, 0.8, 0.3, 0.1, 0.1, 0.3, 1.2, 3.0, 2.0, 0.3],
    "top_dress": [0.4, 2.2, 3.0, 2.0, 0.6, 0.1, 0.0, 0.0, 0.1, 0.1, 0.1, 0.2],
    "spring_seed": [0.0, 0.1, 1.2, 3.0, 2.0, 0.3, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    "herbicide": [0.0, 0.2, 1.2, 3.0, 2.2, 0.6, 0.1, 0.1, 0.2, 0.3, 0.1, 0.0],
    "spray": [0.0, 0.0, 0.2, 0.8, 2.2, 3.0, 2.2, 0.8, 0.2, 0.0, 0.0, 0.0],
    "irrigation": [0.0, 0.1, 0.4, 1.4, 3.0, 2.6, 1.4, 0.4, 0.1, 0.0, 0.0, 0.0],
    "foliar": [0.0, 0.0, 0.3, 1.2, 2.5, 2.5, 1.6, 0.5, 0.2, 0.0, 0.0, 0.0],
    "feed": [1.5, 1.5, 1.3, 1.0, 0.7, 0.6, 0.6, 0.7, 0.9, 1.1, 1.4, 1.6],
    "flat": [1.0] * 12,
}

SUPPLIERS = {
    "gübre": "Anadolu Gübre Dağıtım",
    "tohum": "Toprak Tohumculuk",
    "zirai ilaç": "Yeşilyurt Zirai İlaç",
    "sulama": "Akarsu Sulama Ekipmanları",
    "yem": "Ova Yem Sanayi",
}


@dataclass(frozen=True)
class ProductSpec:
    name: str
    category: str
    subcategory: str
    unit: str
    base_cost: float  # TL per unit on 2024-01-01
    markup: float
    season: str
    rate: float  # expected sale lines per open day at season factor 1.0
    qty: float  # median quantity per sale line
    segments: tuple[str, ...]
    pack: int = 1  # purchase order multiple
    shelf_days: int | None = None


# fmt: off
PRODUCTS: list[ProductSpec] = [
    # --- gübre (fertilizer), 50 kg bags unless noted
    ProductSpec("Üre %46 (50 kg)", "gübre", "azotlu", "çuval", 640, 0.12, "top_dress", 1.40, 20, ("tahıl", "sulu", "kooperatif"), 50),
    ProductSpec("Amonyum Nitrat %33 (50 kg)", "gübre", "azotlu", "çuval", 560, 0.12, "top_dress", 1.10, 18, ("tahıl", "sulu", "kooperatif"), 50),
    ProductSpec("CAN %26 (50 kg)", "gübre", "azotlu", "çuval", 520, 0.13, "top_dress", 0.70, 15, ("tahıl", "sulu"), 50),
    ProductSpec("Amonyum Sülfat %21 (50 kg)", "gübre", "azotlu", "çuval", 430, 0.14, "top_dress", 0.50, 12, ("sulu", "bahçe"), 50),
    ProductSpec("DAP 18-46-0 (50 kg)", "gübre", "taban", "çuval", 980, 0.11, "base_fert", 1.30, 16, ("tahıl", "sulu", "kooperatif"), 50),
    ProductSpec("Kompoze 20-20-0 (50 kg)", "gübre", "taban", "çuval", 760, 0.12, "base_fert", 1.00, 15, ("tahıl", "sulu", "kooperatif"), 50),
    ProductSpec("Kompoze 15-15-15 (50 kg)", "gübre", "taban", "çuval", 820, 0.13, "base_fert", 0.60, 10, ("sulu", "bahçe"), 50),
    ProductSpec("Potasyum Sülfat (25 kg)", "gübre", "taban", "çuval", 690, 0.16, "foliar", 0.30, 6, ("bahçe", "sulu"), 20),
    ProductSpec("Organik Solucan Gübresi (25 kg)", "gübre", "organik", "çuval", 260, 0.25, "base_fert", 0.30, 8, ("bahçe",), 20),
    ProductSpec("Yaprak Gübresi Mikro Element (1 L)", "gübre", "yaprak", "litre", 180, 0.30, "foliar", 0.60, 5, ("bahçe", "sulu"), 24),
    ProductSpec("Hümik Asit Sıvı (5 L)", "gübre", "yaprak", "bidon", 520, 0.28, "foliar", 0.35, 3, ("bahçe", "sulu"), 12),
    # --- tohum (seed)
    ProductSpec("Ekmeklik Buğday Tohumu (50 kg)", "tohum", "hububat", "çuval", 900, 0.12, "autumn_seed", 1.20, 25, ("tahıl", "kooperatif"), 40, 365),
    ProductSpec("Makarnalık Buğday Tohumu (50 kg)", "tohum", "hububat", "çuval", 960, 0.12, "autumn_seed", 0.60, 20, ("tahıl",), 40, 365),
    ProductSpec("Arpa Tohumu (50 kg)", "tohum", "hububat", "çuval", 780, 0.12, "autumn_seed", 0.90, 20, ("tahıl", "besici"), 40, 365),
    ProductSpec("Hibrit Mısır Tohumu (25.000 tane)", "tohum", "endüstriyel", "torba", 2400, 0.15, "spring_seed", 0.70, 8, ("sulu", "besici"), 20, 365),
    ProductSpec("Ayçiçeği Tohumu (150.000 tane)", "tohum", "endüstriyel", "torba", 3100, 0.15, "spring_seed", 0.50, 5, ("sulu",), 20, 365),
    ProductSpec("Şeker Pancarı Tohumu (100.000 tane)", "tohum", "endüstriyel", "ünite", 4200, 0.14, "spring_seed", 0.35, 4, ("sulu",), 10, 365),
    ProductSpec("Nohut Tohumu (25 kg)", "tohum", "baklagil", "çuval", 1100, 0.15, "spring_seed", 0.30, 6, ("tahıl",), 20, 365),
    ProductSpec("Yonca Tohumu (1 kg)", "tohum", "yem bitkisi", "kg", 420, 0.20, "spring_seed", 0.40, 15, ("besici",), 50, 365),
    ProductSpec("Fiğ Tohumu (25 kg)", "tohum", "yem bitkisi", "çuval", 650, 0.18, "autumn_seed", 0.30, 6, ("besici",), 20, 365),
    # --- zirai ilaç (crop protection)
    ProductSpec("Geniş Yapraklı Herbisit (1 L)", "zirai ilaç", "herbisit", "litre", 380, 0.22, "herbicide", 0.90, 6, ("tahıl", "kooperatif"), 24, 730),
    ProductSpec("Dar Yapraklı Herbisit (1 L)", "zirai ilaç", "herbisit", "litre", 520, 0.22, "herbicide", 0.70, 5, ("tahıl",), 24, 730),
    ProductSpec("Mısır Herbisiti (1 L)", "zirai ilaç", "herbisit", "litre", 610, 0.22, "herbicide", 0.40, 5, ("sulu",), 24, 730),
    ProductSpec("Total Herbisit (5 L)", "zirai ilaç", "herbisit", "bidon", 1150, 0.20, "herbicide", 0.30, 2, ("bahçe", "sulu"), 12, 730),
    ProductSpec("Sistemik İnsektisit (1 L)", "zirai ilaç", "insektisit", "litre", 690, 0.24, "spray", 0.70, 4, ("sulu", "bahçe"), 24, 730),
    ProductSpec("Kontak İnsektisit (500 ml)", "zirai ilaç", "insektisit", "şişe", 310, 0.25, "spray", 0.60, 4, ("bahçe", "tahıl"), 24, 730),
    ProductSpec("Sistemik Fungisit (500 ml)", "zirai ilaç", "fungisit", "şişe", 450, 0.24, "spray", 0.60, 4, ("bahçe", "tahıl"), 24, 730),
    ProductSpec("Bakırlı Fungisit (1 kg)", "zirai ilaç", "fungisit", "kg", 290, 0.25, "spray", 0.50, 5, ("bahçe",), 25, 730),
    ProductSpec("Akarisit (250 ml)", "zirai ilaç", "akarisit", "şişe", 540, 0.26, "spray", 0.30, 3, ("bahçe",), 20, 730),
    ProductSpec("Sıçan Yemi (1 kg)", "zirai ilaç", "rodentisit", "kg", 160, 0.30, "flat", 0.15, 3, ("tahıl", "besici"), 20, 730),
    # --- sulama (irrigation)
    ProductSpec("Damla Sulama Borusu 16 mm (400 m)", "sulama", "boru", "rulo", 1800, 0.18, "irrigation", 0.55, 6, ("sulu", "bahçe"), 10),
    ProductSpec("PE Boru 63 mm (100 m)", "sulama", "boru", "rulo", 3200, 0.16, "irrigation", 0.25, 2, ("sulu", "kooperatif"), 5),
    ProductSpec("Yağmurlama Başlığı", "sulama", "ekipman", "adet", 140, 0.30, "irrigation", 0.35, 12, ("sulu",), 50),
    ProductSpec("Disk Filtre 2 inç", "sulama", "ekipman", "adet", 950, 0.25, "irrigation", 0.20, 1, ("sulu", "bahçe"), 5),
    ProductSpec("Sulama Vanası 2 inç", "sulama", "ekipman", "adet", 420, 0.28, "irrigation", 0.20, 2, ("sulu", "bahçe"), 10),
    # --- yem (feed)
    ProductSpec("Süt Yemi 19 HP (50 kg)", "yem", "büyükbaş", "çuval", 610, 0.10, "feed", 1.10, 20, ("besici",), 50),
    ProductSpec("Besi Yemi (50 kg)", "yem", "büyükbaş", "çuval", 570, 0.10, "feed", 0.90, 20, ("besici",), 50),
    ProductSpec("Buzağı Büyütme Yemi (50 kg)", "yem", "büyükbaş", "çuval", 690, 0.12, "feed", 0.40, 6, ("besici",), 20),
    ProductSpec("Koyun Yemi (50 kg)", "yem", "küçükbaş", "çuval", 540, 0.11, "feed", 0.50, 10, ("besici",), 30),
    ProductSpec("Mineral Yalama Taşı (5 kg)", "yem", "katkı", "adet", 160, 0.30, "flat", 0.30, 6, ("besici",), 40),
]
# fmt: on

FIRST_NAMES_M = [
    "Ahmet",
    "Mehmet",
    "Mustafa",
    "Ali",
    "Hüseyin",
    "Hasan",
    "İbrahim",
    "İsmail",
    "Osman",
    "Yusuf",
    "Murat",
    "Ömer",
    "Ramazan",
    "Halil",
    "Süleyman",
    "Abdullah",
    "Mahmut",
    "Recep",
    "Salih",
    "Kemal",
    "Fatih",
    "Kadir",
    "Emre",
    "Yaşar",
    "Bayram",
    "Cemal",
    "Durmuş",
    "Erkan",
    "Veli",
    "Nuri",
    "Şükrü",
    "Tuncay",
]
FIRST_NAMES_F = [
    "Fatma",
    "Ayşe",
    "Emine",
    "Hatice",
    "Zeynep",
    "Elif",
    "Meryem",
    "Şerife",
    "Zehra",
    "Sultan",
    "Hanife",
    "Havva",
    "Gülsüm",
    "Esra",
    "Hacer",
    "Nuran",
]
LAST_NAMES = [
    "Yılmaz",
    "Kaya",
    "Demir",
    "Çelik",
    "Şahin",
    "Yıldız",
    "Yıldırım",
    "Öztürk",
    "Aydın",
    "Özdemir",
    "Arslan",
    "Doğan",
    "Kılıç",
    "Aslan",
    "Çetin",
    "Kara",
    "Koç",
    "Kurt",
    "Özkan",
    "Şimşek",
    "Polat",
    "Korkmaz",
    "Karaca",
    "Tekin",
    "Erdoğan",
    "Uçar",
    "Bozkurt",
    "Gündoğdu",
    "Aksoy",
    "Ekinci",
    "Toprak",
    "Tarlacı",
    "Sarı",
    "Kocabaş",
    "Güneş",
    "Duman",
    "Akbulut",
    "Başaran",
    "Bulut",
    "Ateş",
]
VILLAGES = [
    "Kızılören",
    "Karaağaç",
    "Yenice",
    "Sarıkaya",
    "Akpınar",
    "Dereköy",
    "Çamlıca",
    "Gökçeyurt",
    "Kuyulu",
    "Ortaköy",
    "Söğütlü",
    "Taşpınar",
    "Hacılar",
    "Yassıören",
    "Ilıca",
    "Köprübaşı",
    "Merkez",
    "Esentepe",
]
CUSTOMER_TYPES = {  # segment -> (customer_type, share)
    "tahıl": ("çiftçi", 0.42),
    "sulu": ("çiftçi", 0.27),
    "besici": ("besici", 0.15),
    "bahçe": ("bahçe", 0.13),
    "kooperatif": ("kooperatif", 0.03),
}


def monthly_inflation(month_index: int) -> float:
    """Monthly price inflation, cooling over time (month_index 0 = Jan 2024)."""
    if month_index < 12:
        return 0.030
    if month_index < 24:
        return 0.022
    return 0.017


def price_index(dates: pd.DatetimeIndex | pd.Series) -> np.ndarray:
    d = pd.DatetimeIndex(dates)
    months = (d.year - START_DATE.year) * 12 + (d.month - 1)
    max_m = int(months.max()) + 1
    idx = np.ones(max_m + 1)
    for m in range(1, max_m + 1):
        idx[m] = idx[m - 1] * (1 + monthly_inflation(m - 1))
    return idx[np.asarray(months)]


def make_products() -> pd.DataFrame:
    rows = []
    for i, p in enumerate(PRODUCTS, start=1):
        rows.append(
            {
                "product_id": i,
                "product_name": p.name,
                "category": p.category,
                "subcategory": p.subcategory,
                "unit": p.unit,
                "supplier": SUPPLIERS[p.category],
            }
        )
    return pd.DataFrame(rows)


def make_customers(rng: np.random.Generator, n: int = 320) -> pd.DataFrame:
    segs = list(CUSTOMER_TYPES)
    shares = np.array([CUSTOMER_TYPES[s][1] for s in segs])
    seg = rng.choice(segs, size=n, p=shares / shares.sum())
    rows = []
    used: set[str] = set()
    village_w = rng.dirichlet(np.ones(len(VILLAGES)) * 2.0)
    for i in range(n):
        s = seg[i]
        village = rng.choice(VILLAGES, p=village_w)
        if s == "kooperatif":
            name = f"{village} Tarımsal Kalkınma Kooperatifi"
            k = 2
            while name in used:
                name = f"{village} {k}. Tarımsal Kalkınma Kooperatifi"
                k += 1
        else:
            while True:
                first = rng.choice(FIRST_NAMES_F if rng.random() < 0.12 else FIRST_NAMES_M)
                name = f"{first} {rng.choice(LAST_NAMES)}"
                if name not in used:
                    break
        used.add(name)
        ctype = CUSTOMER_TYPES[s][0]
        limit = {"çiftçi": 60_000, "besici": 80_000, "bahçe": 40_000, "kooperatif": 600_000}[ctype]
        limit = float(round(limit * rng.choice([0.5, 1.0, 1.0, 1.5, 2.0]), -3))
        reg = START_DATE - dt.timedelta(days=int(rng.integers(30, 3000)))
        if rng.random() < 0.18:  # some customers join during the data period
            reg = START_DATE + dt.timedelta(days=int(rng.integers(0, 900)))
        rows.append(
            {
                "customer_id": i + 1,
                "full_name": name,
                "village": village,
                "customer_type": ctype,
                "segment": s,
                "registered_on": reg,
                "credit_limit": limit,
            }
        )
    return pd.DataFrame(rows)


def _open_days() -> pd.DatetimeIndex:
    days = pd.date_range(START_DATE, SNAPSHOT_DATE, freq="D")
    return days[days.day_of_week != 6]  # closed on Sundays


def generate(seed: int = SEED) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    products = make_products()
    customers = make_customers(rng)
    days = _open_days()
    n_days = len(days)
    month0 = days.month.values - 1
    years_in = (days - pd.Timestamp(START_DATE)).days.values / 365.0
    trend = 1.0 + 0.08 * years_in
    dow = np.where(days.day_of_week.values == 5, 0.7, 1.0)  # Saturdays are quieter
    pidx = price_index(days)

    # customer activity and join dates
    activity = rng.lognormal(0.0, 0.7, len(customers))
    activity[customers["customer_type"].values == "kooperatif"] *= 2.5
    reg = pd.to_datetime(customers["registered_on"]).values

    sale_rows = []
    lot_rows = []
    for pid, spec in enumerate(PRODUCTS, start=1):
        season = np.array(SEASON[spec.season])[month0]
        # weekly purchasing noise: the dealer's own guess is imperfect
        lam = spec.rate * season * trend * dow
        n_lines = rng.poisson(lam)
        # customer weights for this product
        seg_match = customers["segment"].isin(spec.segments).values
        cw = activity * np.where(seg_match, 1.0, 0.03)
        lead = int(rng.integers(3, 11))
        unit_cost0 = spec.base_cost * rng.uniform(0.95, 1.05)

        stock = 0.0
        on_order: list[tuple[int, float]] = []  # (arrival day index, qty)
        # opening stock: about 4 weeks of season-average demand
        opening = round(max(spec.pack, spec.rate * spec.qty * 24) / spec.pack) * spec.pack
        lot_rows.append((pid, START_DATE - dt.timedelta(days=4), opening, unit_cost0 * 0.98, spec))
        stock = float(opening)
        expected_daily = spec.rate * np.array(SEASON[spec.season]) * spec.qty * 1.08

        for di in range(n_days):
            day = days[di]
            # receive arrivals
            arrived = [q for (a, q) in on_order if a == di]
            if arrived:
                stock += sum(arrived)
                on_order = [(a, q) for (a, q) in on_order if a != di]
            # weekly order review on Mondays
            if day.day_of_week == 0:
                horizon = [days[min(di + k, n_days - 1)].month - 1 for k in range(0, 36)]
                need = float(sum(expected_daily[m] for m in horizon)) * rng.normal(1.0, 0.25)
                pipeline = stock + sum(q for _, q in on_order)
                if pipeline < 0.55 * need:
                    qty = max(spec.pack, round((need - pipeline) / spec.pack) * spec.pack)
                    arrival = di + max(1, lead + int(rng.integers(-1, 3)))
                    if arrival < n_days:
                        on_order.append((arrival, float(qty)))
                        cost = unit_cost0 * pidx[di] * rng.normal(1.0, 0.03)
                        if qty >= 10 * spec.pack:
                            cost *= 0.97  # volume discount from supplier
                        lot_rows.append((pid, days[arrival].date(), qty, cost, spec))
            # sales of the day
            for _ in range(n_lines[di]):
                if stock <= 0:
                    break
                eligible = reg <= np.datetime64(day.date())
                w = cw * eligible
                cid = int(rng.choice(len(customers), p=w / w.sum())) + 1
                ctype = customers.at[cid - 1, "customer_type"]
                q = rng.lognormal(np.log(spec.qty), 0.55)
                if ctype == "kooperatif":
                    q *= 5
                q = max(1.0, round(q))
                q = min(q, stock)
                stock -= q
                list_price = unit_cost0 * pidx[di] * (1 + spec.markup)
                disc = 0.0
                if ctype == "kooperatif":
                    disc = 0.05
                elif q >= 3 * spec.qty:
                    disc = 0.03
                sale_rows.append((day.date(), cid, pid, q, round(list_price, 2), disc))

    sales = pd.DataFrame(
        sale_rows,
        columns=["sale_date", "customer_id", "product_id", "quantity", "unit_price", "discount_rate"],
    ).sort_values(["sale_date", "customer_id", "product_id"], kind="stable")
    # merge same customer/day/product lines, then group lines into invoices
    sales = sales.groupby(["sale_date", "customer_id", "product_id"], as_index=False).agg(
        quantity=("quantity", "sum"), unit_price=("unit_price", "first"), discount_rate=("discount_rate", "max")
    )
    sales["line_total"] = (sales["quantity"] * sales["unit_price"] * (1 - sales["discount_rate"])).round(2)
    inv_keys = sales[["sale_date", "customer_id"]].drop_duplicates().reset_index(drop=True)
    inv_keys["invoice_no"] = [f"F{d.year}-{i + 1:05d}" for i, d in enumerate(pd.to_datetime(inv_keys["sale_date"]))]
    # payment type per invoice: credit is common in planting seasons
    inv_month = pd.to_datetime(inv_keys["sale_date"]).dt.month.values
    ctype = customers.set_index("customer_id").loc[inv_keys["customer_id"], "customer_type"].values
    p_credit = np.where(np.isin(inv_month, [3, 4, 5, 9, 10, 11]), 0.55, 0.30)
    p_credit = np.where(ctype == "kooperatif", 0.80, p_credit)
    p_credit = np.where(ctype == "besici", p_credit * 0.7, p_credit)
    inv_keys["payment_type"] = np.where(rng.random(len(inv_keys)) < p_credit, "veresiye", "peşin")
    sales = sales.merge(inv_keys, on=["sale_date", "customer_id"])
    sales = sales.sort_values(["sale_date", "invoice_no", "product_id"]).reset_index(drop=True)
    sales.insert(0, "sale_id", np.arange(1, len(sales) + 1))
    sales = sales[
        [
            "sale_id",
            "invoice_no",
            "sale_date",
            "customer_id",
            "product_id",
            "quantity",
            "unit_price",
            "discount_rate",
            "line_total",
            "payment_type",
        ]
    ]

    payments = _make_payments(rng, sales, customers)

    lots = (
        pd.DataFrame(
            [
                {
                    "product_id": pid,
                    "supplier": SUPPLIERS[spec.category],
                    "purchase_date": d,
                    "quantity": float(q),
                    "unit_cost": round(float(c), 2),
                    "expiry_date": (d + dt.timedelta(days=spec.shelf_days)) if spec.shelf_days else None,
                }
                for (pid, d, q, c, spec) in lot_rows
                if d <= SNAPSHOT_DATE
            ]
        )
        .sort_values(["purchase_date", "product_id"])
        .reset_index(drop=True)
    )
    lots.insert(0, "lot_id", np.arange(1, len(lots) + 1))

    customers = customers.drop(columns=["segment"])
    return {"products": products, "customers": customers, "purchase_lots": lots, "sales": sales, "payments": payments}


def _make_payments(rng: np.random.Generator, sales: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    """Credit (veresiye) invoices are mostly paid after harvest, in one or two parts."""
    credit = (
        sales[sales["payment_type"] == "veresiye"]
        .groupby(["invoice_no", "sale_date", "customer_id"], as_index=False)["line_total"]
        .sum()
    )
    rows = []
    for r in credit.itertuples(index=False):
        d = pd.Timestamp(r.sale_date)
        if d.month >= 9:  # autumn purchase -> paid after next summer's harvest
            due = pd.Timestamp(d.year + 1, 7, 15)
        elif d.month <= 6:
            due = pd.Timestamp(d.year, 7, 20)
        else:
            due = d + pd.Timedelta(days=60)
        u = rng.random()
        if u < 0.07:
            continue  # bad debt, never paid
        parts = 2 if (r.line_total > 30_000 and rng.random() < 0.5) else 1
        share = [1.0] if parts == 1 else [0.5, 0.5]
        if u < 0.15:
            share = [s * 0.6 for s in share]  # partially paid so far
        for k, s in enumerate(share):
            pay_day = due + pd.Timedelta(days=int(rng.gamma(2.0, 20.0)) + 45 * k)
            if pay_day.date() > SNAPSHOT_DATE:
                continue
            if pay_day.day_of_week == 6:
                pay_day += pd.Timedelta(days=1)
                if pay_day.date() > SNAPSHOT_DATE:
                    continue
            rows.append((pay_day.date(), r.customer_id, round(r.line_total * s, 2)))
    pay = pd.DataFrame(rows, columns=["payment_date", "customer_id", "amount"])
    pay = pay.groupby(["payment_date", "customer_id"], as_index=False)["amount"].sum()
    pay["method"] = rng.choice(["nakit", "havale", "kart"], size=len(pay), p=[0.45, 0.45, 0.10])
    pay = pay.sort_values(["payment_date", "customer_id"]).reset_index(drop=True)
    pay.insert(0, "payment_id", np.arange(1, len(pay) + 1))
    return pay


DDL = """
CREATE TABLE products (
    product_id   INTEGER PRIMARY KEY,
    product_name VARCHAR NOT NULL,
    category     VARCHAR NOT NULL,
    subcategory  VARCHAR NOT NULL,
    unit         VARCHAR NOT NULL,
    supplier     VARCHAR NOT NULL
);
CREATE TABLE customers (
    customer_id   INTEGER PRIMARY KEY,
    full_name     VARCHAR NOT NULL,
    village       VARCHAR NOT NULL,
    customer_type VARCHAR NOT NULL,
    registered_on DATE NOT NULL,
    credit_limit  DOUBLE NOT NULL
);
CREATE TABLE purchase_lots (
    lot_id        INTEGER PRIMARY KEY,
    product_id    INTEGER NOT NULL REFERENCES products(product_id),
    supplier      VARCHAR NOT NULL,
    purchase_date DATE NOT NULL,
    quantity      DOUBLE NOT NULL,
    unit_cost     DOUBLE NOT NULL,
    expiry_date   DATE
);
CREATE TABLE sales (
    sale_id       INTEGER PRIMARY KEY,
    invoice_no    VARCHAR NOT NULL,
    sale_date     DATE NOT NULL,
    customer_id   INTEGER NOT NULL REFERENCES customers(customer_id),
    product_id    INTEGER NOT NULL REFERENCES products(product_id),
    quantity      DOUBLE NOT NULL,
    unit_price    DOUBLE NOT NULL,
    discount_rate DOUBLE NOT NULL,
    line_total    DOUBLE NOT NULL,
    payment_type  VARCHAR NOT NULL
);
CREATE TABLE payments (
    payment_id   INTEGER PRIMARY KEY,
    payment_date DATE NOT NULL,
    customer_id  INTEGER NOT NULL REFERENCES customers(customer_id),
    amount       DOUBLE NOT NULL,
    method       VARCHAR NOT NULL
);
CREATE VIEW stock_on_hand AS
SELECT p.product_id, p.product_name,
       COALESCE(b.bought, 0) - COALESCE(s.sold, 0) AS quantity
FROM products p
LEFT JOIN (SELECT product_id, SUM(quantity) AS bought FROM purchase_lots GROUP BY product_id) b USING (product_id)
LEFT JOIN (SELECT product_id, SUM(quantity) AS sold FROM sales GROUP BY product_id) s USING (product_id);
CREATE VIEW customer_balance AS
SELECT c.customer_id, c.full_name,
       COALESCE(v.credit_sales, 0) AS credit_sales,
       COALESCE(p.paid, 0) AS paid,
       CASE WHEN ABS(COALESCE(v.credit_sales, 0) - COALESCE(p.paid, 0)) < 0.05 THEN 0
            ELSE ROUND(COALESCE(v.credit_sales, 0) - COALESCE(p.paid, 0), 2) END AS balance
FROM customers c
LEFT JOIN (SELECT customer_id, SUM(line_total) AS credit_sales FROM sales
           WHERE payment_type = 'veresiye' GROUP BY customer_id) v USING (customer_id)
LEFT JOIN (SELECT customer_id, SUM(amount) AS paid FROM payments GROUP BY customer_id) p USING (customer_id);
"""


def build_database(path=DB_PATH, seed: int = SEED) -> dict[str, int]:
    tables = generate(seed)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = duckdb.connect(str(path))
    try:
        con.execute(DDL)
        for name in ["products", "customers", "purchase_lots", "sales", "payments"]:
            df = tables[name]  # noqa: F841  (referenced by DuckDB replacement scan)
            con.execute(f"INSERT INTO {name} SELECT * FROM df")
        counts = {n: con.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in tables}
    finally:
        con.close()
    return counts


if __name__ == "__main__":
    counts = build_database()
    for k, v in counts.items():
        print(f"{k:15s} {v:>7,d}")
    print(f"-> {DB_PATH}")
