"""Indicadores macroeconômicos: séries do IBGE (SIDRA) e taxas correntes (BrasilAPI).

O Banco Central (SGS, ``api.bcb.gov.br``) é a fonte natural de juros e câmbio em série e
ainda não está ligado a este módulo: as taxas correntes vêm da BrasilAPI.
"""
from __future__ import annotations

import datetime as dt
import json
import time

import duckdb

from . import config
from .util import log, session

RAW = config.RAW / "macro"
SIDRA = "https://apisidra.ibge.gov.br/values"
TAXAS = "https://brasilapi.com.br/api/taxas/v1"
MAX_AGE_HOURS = 20

# Cada consulta: (arquivo, caminho na API do SIDRA, períodos, frequência, séries).
# Uma série é identificada pelo par (variável, categoria da classificação); frequências:
# M mensal, T trimestral, TM trimestre móvel (o período é o mês em que o trimestre termina).
QUERIES = [
    ("ipca", "/t/1737/n1/all/v/63,2265/p/last%20{n}/d/v63%202,v2265%202", 180, "M", {
        ("63", None): ("ipca_mes", "IPCA, variação no mês", "%", "Preços"),
        ("2265", None): ("ipca_12m", "IPCA, acumulado em 12 meses", "%", "Preços"),
    }),
    ("pib", "/t/5932/n1/all/v/6561,6562,6564/p/last%20{n}/c11255/90707,90687,90691,90696"
            "/d/v6561%201,v6562%201,v6564%201", 60, "T", {
        ("6561", "90707"): ("pib_aa", "PIB, contra o mesmo trimestre do ano anterior", "%", "Atividade"),
        ("6562", "90707"): ("pib_4t", "PIB, acumulado em quatro trimestres", "%", "Atividade"),
        ("6564", "90707"): ("pib_tt", "PIB, contra o trimestre anterior, com ajuste sazonal", "%", "Atividade"),
        ("6561", "90687"): ("pib_agro", "Agropecuária, contra o mesmo trimestre do ano anterior", "%", "Atividade"),
        ("6561", "90691"): ("pib_industria", "Indústria, contra o mesmo trimestre do ano anterior", "%", "Atividade"),
        ("6561", "90696"): ("pib_servicos", "Serviços, contra o mesmo trimestre do ano anterior", "%", "Atividade"),
    }),
    ("pib_valor", "/t/1846/n1/all/v/585/p/last%20{n}/c11255/90707", 60, "T", {
        ("585", "90707"): ("pib_valor", "PIB a preços correntes, no trimestre", "R$ milhões", "Atividade"),
    }),
    ("pim", "/t/8888/n1/all/v/11602,11604/p/last%20{n}/c544/129314/d/v11602%201,v11604%201", 180, "M", {
        ("11602", "129314"): ("industria_aa", "Produção industrial, contra o mesmo mês do ano anterior", "%", "Atividade"),
        ("11604", "129314"): ("industria_12m", "Produção industrial, acumulado em 12 meses", "%", "Atividade"),
    }),
    ("pmc", "/t/8880/n1/all/v/11709,11711/p/last%20{n}/c11046/56734/d/v11709%201,v11711%201", 180, "M", {
        ("11709", "56734"): ("varejo_aa", "Vendas do varejo (volume), contra o mesmo mês do ano anterior", "%", "Atividade"),
        ("11711", "56734"): ("varejo_12m", "Vendas do varejo (volume), acumulado em 12 meses", "%", "Atividade"),
    }),
    ("pms", "/t/5906/n1/all/v/11624,11626/p/last%20{n}/c11046/56726/d/v11624%201,v11626%201", 180, "M", {
        ("11624", "56726"): ("servicos_aa", "Volume de serviços, contra o mesmo mês do ano anterior", "%", "Atividade"),
        ("11626", "56726"): ("servicos_12m", "Volume de serviços, acumulado em 12 meses", "%", "Atividade"),
    }),
    ("desemprego", "/t/6381/n1/all/v/4099/p/last%20{n}/d/v4099%201", 160, "TM", {
        ("4099", None): ("desemprego", "Taxa de desocupação, trimestre móvel", "%", "Trabalho"),
    }),
]


def _fresh(path, force: bool) -> bool:
    return path.exists() and not force and time.time() - path.stat().st_mtime < MAX_AGE_HOURS * 3600


