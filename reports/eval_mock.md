# Evaluation report: `mock(rules)`

50 Turkish questions, scored by execution accuracy (result-set equality). Run 2026-12-14T09:14:04.

| metric | correct | accuracy |
|---|---|---|
| relaxed (extra columns allowed) | 33/50 | **66%** |
| strict (exact columns) | 24/50 | 48% |

## By question type

| type | n | relaxed | strict |
|---|---|---|---|
| alacak | 8 | 38% | 38% |
| gruplama | 8 | 75% | 75% |
| karşılaştırma | 4 | 50% | 50% |
| maliyet | 5 | 40% | 40% |
| mevsim | 2 | 50% | 0% |
| müşteri | 2 | 100% | 100% |
| stok | 5 | 60% | 40% |
| sıralama | 6 | 100% | 0% |
| toplam | 4 | 75% | 75% |
| zaman | 6 | 83% | 67% |

## Failure kinds

| kind | count |
|---|---|
| wrong_result | 17 |

## Failed questions

- **#3 [toplam]** Kaç kayıtlı müşterimiz var?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(s.line_total) FROM sales s`  
  got `[[325160000.0]]` expected `[[320.0]]`
- **#10 [zaman]** Son 30 günde hiç satılmayan ürünler hangileri?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(s.line_total) FROM sales s WHERE s.sale_date > DATE '2026-10-31'`  
  got `[[24620000.0]]` expected `[['Potasyum Sülfat (25 kg)'], ['Yaprak Gübresi Mikro Element (1 L)'], ['Hümik Asit Sıvı (5 L)']]`
- **#21 [gruplama]** Bayide hangi kategoride kaç ürün var?  
  kind: `wrong_result`  
  predicted: `SELECT p.category, SUM(s.line_total) FROM sales s JOIN products p USING (product_id) GROUP BY 1 ORDER BY 1`  
  got `[['gübre', 129200000.0], ['sulama', 15711000.0], ['tohum', 104710000.0]]` expected `[['gübre', 11.0], ['tohum', 9.0], ['zirai ilaç', 10.0]]`
- **#24 [gruplama]** Yem kategorisinde 2026 Ekim ve Kasım aylarında kaç çuval/adet satıldı? Aylara göre ver.  
  kind: `wrong_result`  
  predicted: `SELECT p.category, SUM(s.quantity) FROM sales s JOIN products p USING (product_id) WHERE year(s.sale_date) = 2026 GROUP BY 1 ORDER BY 1`  
  got `[['gübre', 37726.0], ['sulama', 2832.0], ['tohum', 19306.0]]` expected `[[10.0, 1702.0], [11.0, 2292.0]]`
- **#26 [alacak]** En çok borcu olan 5 müşteri kim?  
  kind: `wrong_result`  
  predicted: `SELECT c.full_name, SUM(s.line_total) FROM sales s JOIN customers c USING (customer_id) GROUP BY 1 ORDER BY 2 DESC LIMIT 5`  
  got `[['Akpınar Tarımsal Kalkınma Kooperatifi', 15075000.0], ['Köprübaşı Tarımsal Kalkınma Kooperatifi', 6655300.0], ['Cemal Ateş', 6551300.0]]` expected `[['Akpınar Tarımsal Kalkınma Kooperatifi'], ['Köprübaşı Tarımsal Kalkınma Kooperatifi'], ['Dereköy Tarımsal Kalkınma Kooperatifi']]`
- **#27 [alacak]** Kredi limitini aşan müşteriler hangileri?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(s.line_total) FROM sales s`  
  got `[[325160000.0]]` expected `[['İsmail Tekin'], ['Osman Bulut'], ['Nuri Öztürk']]`
- **#30 [alacak]** Açık borcu olduğu halde 2026'da hiç ödeme yapmamış kaç müşteri var?  
  kind: `wrong_result`  
  predicted: `SELECT COUNT(DISTINCT s.customer_id) FROM sales s WHERE year(s.sale_date) = 2026`  
  got `[[319.0]]` expected `[[10.0]]`
