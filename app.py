"""Local app: ask live questions against the synthetic dealer database.

    streamlit run app.py

Provider: Claude if ANTHROPIC_API_KEY is set, else a running Ollama, else the offline mock.
"""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from kobi.assistant import ask
from kobi.config import DB_PATH, REPORTS_DIR, SNAPSHOT_DATE
from kobi.db import connect
from kobi.providers import get_provider

st.set_page_config(page_title="KOBİ Veri Asistanı", layout="wide")

if not DB_PATH.exists():
    from kobi.datagen import build_database

    with st.spinner("Sentetik veri üretiliyor…"):
        build_database()


@st.cache_resource
def _provider(kind: str):
    return get_provider(kind)


st.title("KOBİ Veri Asistanı")
st.caption(f"Karaçayır Tarım Bayii (kurgusal) · veri {SNAPSHOT_DATE} tarihine kadar")

kind = st.sidebar.selectbox("Sağlayıcı", ["auto", "anthropic", "ollama", "mock", "rules"])
try:
    provider = _provider(kind)
    st.sidebar.success(f"Kullanılan: {provider.name}")
except Exception as e:  # e.g. anthropic selected without credentials
    st.sidebar.error(f"Sağlayıcı açılamadı: {e}")
    st.stop()
phrase = st.sidebar.checkbox("Cevabı model yazsın (sayılar denetlenir)", value=True)

tab_qa, tab_fc = st.tabs(["Soru sor", "Stok uyarıları"])

with tab_qa:
    examples = [
        "Bu yıl en çok alışveriş yapan 10 müşteri kim?",
        "Kategorilere göre toplam ciro nedir?",
        "Toplam açık alacağımız ne kadar?",
        "Stoğu biten ürünler hangileri?",
        "2026 yılında aylara göre ciro nasıl?",
    ]
    q = st.text_input("Sorunuz", placeholder=examples[0])
    st.caption("Örnekler: " + " · ".join(examples))
    if q:
        con = connect()
        with st.spinner("Sorgu hazırlanıyor…"):
            a = ask(q, provider, con, phrase=phrase)
        con.close()
        st.markdown(f"### {a.answer}")
        if a.answer_source == "model-rejected":
            st.warning("Modelin yazdığı cevapta sonuçta olmayan bir sayı vardı; şablon cevap gösteriliyor.")
        st.code(a.sql or "—", language="sql")
        if a.error:
            st.error(a.error)
        if a.columns:
            st.dataframe(pd.DataFrame(a.rows, columns=a.columns), use_container_width=True)
            if a.truncated:
                st.caption("İlk 200 satır gösteriliyor.")

with tab_fc:
    path = REPORTS_DIR / "forecast.json"
    if not path.exists():
        from kobi.forecast import run

        run()
    fc = json.loads(path.read_text(encoding="utf-8"))
    alerts = pd.DataFrame(fc["alerts"])
    st.dataframe(
        alerts[["level", "product_name", "stock", "unit", "forecast_6w", "weeks_of_cover", "suggested_order"]],
        use_container_width=True,
        hide_index=True,
    )
    names = {s["product_name"]: s for s in fc["series"]}
    pick = st.selectbox("Ürün", list(names))
    s = names[pick]
    hist = pd.Series(s["history"]["qty"], index=pd.to_datetime(s["history"]["weeks"]), name="satış")
    fut = pd.Series(s["forecast"]["qty"], index=pd.to_datetime(s["forecast"]["weeks"]), name="tahmin")
    st.line_chart(pd.concat([hist, fut], axis=1))
