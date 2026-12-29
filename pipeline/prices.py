"""Cotações de fechamento da B3 a partir dos arquivos oficiais de séries históricas (COTAHIST).

O arquivo tem um registro de largura fixa por papel e pregão. Daqui saem, por ticker do mercado
à vista: último fechamento, variações (1 dia, 1, 3 e 12 meses), máxima e mínima de 52 semanas e
volume financeiro médio diário. Os preços não são ajustados por proventos nem desdobramentos.

De onde vêm os arquivos:
- o pipeline pede à B3 o arquivo anual do ano corrente e o do ano anterior, um pedido para cada
  um e sem insistir: o site da B3 recusa parte dos acessos automáticos;
- qualquer arquivo COTAHIST (anual A, mensal M ou diário D, em .ZIP ou .TXT) salvo à mão em
  .cache/b3/ é lido do mesmo jeito. É o caminho quando o download automático é recusado.
"""
from __future__ import annotations

import datetime as dt
import io
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Iterator

from .common import CACHE, cached, log, rnd, today

URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{year}.ZIP"
DIR = CACHE / "b3"
# mercado à vista: lote padrão, sancionadas, concordatárias, recuperação extrajudicial e judicial,
# administração especial, intervenção, fundos imobiliários e certificados
BDI_OK = {"02", "05", "06", "07", "08", "09", "11", "12", "14"}
MAX_AGE_DAYS = 10  # cotação mais velha do que isso não é tratada como atual


def parse_line(line: str) -> dict | None:
    """Um registro de cotação (tipo 01) do mercado à vista; None para cabeçalho, rodapé e outros mercados.

    Posições do layout oficial (1-based): data 3-10, BDI 11-12, código 13-24, mercado 25-27,
    abertura 57-69, máxima 70-82, mínima 83-95, último 109-121, negócios 148-152, quantidade
    153-170, volume 171-188, fator de cotação 211-217. Preços têm duas casas implícitas."""
    if len(line) < 188 or line[0:2] != "01" or line[24:27] != "010":
        return None
    try:
        fat = int(line[210:217].strip() or 1) or 1  # cotação por lote de mil ações em papéis antigos
        return {
            "d": f"{line[2:6]}-{line[6:8]}-{line[8:10]}",
            "bdi": line[10:12],
            "t": line[12:24].strip(),
            "o": int(line[56:69]) / 100 / fat,
            "h": int(line[69:82]) / 100 / fat,
            "l": int(line[82:95]) / 100 / fat,
            "c": int(line[108:121]) / 100 / fat,
            "n": int(line[147:152]),
            "q": int(line[152:170]),
            "v": int(line[170:188]) / 100,
        }
    except ValueError:
        return None


def _lines(path: Path) -> Iterator[str]:
    if path.suffix.upper() == ".ZIP":
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                with z.open(name) as f:
                    yield from io.TextIOWrapper(f, encoding="latin-1")
    else:
        with open(path, encoding="latin-1") as f:
            yield from f


def load(paths: list[Path]) -> dict[str, list[tuple]]:
    """{ticker: [(data, fechamento, volume financeiro, máxima, mínima), ...]} em ordem de data.
    Um mesmo pregão em dois arquivos (anual e diário, por exemplo) conta uma vez só."""
    days: dict[str, dict[str, tuple]] = defaultdict(dict)
    for p in paths:
        try:
            for raw in _lines(p):
                r = parse_line(raw)
                if r and r["bdi"] in BDI_OK and r["c"] > 0:
                    days[r["t"]][r["d"]] = (r["d"], r["c"], r["v"], r["h"], r["l"])
        except Exception as e:
            log(f"cotações: {p.name} ilegível ({e})")
    return {t: [d[k] for k in sorted(d)] for t, d in days.items()}


def _back(iso: str, n: int) -> str:
    return (dt.date.fromisoformat(iso) - dt.timedelta(days=n)).isoformat()


def _ret(s: list[tuple], last: tuple, days: int) -> float | None:
    """Variação contra o fechamento de `days` dias atrás; None se a série não chega lá."""
    cut = _back(last[0], days)
    prev = [x for x in s if x[0] <= cut]
    if not prev or prev[-1][0] < _back(cut, 10):
        return None
    return rnd(100 * (last[1] / prev[-1][1] - 1), 1)


def summarize(series: dict[str, list[tuple]], tickers: set[str] | None = None) -> list[dict]:
    """Uma linha por ticker. Só entra o que a série sustenta: com um único pregão não há variação,
    e máxima e mínima de 52 semanas só aparecem quando a série cobre o ano."""
    out = []
    for t, s in series.items():
        if tickers is not None and t not in tickers:
            continue
        last = s[-1]
        rec = {"t": t, "d": last[0], "p": last[1]}
        if len(s) > 1 and s[-2][0] >= _back(last[0], 5):  # pregão anterior: no máximo um fim de semana com feriado
            rec["d1"] = rnd(100 * (last[1] / s[-2][1] - 1), 2)
        for k, n in (("m1", 30), ("m3", 91), ("m12", 365)):
            v = _ret(s, last, n)
            if v is not None:
                rec[k] = v
        if s[0][0] <= _back(last[0], 330):
            win = [x for x in s if x[0] >= _back(last[0], 365)]
            rec["hi"] = max(x[3] for x in win)
            rec["lo"] = min(x[4] for x in win)
        liq = s[-21:]
        rec["vol"] = round(sum(x[2] for x in liq) / len(liq))
        rec["vn"] = len(liq)
        out.append(rec)
    out.sort(key=lambda r: r["t"])
    return out


def files() -> list[Path]:
    if not DIR.is_dir():
        return []
    return sorted(p for p in DIR.iterdir() if p.name.upper().startswith("COTAHIST") and p.suffix.upper() in (".ZIP", ".TXT"))


def build(tickers: set[str] | None = None, download: bool = True) -> dict | None:
    y = today().year
    if download:
        for yr in (y - 1, y):
            try:
                cached(URL.format(year=yr), "b3", f"COTAHIST_A{yr}.ZIP", max_age_h=20 if yr == y else None, timeout=900)
            except Exception as e:
                log(f"cotações {yr}: a B3 não entregou o arquivo ({e}). Para usar, salve o COTAHIST em {DIR}")
    series = load(files())
    if not series:
        return None
    q = summarize(series, tickers)
    asof = max((r["d"] for r in q), default=None)
    if not asof:
        return None
    if asof < _back(today().isoformat(), MAX_AGE_DAYS):
        log(f"cotações: o arquivo mais novo da B3 vai até {asof}; velho demais para ser tratado como cotação atual")
        return None
    # papéis sem negócio há mais de 30 dias ficam de fora
    lim = _back(asof, 30)
    q = [r for r in q if r["d"] >= lim]
    log(f"cotações: {len(q)} tickers, fechamento de {asof}")
    return {"quotes": q, "asof": asof}