- **#31 [alacak]** Akpınar Tarımsal Kalkınma Kooperatifi'nin güncel borcu ne kadar?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(s.line_total) FROM sales s JOIN customers c USING (customer_id) WHERE c.full_name = 'Akpınar Tarımsal Kalkınma Kooperatifi' AND c.village = 'Akpınar'`  
  got `[[15075000.0]]` expected `[[5045100.0]]`
- **#32 [alacak]** Kooperatiflerin toplam açık borcu ne kadar?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(s.line_total) FROM sales s JOIN customers c USING (customer_id) WHERE c.customer_type = 'kooperatif'`  
  got `[[31348000.0]]` expected `[[9592500.0]]`
- **#33 [stok]** Stoğu biten ürünler hangileri?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(s.line_total) FROM sales s`  
  got `[[325160000.0]]` expected `[['Kompoze 20-20-0 (50 kg)'], ['Geniş Yapraklı Herbisit (1 L)'], ['Mısır Herbisiti (1 L)']]`
- **#36 [stok]** Son kullanma tarihi önümüzdeki 90 gün içinde dolan alış partileri hangileri?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(l.quantity * l.unit_cost) FROM purchase_lots l`  
  got `[[286830000.0]]` expected `[[320.0], [325.0], [348.0]]`
- **#38 [maliyet]** Üre gübresinin 2026'daki ortalama birim alış maliyeti ne kadar?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(l.quantity * l.unit_cost) FROM purchase_lots l WHERE year(l.purchase_date) = 2026`  
  got `[[129270000.0]]` expected `[[1204.8]]`
- **#39 [maliyet]** 2025'te kategorilere göre brüt kâr ne kadar?  
  kind: `wrong_result`  
  predicted: `SELECT p.category, SUM(s.line_total) FROM sales s JOIN products p USING (product_id) WHERE year(s.sale_date) = 2025 GROUP BY 1 ORDER BY 1`  
  got `[['gübre', 42945000.0], ['sulama', 5443900.0], ['tohum', 33252000.0]]` expected `[['sulama', 962100.0], ['yem', 2534500.0], ['gübre', 5701800.0]]`
- **#40 [maliyet]** 2026'da brüt kâr marjı en yüksek 3 ürün hangileri?  
  kind: `wrong_result`  
  predicted: `SELECT p.product_name, SUM(s.line_total) FROM sales s JOIN products p USING (product_id) WHERE year(s.sale_date) = 2026 GROUP BY 1 ORDER BY 2 DESC LIMIT 3`  
  got `[['DAP 18-46-0 (50 kg)', 17754000.0], ['Ekmeklik Buğday Tohumu (50 kg)', 16769000.0], ['Üre %46 (50 kg)', 13132000.0]]` expected `[['Yaprak Gübresi Mikro Element (1 L)'], ['Yağmurlama Başlığı'], ['Hümik Asit Sıvı (5 L)']]`
- **#43 [karşılaştırma]** 2026'nın ilk 11 ayındaki ciro, 2025'in aynı dönemine göre yüzde kaç değişti?  
  kind: `wrong_result`  
  predicted: `SELECT SUM(s.line_total) FROM sales s WHERE year(s.sale_date) IN (2025, 2026)`  
  got `[[251330000.0]]` expected `[[40.398]]`
- **#45 [karşılaştırma]** Bu yıl ilk kez alışveriş yapan kaç müşteri var?  
  kind: `wrong_result`  
  predicted: `SELECT COUNT(DISTINCT s.customer_id) FROM sales s WHERE year(s.sale_date) = 2026`  
  got `[[319.0]]` expected `[[12.0]]`
- **#47 [mevsim]** Ekmeklik buğday tohumu aylara göre toplam kaç çuval satılmış?  
  kind: `wrong_result`  
  predicted: `SELECT month(s.sale_date), SUM(s.quantity) FROM sales s JOIN products p USING (product_id) WHERE p.category = 'tohum' GROUP BY 1 ORDER BY 1`  
  got `[[2.0, 134.0], [3.0, 2240.0], [4.0, 5570.0]]` expected `[[3.0, 140.0], [4.0, 104.0], [8.0, 278.0]]`