def download(force: bool = False) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    got = 0
    for name, path, periods, _, _ in QUERIES:
        dest = RAW / f"{name}.json"
        if _fresh(dest, force):
            continue
        r = session().get(SIDRA + path.format(n=periods), timeout=90)
        r.raise_for_status()
        rows = r.json()
        if not isinstance(rows, list) or len(rows) < 2:
            raise RuntimeError(f"SIDRA devolveu uma resposta vazia para {name}")
        dest.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        got += 1
        time.sleep(0.5)
    dest = RAW / "taxas.json"
    if not _fresh(dest, force):
        try:  # uma única chamada; se a BrasilAPI estiver fora do ar, as séries do IBGE seguem valendo
            r = session().get(TAXAS, timeout=30)
            r.raise_for_status()
            dest.write_text(json.dumps({"em": dt.date.today().isoformat(), "taxas": r.json()}, ensure_ascii=False),
                            encoding="utf-8")
            got += 1
        except Exception as err:
            log(f"macro: taxas correntes indisponíveis ({err})")
    log(f"macro: {got} consultas atualizadas")


def _period(code: str, freq: str) -> dt.date:
    """Código de período do SIDRA → primeiro dia do mês em que o período termina."""
    year, part = int(code[:4]), int(code[4:6])
    return dt.date(year, part * 3 if freq == "T" else part, 1)


def load(con: duckdb.DuckDBPyConnection) -> None:
    series, points = [], []
    for order, (name, _, _, freq, wanted) in enumerate(QUERIES):
        src = RAW / f"{name}.json"
        if not src.exists():
            continue
        header, *rows = json.loads(src.read_text(encoding="utf-8"))
        period_key = next(k for k, v in header.items() if k.endswith("C") and k.startswith("D")
                          and any(w in v for w in ("Mês", "Trimestre")))
        class_key = next((k for k in ("D4C",) if k in header and k != period_key), None)
        seen: dict[str, int] = {}
        for row in rows:
            key = (row["D2C"], row.get(class_key) if class_key else None)
            if key not in wanted:
                continue
            try:
                value = float(row["V"])
            except (TypeError, ValueError):  # "...", "-" e "X" marcam dado indisponível
                continue
            sid = wanted[key][0]
            points.append((sid, _period(row[period_key], freq), value))
            seen[sid] = seen.get(sid, 0) + 1
        for pos, (sid, nome, unidade, grupo) in enumerate(wanted.values()):
            if seen.get(sid):
                series.append((sid, nome, unidade, grupo, freq, "IBGE", order * 10 + pos))
    con.execute("CREATE OR REPLACE TABLE macro_serie (id VARCHAR, nome VARCHAR, unidade VARCHAR, grupo VARCHAR, "
                "freq VARCHAR, fonte VARCHAR, ordem INTEGER)")
    con.execute("CREATE OR REPLACE TABLE macro_ponto (id VARCHAR, dt DATE, valor DOUBLE)")
    if series:
        con.executemany("INSERT INTO macro_serie VALUES (?, ?, ?, ?, ?, ?, ?)", series)
        con.executemany("INSERT INTO macro_ponto VALUES (?, ?, ?)", points)
    con.execute("CREATE OR REPLACE TABLE macro_taxa (nome VARCHAR, valor DOUBLE, em DATE)")
    src = RAW / "taxas.json"
    if src.exists():
        data = json.loads(src.read_text(encoding="utf-8"))
        rows = [(t["nome"], float(t["valor"]), data["em"]) for t in data["taxas"]
                if isinstance(t, dict) and isinstance(t.get("valor"), (int, float))]
        if rows:
            con.executemany("INSERT INTO macro_taxa VALUES (?, ?, ?)", rows)
    log(f"macro: {len(series)} séries, {len(points):,} observações")


def export(con: duckdb.DuckDBPyConnection) -> dict:
    from .export import dump, has

    if not has(con, "macro_serie"):
        return {}
    series = []
    for sid, nome, unidade, grupo, freq, fonte in con.execute(
            "SELECT id, nome, unidade, grupo, freq, fonte FROM macro_serie ORDER BY ordem").fetchall():
        pts = con.execute("SELECT strftime(dt, '%Y-%m'), valor FROM macro_ponto WHERE id = ? ORDER BY dt", [sid]).fetchall()
        series.append({"id": sid, "nome": nome, "unidade": unidade, "grupo": grupo, "freq": freq, "fonte": fonte,
                       "pontos": [[p, round(v, 2)] for p, v in pts]})
    taxas = [{"nome": n, "valor": v, "em": str(d)} for n, v, d in
             con.execute("SELECT nome, valor, em FROM macro_taxa").fetchall()]
    size = dump("macro.json", {"series": series, "taxas": taxas})
    log(f"export: macro.json — {len(series)} séries, {size / 1e3:.0f} KB")
    return {"macro": len(series)}
