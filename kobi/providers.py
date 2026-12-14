"""Pluggable SQL generators.

    anthropic -> Claude via the Anthropic SDK, when ANTHROPIC_API_KEY (or an `ant auth login`
                 profile) is available.
    ollama    -> a local model through Ollama's HTTP API.
    mock      -> no network: replays recorded generations from eval/cache/*.jsonl and falls
                 back to the rule-based baseline for anything not recorded.
    rules     -> the rule-based baseline on its own (keyword intent + slot filling).

`get_provider("auto")` picks the first one that is available, in that order.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

from kobi.config import EVAL_DIR
from kobi.schema import SCHEMA_DOC

CACHE_DIR = EVAL_DIR / "cache"
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
DEFAULT_OLLAMA_MODEL = "qwen2.5-coder:7b"

SQL_SYSTEM = f"""Sen bir tarım bayisinin verisi üzerinde çalışan bir SQL asistanısın.
Kullanıcının Türkçe sorusunu, aşağıdaki DuckDB şemasına göre TEK bir SELECT sorgusuna çevir.

{SCHEMA_DOC}
KURALLAR
- Yalnızca SELECT (WITH ... SELECT dahil). Asla INSERT/UPDATE/DELETE/CREATE/COPY/ATTACH yazma.
- Sadece şemadaki tablo ve sütunları kullan. Tarih işlevleri: year(), month(), dayofweek() (Pazar=0, Cumartesi=6).
- "Hangisi / kim / hangileri" sorularında istenen adları döndür; gerekirse ölçüyü ikinci sütun olarak ekle.
- Tek bir sayı sorulduysa tek değer döndür. Ad eşleştirirken şemadaki yazımı kullan, emin değilsen LIKE kullan.
- Cevabı yalnızca ```sql ... ``` bloğu olarak ver, açıklama yazma.
"""

ANSWER_SYSTEM = """Bir tarım bayisi sahibine, veritabanı sorgusunun sonucunu kısa ve doğal Türkçe ile anlat.
Kurallar: En fazla iki cümle. Sayıları yalnızca verilen sonuç tablosundan al, yuvarlarsan Türkçe biçim kullan
(1.234.567,89 TL). Tabloda olmayan hiçbir sayı, yüzde ya da tahmin ekleme. Para birimi TL'dir."""


class Provider(Protocol):
    name: str

    def generate_sql(self, question: str) -> str: ...

    def phrase_answer(self, question: str, sql: str, table_md: str) -> str | None: ...


# ---------------------------------------------------------------- anthropic
class AnthropicProvider:
    def __init__(self, model: str | None = None, effort: str | None = None):
        import anthropic  # optional dependency

        self.model = model or os.environ.get("KOBI_CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL)
        self.effort = effort or os.environ.get("KOBI_CLAUDE_EFFORT", "high")
        self.name = f"anthropic:{self.model}"
        self._anthropic = anthropic
        self.client = anthropic.Anthropic()

    def _ask(self, system: str, user: str, max_tokens: int = 16000) -> str:
        resp = self.client.beta.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            # schema prompt is identical for every question -> cache it
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort},
            # if a safety classifier declines, let the API retry on a fallback model
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError("Model isteği reddetti (refusal).")
        return "".join(b.text for b in resp.content if b.type == "text")

    def generate_sql(self, question: str) -> str:
        return self._ask(SQL_SYSTEM, question)

    def phrase_answer(self, question: str, sql: str, table_md: str) -> str | None:
        return self._ask(ANSWER_SYSTEM, f"Soru: {question}\n\nSQL:\n{sql}\n\nSonuç tablosu:\n{table_md}", 4000)


# ------------------------------------------------------------------- ollama
class OllamaProvider:
    def __init__(self, model: str | None = None, host: str | None = None):
        self.model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
        self.host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        self.name = f"ollama:{self.model}"

    @staticmethod
    def available(host: str | None = None) -> bool:
        host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        try:
            with urllib.request.urlopen(f"{host}/api/tags", timeout=1.5):
                return True
        except (urllib.error.URLError, OSError):
            return False

    def _chat(self, system: str, user: str) -> str:
        body = json.dumps(
            {
                "model": self.model,
                "stream": False,
                "options": {"temperature": 0},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            }
        ).encode()
        req = urllib.request.Request(f"{self.host}/api/chat", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read())["message"]["content"]

    def generate_sql(self, question: str) -> str:
        return self._chat(SQL_SYSTEM, question)

    def phrase_answer(self, question: str, sql: str, table_md: str) -> str | None:
        return self._chat(ANSWER_SYSTEM, f"Soru: {question}\n\nSQL:\n{sql}\n\nSonuç tablosu:\n{table_md}")


# --------------------------------------------------------------------- mock
def normalize_question(q: str) -> str:
    # Turkish casing: str.casefold() maps "İ" to "i" + combining dot, so do I/İ by hand.
    return " ".join(q.replace("I", "ı").replace("İ", "i").lower().split())


def load_cache(path: Path | None = None) -> tuple[dict[str, str], str | None]:
    """Recorded generations. Picks KOBI_MOCK_CACHE, else the newest file in eval/cache/."""
    if path is None:
        env = os.environ.get("KOBI_MOCK_CACHE")
        if env:
            path = Path(env)
        else:
            files = sorted(CACHE_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
            path = files[0] if files else None
    if path is None or not path.exists():
        return {}, None
    out, source = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            out[normalize_question(rec["question"])] = rec["raw"]
            source = rec.get("provider", source)
    return out, source


class MockProvider:
    """Offline provider for tests and CI."""

    def __init__(self, cache_path: Path | None = None):
        from kobi.rules import RuleBasedProvider

        self.cache, source = load_cache(cache_path)
        self.rules = RuleBasedProvider()
        self.name = f"mock(replay:{source})" if self.cache else "mock(rules)"
        self.last_source = None

    def generate_sql(self, question: str) -> str:
        key = normalize_question(question)
        if key in self.cache:
            self.last_source = "replay"
            return self.cache[key]
        self.last_source = "rules"
        return self.rules.generate_sql(question)

    def phrase_answer(self, question: str, sql: str, table_md: str) -> str | None:
        return None  # template answer


def get_provider(kind: str = "auto") -> Provider:
    kind = (kind or "auto").lower()
    if kind == "auto":
        if os.environ.get("ANTHROPIC_API_KEY"):
            kind = "anthropic"
        elif OllamaProvider.available():
            kind = "ollama"
        else:
            kind = "mock"
    if kind == "anthropic":
        return AnthropicProvider()
    if kind == "ollama":
        return OllamaProvider()
    if kind == "mock":
        return MockProvider()
    if kind == "rules":
        from kobi.rules import RuleBasedProvider

        return RuleBasedProvider()
    raise ValueError(f"unknown provider: {kind}")
