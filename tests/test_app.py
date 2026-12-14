from streamlit.testing.v1 import AppTest


def test_app_answers_with_mock(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    at.sidebar.selectbox[0].set_value("mock").run()
    at.text_input[0].input("Kaç kayıtlı müşterimiz var?").run()
    assert not at.exception
    assert any("Cevap" in m.value for m in at.markdown)
