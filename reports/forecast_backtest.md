# Demand forecast backtest

Weekly units per product, 40 products, horizon 1-8 weeks, 23 rolling origins (2025-11-24 to 2026-09-28).

| model | WAPE | bias |
|---|---|---|
| seasonal_ratio | 46.1% | -1.2% |
| naive_seasonal | 51.1% | -7.2% |
| moving_average | 87.0% | -11.1% |

`seasonal_ratio` has the lowest WAPE of the three for 27 of 40 products.

WAPE by horizon (weeks ahead):

| model | h1 | h2 | h3 | h4 | h5 | h6 | h7 | h8 |
|---|---|---|---|---|---|---|---|---|
| moving_average | 61% | 68% | 75% | 83% | 90% | 98% | 104% | 108% |
| naive_seasonal | 54% | 50% | 53% | 49% | 52% | 48% | 54% | 49% |
| seasonal_ratio | 50% | 44% | 50% | 43% | 48% | 42% | 48% | 45% |

## Reorder alerts on 2026-11-30 (lead time 2 weeks assumed)

| level | product | stock | 6-week forecast | suggested order |
|---|---|---|---|---|
| stok bitti | Süt Yemi 19 HP (50 kg) | 0 çuval | 1901.1 | 2164 |
| stok bitti | Kompoze 20-20-0 (50 kg) | 0 çuval | 178.2 | 246 |
| stok bitti | Mısır Herbisiti (1 L) | 0 litre | 1.4 | 3 |
| kritik | Üre %46 (50 kg) | 17 çuval | 489.6 | 508 |
| kritik | Amonyum Nitrat %33 (50 kg) | 66 çuval | 204.3 | 169 |
| sipariş ver | Ekmeklik Buğday Tohumu (50 kg) | 386 çuval | 913.9 | 718 |
| sipariş ver | Koyun Yemi (50 kg) | 132 çuval | 403.4 | 350 |
| sipariş ver | Amonyum Sülfat %21 (50 kg) | 32 çuval | 93.3 | 80 |
| sipariş ver | Sıçan Yemi (1 kg) | 15 kg | 31.6 | 29 |
