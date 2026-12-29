"""Preço de fechamento de fim de mês a partir das carteiras dos fundos (CVM, CDA).

Todo mês os fundos informam à CVM a quantidade e o valor de mercado de cada posição. Dividindo
um pelo outro, e tomando a mediana entre os fundos, sai o preço de fechamento do último pregão
do mês de todo papel que algum fundo carrega. É dado oficial e aberto, com cerca de um mês de
atraso. Serve de preço de referência quando não há cotação da B3 e dá uma série mensal.

Limites:
- não há ajuste por proventos, desdobramentos ou grupamentos;
- papel que nenhum fundo carrega fica de fora;
- posições sob sigilo (até 90 dias) não aparecem, então os meses recentes têm menos fundos.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import statistics
import urllib.error
import zipfile
from collections import defaultdict
from pathlib import Path

from .common import cvm_file, log, today

APLIC = {"Ações", "Certificado ou recibo de depósito de valores mobiliários", "Brazilian Depository Receipt - BDR"}
TICKER = re.compile(r"^[A-Z][A-Z0-9]{3}\d{1,2}$")
CLASS = {"3": "ON", "4": "PN", "5": "PNA", "6": "PNB", "7": "PNC", "8": "PND", "11": "UNT"}
MONTHS = 13  # 12 variações mensais
FRESH = 4    # preço de fundos com mais de 4 meses só entra se não houver nada melhor
VARS = (("m1", 1), ("m3", 3), ("m6", 6), ("m12", 12))


def ticker_class(t: str) -> str | None:
    return CLASS.get(t[4:])


def months_back(hoje: dt.date, n: int) -> list[str]:
    """Os n meses fechados antes de `hoje`, do mais antigo ao mais novo, como 'AAAAMM'."""
    y, m = hoje.year, hoje.month
    out = []
    for _ in range(n):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append(f"{y}{m:02d}")
    return out[::-1]


def last_session(ym: str, holidays: frozenset[str] | set[str] = frozenset()) -> str:
    """Último pregão do mês 'AAAAMM': último dia útil, fora 24 e 31 de dezembro, em que a B3 não abre."""
    y, m = int(ym[:4]), int(ym[4:6])
    d = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in holidays or (d.month == 12 and d.day in (24, 31)):
        d -= dt.timedelta(days=1)
    return d.isoformat()


def consensus(prices: list[float]) -> float | None:
    """Mediana dos preços informados, desde que os fundos concordem entre si.

    Um fundo sozinho é aceito; dois precisam bater; de três em diante, pelo menos 60% precisam
    estar a 1% da mediana. Sem acordo não há preço: é melhor faltar do que mostrar um número errado."""
    n = len(prices)
    if not n:
        return None
    med = statistics.median(prices)
    if n == 1:
        return med
    near = sum(1 for p in prices if abs(p / med - 1) <= 0.01)
    if n == 2:
        return med if near == 2 else None
    return med if near / n >= 0.6 else None


def read_month(path: Path) -> dict[str, list[float]]:
    """{ticker: [preço implícito em cada fundo]} do arquivo mensal de carteiras."""
    out: dict[str, list[float]] = defaultdict(list)
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if "BLC_4" not in name:  # bloco dos ativos codificados: ações, units, BDRs, debêntures, opções
                continue
            with z.open(name) as fh:
                rd = csv.reader(io.TextIOWrapper(fh, encoding="latin-1", newline=""), delimiter=";", quoting=csv.QUOTE_NONE)
                head = next(rd, None) or []
                ix = {k: i for i, k in enumerate(head)}
                try:
                    a, t, q, v = ix["TP_APLIC"], ix["CD_ATIVO"], ix["QT_POS_FINAL"], ix["VL_MERC_POS_FINAL"]
                except KeyError as e:
                    log(f"carteiras de fundos: coluna {e} ausente em {name}")
                    continue
                top = max(a, t, q, v)
                for r in rd:
                    if len(r) <= top or r[a] not in APLIC:
                        continue
                    tk = r[t].strip().upper()
                    if not TICKER.match(tk):
                        continue
                    try:
                        qty, val = float(r[q]), float(r[v])
                    except ValueError:
                        continue
                    if qty > 0 and val > 0:
                        out[tk].append(val / qty)
    return out


def quebra(h: list, j: int, last: int) -> bool:
    """Salto de mais de 3 vezes entre dois meses seguidos: quase sempre grupamento ou desdobramento."""
    vals = [v for v in h[j:last + 1] if v]
    return any(b / a > 3 or b / a < 1 / 3 for a, b in zip(vals, vals[1:]))


def ultima_quebra(h: list, dates: list) -> str | None:
    """Data do primeiro fechamento depois do salto mais recente da série, se houver."""
    idx = [i for i, v in enumerate(h) if v]
    out = None
    for a, b in zip(idx, idx[1:]):
        if h[b] / h[a] > 3 or h[b] / h[a] < 1 / 3:
            out = dates[b]
    return out


def _round(p: float) -> float:
    return round(p, 2 if p >= 1 else 4)


def build(months: int = MONTHS, holidays: set[str] | None = None) -> dict | None:
    """Série de fechamentos de fim de mês por ticker.

    Devolve {"months": ["AAAA-MM"...], "dates": [último pregão de cada mês], "px": {ticker: {"h": [...], "n": fundos}}}
    ou None se nenhum mês pôde ser lido."""
    hoje = today()
    hol = frozenset(holidays or ())
    got: dict[str, dict[str, tuple[float, int]]] = {}
    for ym in months_back(hoje, months + 1):
        age = (hoje.year - int(ym[:4])) * 12 + hoje.month - int(ym[4:])
        try:
            # a CVM reedita os meses recentes à medida que as posições saem do sigilo; os antigos não mudam
            path = cvm_file(f"FI/DOC/CDA/DADOS/cda_fi_{ym}.zip", max_age_h=20 if age <= 4 else None)
        except urllib.error.HTTPError as e:
            if e.code != 404:  # 404 = mês ainda não publicado
                log(f"carteiras de fundos {ym}: HTTP {e.code}")
            continue
        except Exception as e:
            log(f"carteiras de fundos {ym}: indisponível ({e})")
            continue
        try:
            raw = read_month(path)
        except Exception as e:
            log(f"carteiras de fundos {ym}: arquivo ilegível ({e})")
            continue
        ok = {}
        for t, ps in raw.items():
            p = consensus(ps)
            if p is not None and _round(p) > 0:  # frações de centavo arredondam para zero: não é preço
                ok[t] = (_round(p), len(ps))
        if ok:
            got[ym] = ok
    if not got:
        return None
    yms = sorted(got)[-months:]
    px: dict[str, dict] = {}
    for t in sorted({t for ym in yms for t in got[ym]}):
        h = [got[ym][t][0] if t in got[ym] else None for ym in yms]
        last = max(k for k, v in enumerate(h) if v is not None)
        px[t] = {"h": h, "n": got[yms[last]][t][1]}
    log(f"carteiras de fundos: {len(yms)} meses até {yms[-1][:4]}-{yms[-1][4:]}, {len(got[yms[-1]])} papéis com preço no último mês")
    return {"months": [f"{ym[:4]}-{ym[4:]}" for ym in yms], "dates": [last_session(ym, hol) for ym in yms], "px": px}


def merge(companies: list[dict], fpx: dict | None, insider_px: list[dict], splits: dict[int, str] | None = None) -> list[dict]:
    """Uma linha por companhia e classe de ação, com o preço mais recente entre carteiras de fundos
    (s="F") e negócios declarados por insiders (s="I"). Quando o preço vem do último mês de fundos,
    a linha leva as variações de 1, 3, 6 e 12 meses, salvo se houve grupamento ou desdobramento."""
    out: dict[tuple, dict] = {(r["cd"], r["a"]): {**r, "s": "I"} for r in insider_px}
    if not fpx:
        return sorted(out.values(), key=lambda r: (r["cd"], r["a"]))
    months, dates = fpx["months"], fpx["dates"]
    last = len(months) - 1
    splits = splits or {}
    for c in companies:
        for t in c.get("t") or []:
            f, cls = fpx["px"].get(t), ticker_class(t)
            if not f or not cls:
                continue
            if out.get((c["cd"], cls), {}).get("h"):  # segundo ticker da mesma classe
                continue
            h = f["h"]
            i = max(k for k, v in enumerate(h) if v is not None)
            ins = out.get((c["cd"], cls))
            rec = {"cd": c["cd"], "a": cls, "t": t, "h": h}
            recente = last - i < FRESH
            if ins and (not recente or ins["d"] > dates[i]):
                rec.update(d=ins["d"], p=ins["p"], s="I")
            else:
                rec.update(d=dates[i], p=h[i], s="F", n=f["n"])
            sp = splits.get(c["cd"])
            if sp and sp >= (dt.date.fromisoformat(dates[0]) - dt.timedelta(days=90)).isoformat():
                rec["sp"] = sp  # documento de grupamento ou desdobramento dentro da janela da série
            bk = ultima_quebra(h, dates)
            if bk:
                rec["bk"] = bk
            if rec["s"] == "F" and i == last:
                for k, back in VARS:
                    j = last - back
                    if j < 0 or not h[j] or quebra(h, j, last):
                        continue
                    # o documento de grupamento sai semanas antes de a ação negociar agrupada
                    desde = (dt.date.fromisoformat(dates[j]) - dt.timedelta(days=90)).isoformat()
                    if sp and sp >= desde:
                        continue
                    rec[k] = round(100 * (h[last] / h[j] - 1), 1)
            out[(c["cd"], cls)] = rec
    return sorted(out.values(), key=lambda r: (r["cd"], r["a"]))
