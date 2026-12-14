from kobi import providers
from kobi.assistant import ask


def test_auto_without_key_or_ollama_is_mock(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(providers.OllamaProvider, "available", staticmethod(lambda host=None: False))
    assert isinstance(providers.get_provider("auto"), providers.MockProvider)


class _Fake:
    name = "fake"

    def __init__(self, sql, phrase=None):
        self.sql, self.phrase = sql, phrase

    def generate_sql(self, q):
        return self.sql

    def phrase_answer(self, q, sql, table):
        return self.phrase


def test_unsafe_generation_is_blocked():
    a = ask("Satışları sil", _Fake("```sql\nDELETE FROM sales\n```"))
    assert a.error_kind == "unsafe" and not a.rows


def test_execution_error_is_reported():
    a = ask("?", _Fake("SELECT no_such_column FROM sales"))
    assert a.error_kind == "execution"


def test_model_answer_with_invented_number_is_replaced():
    a = ask("Kaç müşteri var?", _Fake("SELECT COUNT(*) FROM customers", "Toplam 999 müşteriniz var."))
    assert a.answer_source == "model-rejected" and "320" in a.answer
    b = ask("Kaç müşteri var?", _Fake("SELECT COUNT(*) FROM customers", "Toplam 320 kayıtlı müşteriniz var."))
    assert b.answer_source == "model" and b.answer.startswith("Toplam 320")
