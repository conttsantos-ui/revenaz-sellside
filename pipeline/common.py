"""Utilitários compartilhados: cache de downloads, leitura dos zips da CVM,
normalização de texto e escrita de JSON."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Iterable, Iterator

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(os.environ.get("RVZ_CACHE", ROOT / ".cache"))
OUT = Path(os.environ.get("RVZ_OUT", ROOT / "terminal" / "data"))

CVM = "https://dados.cvm.gov.br/dados"
# identificação genérica e honesta do cliente: nada de fingir ser navegador
UA = "open-data-pipeline/0.1 (python-urllib)"

csv.field_size_limit(10**9)


def log(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- HTTP


def http_get(url: str, timeout: int = 120, retries: int = 4) -> bytes:
    """GET com novas tentativas e espera crescente. Levanta no último erro."""
    last: Exception | None = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:  # 4xx não melhora com retry
            last = e
            if e.code in (400, 401, 403, 404):
                raise
        except Exception as e:  # rede, timeout
            last = e
        time.sleep(2 * (2**i))
    assert last is not None
    raise last


def cached(
    url: str,
    subdir: str,
    name: str | None = None,
    max_age_h: float | None = 20,
    timeout: int = 300,
) -> Path:
    """Baixa `url` para o cache (se ausente ou mais velho que `max_age_h`) e
    devolve o caminho. `max_age_h=None` = nunca expira (documentos imutáveis)."""
    d = CACHE / subdir
    d.mkdir(parents=True, exist_ok=True)
    if name is None:
        name = url.rstrip("/").rsplit("/", 1)[-1] or hashlib.sha1(url.encode()).hexdigest()
    p = d / name
    if p.exists() and p.stat().st_size > 0:
        if max_age_h is None:
            return p
        if time.time() - p.stat().st_mtime < max_age_h * 3600:
            return p
    log("GET", url)
    data = http_get(url, timeout=timeout)
    tmp = p.with_suffix(p.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(p)
    return p


def cvm_file(path: str, max_age_h: float | None = 20) -> Path:
    """Arquivo do portal de dados abertos da CVM, ex. 'CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2026.zip'."""
    return cached(f"{CVM}/{path}", "cvm", max_age_h=max_age_h, timeout=900)


# --------------------------------------------------------------------------- CSV


def _reader(fh) -> Iterator[dict]:
    txt = io.TextIOWrapper(fh, encoding="latin-1", newline="")
    return csv.DictReader(txt, delimiter=";", quoting=csv.QUOTE_NONE)


def iter_csv(path: Path) -> Iterator[dict]:
    with open(path, "rb") as fh:
        yield from _reader(fh)


def iter_zip_csv(zip_path: Path, member: str) -> Iterator[dict]:
    """Linhas (dict) do CSV `member` dentro do zip. `member` casa por sufixo/regex."""
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if re.search(member, n)]
        if not names:
            raise KeyError(f"{member!r} não encontrado em {zip_path.name}: {z.namelist()[:6]}")
        for n in names:
            with z.open(n) as fh:
                yield from _reader(fh)


def zip_members(zip_path: Path) -> list[str]:
    with zipfile.ZipFile(zip_path) as z:
        return z.namelist()


# --------------------------------------------------------------------------- texto


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


_WS = re.compile(r"\s+")


def norm(s: str | None) -> str:
    """minúsculas, sem acento, espaços colapsados — para casar padrões."""
    if not s:
        return ""
    return _WS.sub(" ", strip_accents(s).lower()).strip()


def clean(s: str | None) -> str:
    """Só arruma espaços; preserva acentos e caixa (texto para exibir)."""
    if not s:
        return ""
    return _WS.sub(" ", s.replace("\x00", " ")).strip()


def digits(s: str | None) -> str:
    return re.sub(r"\D", "", s or "")


def to_float(s: str | None) -> float | None:
    if s is None:
        return None
    s = s.strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        try:
            return float(s.replace(".", "").replace(",", "."))
        except ValueError:
            return None


def to_int(s: str | None) -> int | None:
    f = to_float(s)
    return None if f is None else int(round(f))


_SMALL = {"de", "da", "do", "das", "dos", "e", "em", "a", "o", "para", "por", "com", "no", "na"}
_KEEP_UP = re.compile(r"^(S\.?A\.?|S/A|LTDA\.?|BR|II|III|IV|VI|VII|VIII|IX|XI|XP|BTG|[BCDFGHJKLMNPQRSTVWXZ]{2,5})$")


def _cap(w: str) -> str:
    """Capitaliza a 1ª letra do token (mesmo depois de '(' ou aspas)."""
    for i, ch in enumerate(w):
        if ch.isalpha():
            return w[:i] + ch.upper() + w[i + 1 :].lower()
    return w


_LOOSE = {"\u00b4": "\u0301", "\u00b8": "\u0327", "~": "\u0303", "^": "\u0302", "`": "\u0300", "\u00a8": "\u0308"}
_LOOSE_RE = re.compile(r"([A-Za-z])([\u00b4\u00b8~^`\u00a8])")


def fix_text(s: str | None) -> str:
    """Conserta textos de assunto da CVM: acento separado da letra ("Aquisic¸a~o") e entidades HTML sem ';'."""
    if not s:
        return ""
    s = html.unescape(s)
    s = _LOOSE_RE.sub(lambda m: unicodedata.normalize("NFC", m.group(1) + _LOOSE[m.group(2)]), s)
    return re.sub(r"\s+", " ", s).strip()


def title_pt(s: str) -> str:
    """'CIA SIDERURGICA NACIONAL' -> 'Cia Siderurgica Nacional' (só mexe se vier tudo em caixa alta)."""
    s = clean(s)
    if not s or s != s.upper():
        return s
    out = []
    for i, w in enumerate(s.split(" ")):
        lw = w.lower()
        core = w.strip("()[]\"'.,;-")
        if i and lw in _SMALL:
            out.append(lw)
        elif _KEEP_UP.match(core) or any(ch.isdigit() for ch in core):
            out.append(w)
        else:
            out.append("-".join(_cap(p) for p in w.split("-")))
    return " ".join(out)


# --------------------------------------------------------------------------- datas


def today() -> dt.date:
    env = os.environ.get("RVZ_TODAY")
    return dt.date.fromisoformat(env) if env else dt.date.today()


def parse_date(s: str | None) -> dt.date | None:
    if not s:
        return None
    s = s.strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


# --------------------------------------------------------------------------- saída


def write_json(name: str, rows, *, per_line: bool = True) -> Path:
    """Grava `terminal/data/<name>`. Listas saem com um registro por linha
    (diffs legíveis e leitura parcial fácil); objetos saem compactos."""
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / name
    enc = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    if isinstance(rows, list) and per_line:
        body = "[\n" + ",\n".join(enc(r) for r in rows) + "\n]\n"
    else:
        body = enc(rows) + "\n"
    p.write_text(body, encoding="utf-8")
    log(f"  -> {p.relative_to(ROOT)}  {len(body) / 1024:,.0f} KB" + (f"  {len(rows):,} registros" if isinstance(rows, list) else ""))
    return p


def read_json(name: str):
    p = OUT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def drop_none(d: dict) -> dict:
    """Remove chaves vazias para encolher o JSON."""
    return {k: v for k, v in d.items() if v not in (None, "", [], {})}


def rnd(x: float | None, n: int = 2) -> float | None:
    if x is None:
        return None
    r = round(x, n)
    return int(r) if r == int(r) and n <= 2 and abs(r) >= 1000 else r


def chunks(xs: Iterable, n: int) -> Iterator[list]:
    buf: list = []
    for x in xs:
        buf.append(x)
        if len(buf) == n:
            yield buf
            buf = []
    if buf:
        yield buf
