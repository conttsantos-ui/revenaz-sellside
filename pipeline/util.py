"""Utilitários compartilhados: log, download, extração e normalização de nomes."""
from __future__ import annotations

import codecs
import email.utils
import os
import re
import sys
import time
import unicodedata
import zipfile
from pathlib import Path

import requests

from . import config

_session: requests.Session | None = None


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers["User-Agent"] = config.USER_AGENT
    return _session


def fetch(url: str, dest: Path, *, force: bool = False, timeout: int = 180, tries: int = 4) -> bool:
    """Baixa ``url`` para ``dest`` se o arquivo remoto mudou.

    Compara tamanho e data de modificação com o que já está em disco, então rodar
    o pipeline de novo só baixa o que a fonte atualizou. Devolve True se baixou.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_err: Exception | None = None
    for attempt in range(tries):
        try:
            if dest.exists() and not force:
                head = session().head(url, timeout=30, allow_redirects=True)
                size = head.headers.get("Content-Length")
                modified = head.headers.get("Last-Modified")
                same_size = size is not None and int(size) == dest.stat().st_size
                not_newer = True
                if modified:
                    remote = email.utils.parsedate_to_datetime(modified).timestamp()
                    not_newer = remote <= dest.stat().st_mtime + 1
                if head.ok and same_size and not_newer:
                    return False
            tmp = dest.with_suffix(dest.suffix + ".part")
            with session().get(url, stream=True, timeout=timeout) as r:
                r.raise_for_status()
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
                modified = r.headers.get("Last-Modified")
            os.replace(tmp, dest)
            if modified:
                ts = email.utils.parsedate_to_datetime(modified).timestamp()
                os.utime(dest, (ts, ts))
            return True
        except Exception as err:  # rede instável: tenta de novo com espera crescente
            last_err = err
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"falha ao baixar {url}: {last_err}")


def unzip(zip_path: Path, out_dir: Path, *, keep=lambda name: True, encoding: str | None = "cp1252") -> list[Path]:
    """Extrai os membros de ``zip_path`` aprovados por ``keep``, convertendo para UTF-8.

    Os CSVs do governo vêm em Windows-1252 (às vezes com bytes inválidos); converter
    na extração deixa a leitura no DuckDB simples e tolerante. ``encoding=None``
    extrai os bytes como estão. Membros já extraídos e mais novos que o zip são pulados.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    done: list[Path] = []
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = Path(info.filename).name
            if not name or not keep(name):
                continue
            target = out_dir / name
            if not (target.exists() and target.stat().st_mtime >= zip_path.stat().st_mtime):
                tmp = target.with_suffix(target.suffix + ".part")
                decoder = codecs.getincrementaldecoder(encoding)(errors="replace") if encoding else None
                with zf.open(info) as src, open(tmp, "wb") as dst:
                    while chunk := src.read(1 << 22):
                        dst.write(decoder.decode(chunk).encode("utf-8") if decoder else chunk)
                    if decoder:
                        dst.write(decoder.decode(b"", final=True).encode("utf-8"))
                os.replace(tmp, target)
            done.append(target)
    return done


def to_utf8(src: Path, dest: Path, *, encoding: str = "cp1252") -> Path:
    """Converte um arquivo texto solto (fora de zip) para UTF-8, se ainda não convertido."""
    if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    decoder = codecs.getincrementaldecoder(encoding)(errors="replace")
    with open(src, "rb") as fin, open(tmp, "wb") as fout:
        while chunk := fin.read(1 << 22):
            fout.write(decoder.decode(chunk).encode("utf-8"))
        fout.write(decoder.decode(b"", final=True).encode("utf-8"))
    os.replace(tmp, dest)
    return dest


# --------------------------------------------------------------------------- nomes

_SUFFIXES = re.compile(
    r"\b(S\.?\s?A\.?|S/A|LTDA\.?|LIMITADA|EIRELI|CIA\.?|COMPANHIA|HOLDING|HOLDINGS|PARTICIPACOES|"
    r"PARTICIPACAO|PART\.?|EMPREENDIMENTOS|INVESTIMENTOS|INC\.?|LLC|LLP|L\.?P\.?|LTD\.?|LIMITED|CORP\.?|"
    r"CORPORATION|CO\.?|N\.?V\.?|B\.?V\.?|GMBH|AG|PLC|S\.?A\.?R\.?L\.?|S\.?P\.?A\.?|S\.?L\.?|"
    r"EM RECUPERACAO JUDICIAL|EM LIQUIDACAO|BRASIL|DO BRASIL|BRAZIL|GROUP|GRUPO)\b"
)


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def norm_name(name: str | None) -> str:
    """Chave de comparação de razões sociais: sem acento, sem sufixo societário, sem pontuação."""
    if not name:
        return ""
    s = strip_accents(name).upper()
    s = re.sub(r"[^A-Z0-9&/. ]+", " ", s)
    s = _SUFFIXES.sub(" ", s)
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def chave_sql(expr: str) -> str:
    """SQL (DuckDB) da chave estrita de uma razão social: maiúsculas, sem acento nem pontuação, sem a situação
    ("em recuperação judicial") e sem a forma societária no fim.

    Ao contrário de ``norm_name``, não tira palavras do meio do nome: "X Holding S.A." e "X S.A." continuam
    sendo nomes diferentes. É a chave dos cruzamentos entre bases, em que um falso positivo custa caro.
    """
    limpo = f"trim(regexp_replace(upper(strip_accents({expr})), '[^A-Z0-9]+', ' ', 'g'))"
    sem_situacao = (f"regexp_replace({limpo}, ' (EM RECUPERACAO JUDICIAL|EM LIQUIDACAO( EXTRAJUDICIAL| JUDICIAL)?|"
                    f"FALIDO|MASSA FALIDA)$', '')")
    return f"regexp_replace({sem_situacao}, ' (S A|SA|LTDA|LIMITADA|EIRELI|S S)$', '')"


def digits(text: str | None) -> str:
    return re.sub(r"\D", "", text or "")


def fmt_cnpj(cnpj: str | None) -> str:
    d = digits(cnpj)
    if len(d) != 14:
        return cnpj or ""
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


def shard(key: str, n: int) -> int:
    """Fatia estável de uma chave de texto. O terminal repete a conta em ``store.js`` para achar o arquivo."""
    h = 0
    for ch in str(key):
        h = (h * 31 + ord(ch)) % 1000003
    return h % n
