"""Cotações de fechamento da B3 a partir do arquivo oficial de séries históricas (COTAHIST).

O arquivo anual tem um registro de largura fixa por papel/dia. Daqui saem, por ticker do
mercado à vista: último fechamento, variações (1 dia, 1 mês, 3 meses, 12 meses), máxima e
mínima de 52 semanas e volume financeiro médio diário. O host da B3 precisa estar liberado
na rede do ambiente; se o download falhar, o pipeline segue sem cotações.
"""
from __future__ import annotations

import datetime as dt
import io
import zipfile
from collections import defaultdict

from .common import cached, log, rnd, today

URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{year}.ZIP"
BDI_OK = {"02", "08", "12", "13", "14"}  # lote padrão, recuperação judicial, FII, certificados, ETF... (mercado à vista)


def parse_line(line: str) -> dict | None:
    """Um registro de cotação (tipo 01) do COTAHIST; None para cabeçalho, rodapé e outros mercados."""
    if len(line) < 188 or line[0:2] != "01" or line[24:27] != "010":
        return None
    return {
        "d": f"{line[2:6]}-{line[6:8]}-{line[8:10]}",
        "bdi": line[10:12],
        "t": line[12:24].strip(),
        "o": int(line[56:69]) / 100,
        "h": int(line[69:82]) / 100,
        "l": int(line[82:95]) / 100,
        "c": int(line[108:121]) / 100,
        "n": int(line[147:152]),
        "q": int(line[152:170]),
        "v": int(line[170:188]) / 100,
    }


def read_zip(path) -> dict[str, list[tuple]]:
    """{ticker: [(data, fechamento, volume financeiro, máxima, mínima), ...]} em ordem de data."""
    series: dict[str, list[tuple]] = defaultdict(list)
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as f:
            for raw in io.TextIOWrapper(f, encoding="latin-1"):
                r = parse_line(raw)
                if r and r["bdi"] in BDI_OK and r["c"] > 0:
                    series[r["t"]].append((r["d"], r["c"], r["v"], r["h"], r["l"]))
    for s in series.values():
        s.sort()
    return series


def _ret(s: list[tuple], last: tuple, days: int) -> float | None:
    cut = (dt.date.fromisoformat(last[0]) - dt.timedelta(days=days)).isoformat()
    prev = [x for x in s if x[0] <= cut]
    if not prev:
        return None
    return rnd(100 * (last[1] / prev[-1][1] - 1), 1)


def summarize(series: dict[str, list[tuple]], tickers: set[str] | None = None) -> list[dict]:
    """Não ajusta proventos nem desdobramentos: é variação de preço bruta."""
    out = []
    for t, s in series.items():
        if tickers is not None and t not in tickers:
            continue
        last = s[-1]
        win = s[-252:]
        rec = {"t": t, "d": last[0], "p": last[1]}
        if len(s) > 1:
            rec["d1"] = rnd(100 * (last[1] / s[-2][1] - 1), 2)
        for k, n in (("m1", 30), ("m3", 91), ("m12", 365)):
            v = _ret(s, last, n)
            if v is not None:
                rec[k] = v
        rec["hi"] = max(x[3] for x in win)
        rec["lo"] = min(x[4] for x in win)
        rec["vol"] = round(sum(x[2] for x in s[-21:]) / len(s[-21:]))
        out.append(rec)
    out.sort(key=lambda r: r["t"])
    return out


def build(tickers: set[str] | None = None) -> dict | None:
    y = today().year
    series: dict[str, list[tuple]] = defaultdict(list)
    got = False
    for yr in (y - 1, y):
        try:
            path = cached(URL.format(year=yr), "b3", f"COTAHIST_A{yr}.ZIP", max_age_h=20 if yr == y else None, timeout=600)
            for t, s in read_zip(path).items():
                series[t] += s
            got = got or yr == y
        except Exception as e:
            log(f"cotações {yr}: indisponível ({e})")
    if not got or not series:
        return None
    for s in series.values():
        s.sort()
    q = summarize(series, tickers)
    asof = max(r["d"] for r in q) if q else None
    # papéis sem negócio há mais de 30 dias ficam de fora
    lim = (dt.date.fromisoformat(asof) - dt.timedelta(days=30)).isoformat() if asof else ""
    q = [r for r in q if r["d"] >= lim]
    log(f"cotações: {len(q)} tickers, fechamento de {asof}")
    return {"quotes": q, "asof": asof}
