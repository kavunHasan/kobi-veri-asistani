"""Schema description given to the model. Identifiers are English, notes are Turkish."""

from __future__ import annotations

from kobi.config import BUSINESS_NAME, SNAPSHOT_DATE

SCHEMA_DOC = f"""\
İşletme: {BUSINESS_NAME} (küçük bir tarım girdisi bayisi: gübre, tohum, zirai ilaç, sulama, yem).
Veritabanı: DuckDB. Veri 2024-01-01 ile {SNAPSHOT_DATE.isoformat()} arasını kapsar.
Bugün = {SNAPSHOT_DATE.isoformat()}. "Bu yıl" = 2026, "geçen yıl" = 2025, "bu ay" = 2026 Kasım,
"geçen ay" = 2026 Ekim, "son 30 gün" = sale_date > DATE '2026-10-31'.

TABLOLAR
products(product_id INTEGER PK, product_name VARCHAR, category VARCHAR, subcategory VARCHAR, unit VARCHAR, supplier VARCHAR)
  -- category değerleri: 'gübre', 'tohum', 'zirai ilaç', 'sulama', 'yem'
  -- subcategory örnekleri: 'azotlu', 'taban', 'organik', 'yaprak', 'hububat', 'endüstriyel', 'baklagil',
  --   'yem bitkisi', 'herbisit', 'insektisit', 'fungisit', 'akarisit', 'rodentisit', 'boru', 'ekipman',
  --   'büyükbaş', 'küçükbaş', 'katkı'
  -- unit: 'çuval', 'torba', 'ünite', 'kg', 'litre', 'bidon', 'şişe', 'rulo', 'adet'
  -- product_name örnekleri: 'Üre %46 (50 kg)', 'DAP 18-46-0 (50 kg)', 'Ekmeklik Buğday Tohumu (50 kg)',
  --   'Ayçiçeği Tohumu (150.000 tane)', 'Damla Sulama Borusu 16 mm (400 m)', 'Süt Yemi 19 HP (50 kg)'
customers(customer_id INTEGER PK, full_name VARCHAR, village VARCHAR, customer_type VARCHAR, registered_on DATE, credit_limit DOUBLE)
  -- customer_type: 'çiftçi', 'besici', 'bahçe', 'kooperatif'
  -- kooperatif adları '<Köy> Tarımsal Kalkınma Kooperatifi' biçimindedir
purchase_lots(lot_id INTEGER PK, product_id INTEGER FK, supplier VARCHAR, purchase_date DATE, quantity DOUBLE, unit_cost DOUBLE, expiry_date DATE NULL)
  -- bayinin tedarikçiden alışları (alış partileri). Alış tutarı = quantity * unit_cost (TL).
sales(sale_id INTEGER PK, invoice_no VARCHAR, sale_date DATE, customer_id INTEGER FK, product_id INTEGER FK,
      quantity DOUBLE, unit_price DOUBLE, discount_rate DOUBLE, line_total DOUBLE, payment_type VARCHAR)
  -- her satır bir fatura kalemidir; bir faturada birden çok satır olabilir (invoice_no).
  -- unit_price = liste fiyatı (TL), discount_rate = iskonto oranı (0.05 = %5),
  -- line_total = quantity * unit_price * (1 - discount_rate) = satırın net tutarı.
  -- payment_type: 'peşin' veya 'veresiye'
payments(payment_id INTEGER PK, payment_date DATE, customer_id INTEGER FK, amount DOUBLE, method VARCHAR)
  -- veresiye satışların tahsilatları. method: 'nakit', 'havale', 'kart'

GÖRÜNÜMLER
stock_on_hand(product_id, product_name, quantity)      -- güncel stok = toplam alış - toplam satış
customer_balance(customer_id, full_name, credit_sales, paid, balance)  -- balance = açık borç (alacağımız)

İŞ TANIMLARI
- Ciro / satış tutarı = SUM(sales.line_total).
- Fatura sayısı = COUNT(DISTINCT invoice_no). Ortalama fatura tutarı = fatura toplamlarının ortalaması.
- Ortalama alış maliyeti = ağırlıklı ortalama: SUM(quantity * unit_cost) / SUM(quantity) (purchase_lots).
- Brüt kâr (bir yıl için) = o yılın cirosu - satılan miktar * ürünün AYNI YILDAKİ ağırlıklı ortalama alış maliyeti.
  Brüt kâr marjı = brüt kâr / ciro.
- İskonto tutarı = quantity * unit_price * discount_rate.
- Tahsilat = payments.amount. Açık alacak = customer_balance.balance.
"""
