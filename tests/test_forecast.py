from kobi.forecast import backtest, forecast_now, reorder_alerts, weekly_demand


def test_model_beats_baselines(con):
    m = weekly_demand(con)
    bt = backtest(m)
    o = bt["overall"]
    assert o["seasonal_ratio"]["wape"] < o["naive_seasonal"]["wape"] < o["moving_average"]["wape"]
    alerts = reorder_alerts(m, forecast_now(m, bt), con)
    assert len(alerts) == m.shape[1]
    assert set(alerts["level"]) <= {"stok bitti", "kritik", "sipariş ver", "yeterli"}
    # an out-of-season product with zero forecast never triggers an alert
    quiet = alerts[alerts["forecast_6w"] == 0]
    assert (quiet["level"] == "yeterli").all()
