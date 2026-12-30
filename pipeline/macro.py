"""Indicadores macroeconômicos: séries do IBGE (SIDRA) e do Banco Central (SGS).

Do IBGE vêm inflação, PIB, atividade e desemprego. Do Banco Central, juros, câmbio, crédito
e investimento direto. As séries diárias do Banco Central entram pelo valor do último dia de
cada mês e guardam à parte a observação mais recente, para os indicadores do dia; as mensais
entram como estão.

Se o Banco Central não responder, a Selic e o CDI correntes vêm da BrasilAPI, numa chamada só.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time

import duckdb
import requests

from . import config
from .util import log, session

RAW = config.RAW / "macro"
SIDRA = "https://apisidra.ibge.gov.br/values"
SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
TAXAS = "https://brasilapi.com.br/api/taxas/v1"
MAX_AGE_HOURS = 20
PAUSA = 0.5                       # segundos entre chamadas a uma mesma fonte

BCB_INICIO = dt.date(2010, 1, 1)
BCB_JANELA_ANOS = 10              # o SGS recusa consultas de séries diárias com mais de dez anos

# Séries do Banco Central: (código no SGS, id, nome, unidade, grupo, frequência na fonte).
# Cada código foi conferido contra valores conhecidos antes de entrar aqui: PTAX de venda de
# 31/12/2024 (dólar 6,1923 e euro 6,4363), CDI de 31/12/2024 (12,15% ao ano), meta da Selic
# de dez/2022 (13,75%), IPCA de 2021 a 2024 pelo mesmo serviço, saldo de crédito total igual
# à soma de empresas e famílias, e investimento direto de 2021 (US$ 46,4 bilhões).
BCB = [
    (432, "selic", "Selic, meta definida pelo Copom", "% a.a.", "Juros", "D"),
    (4389, "cdi", "CDI, taxa anualizada", "% a.a.", "Juros", "D"),
    (20715, "juros_pj", "Taxa média de juros do crédito a empresas", "% a.a.", "Juros", "M"),
    (1, "dolar", "Dólar, PTAX de venda", "R$", "Câmbio", "D"),
    (21619, "euro", "Euro, PTAX de venda", "R$", "Câmbio", "D"),
    (21083, "inad_pj", "Inadimplência do crédito a empresas", "%", "Crédito", "M"),
    (21084, "inad_pf", "Inadimplência do crédito a famílias", "%", "Crédito", "M"),
    (22885, "idp", "Investimento direto no país, fluxo do mês", "US$ milhões", "Setor externo", "M"),
    (23080, "idp_pib", "Investimento direto no país em 12 meses, em proporção do PIB", "% do PIB", "Setor externo", "M"),
]
# Série calculada pelo pipeline: soma móvel de 12 meses do fluxo mensal de investimento direto.
IDP_12M = ("idp_12m", "Investimento direto no país, soma de 12 meses", "US$ milhões", "Setor externo")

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
        time.sleep(PAUSA)
    hoje = dt.date.today()
    for codigo, _sid, _nome, _unidade, _grupo, freq in BCB:
        dest = _bcb_path(codigo)
        if _fresh(dest, force):
            continue
        obs = _baixa_sgs(codigo, hoje, diaria=freq == "D")
        if obs is None:      # mantém o arquivo anterior, se houver
            continue
        tmp = dest.with_suffix(".part")
        tmp.write_text(json.dumps({"codigo": codigo, "ate": hoje.isoformat(), "obs": obs}, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, dest)
        got += 1
    dest = RAW / "taxas.json"
    tem_juros = all(_bcb_path(codigo).exists() for codigo, sid, *_resto in BCB if sid in ("selic", "cdi"))
    if tem_juros:
        dest.unlink(missing_ok=True)      # a reserva só vale enquanto o Banco Central não responde
    elif not _fresh(dest, force):
        try:  # uma única chamada; se a BrasilAPI estiver fora do ar, as séries seguem valendo
            r = session().get(TAXAS, timeout=30)
            r.raise_for_status()
            dest.write_text(json.dumps({"em": hoje.isoformat(), "taxas": r.json()}, ensure_ascii=False),
                            encoding="utf-8")
            got += 1
        except Exception as err:
            log(f"macro: taxas correntes indisponíveis ({err})")
    log(f"macro: {got} consultas atualizadas")


# --------------------------------------------------------------------------- Banco Central (SGS)


def _bcb_path(codigo: int):
    return RAW / f"bcb_{codigo}.json"


def janelas(inicio: dt.date, fim: dt.date, anos: int = BCB_JANELA_ANOS) -> list[tuple[dt.date, dt.date]]:
    """Divide ``[inicio, fim]`` em janelas consecutivas de até ``anos`` anos."""
    out = []
    while inicio <= fim:
        try:
            limite = inicio.replace(year=inicio.year + anos)
        except ValueError:      # 29 de fevereiro
            limite = inicio.replace(year=inicio.year + anos, day=28)
        ate = min(limite - dt.timedelta(days=1), fim)
        out.append((inicio, ate))
        inicio = ate + dt.timedelta(days=1)
    return out


def _baixa_sgs(codigo: int, hoje: dt.date, *, diaria: bool) -> list[dict] | None:
    """Observações de uma série do SGS de ``BCB_INICIO`` até hoje, como a API as devolve.

    Séries diárias vão em janelas de dez anos; as mensais, de uma vez. Devolve None se a fonte
    recusar alguma consulta: quem chama mantém então o arquivo que já tinha.
    """
    obs: list[dict] = []
    for ini, fim in (janelas(BCB_INICIO, hoje) if diaria else [(BCB_INICIO, hoje)]):
        params = {"formato": "json", "dataInicial": ini.strftime("%d/%m/%Y"), "dataFinal": fim.strftime("%d/%m/%Y")}
        rows, motivo = None, ""
        for _ in range(2):      # uma recusa passageira acontece; tenta-se mais uma vez, e só
            try:
                r = session().get(SGS.format(codigo=codigo), params=params, timeout=60)
                if r.status_code == 200:
                    rows = r.json()
                    break
                if r.status_code == 404 and "not found" in r.text.lower():
                    rows = []      # janela sem observações (a série começou depois ou o mês ainda não saiu)
                    break
                motivo = f"HTTP {r.status_code}"
            except (requests.RequestException, ValueError) as err:
                motivo = str(err)
            time.sleep(3)
        time.sleep(PAUSA)
        if not isinstance(rows, list):
            log(f"macro: série {codigo} do Banco Central indisponível ({motivo or 'resposta inesperada'})")
            return None
        obs.extend(rows)
    if not obs:
        log(f"macro: série {codigo} do Banco Central veio vazia")
        return None
    return obs


def ler_sgs(rows) -> list[tuple[dt.date, float]]:
    """Observações do SGS (``{"data": "dd/mm/aaaa", "valor": "1.23"}``) em ordem de data; ignora as vazias."""
    out: dict[dt.date, float] = {}
    for row in rows:
        try:
            dia, mes, ano = str(row["data"]).split("/")
            out[dt.date(int(ano), int(mes), int(dia))] = float(row["valor"])
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out.items())


def fim_de_mes(obs: list[tuple[dt.date, float]], ate: dt.date) -> list[tuple[dt.date, float]]:
    """Última observação de cada mês, sem passar de ``ate``: ``[(primeiro dia do mês, valor)]``.

    O corte importa na meta da Selic, que o Banco Central publica já com as datas futuras
    até a próxima reunião do Copom.
    """
    out: dict[dt.date, float] = {}
    for dia, valor in obs:      # em ordem crescente: a última do mês prevalece
        if dia <= ate:
            out[dia.replace(day=1)] = valor
    return sorted(out.items())


def soma_movel(pontos: list[tuple[dt.date, float]], n: int = 12) -> list[tuple[dt.date, float]]:
    """Soma dos ``n`` meses terminados em cada ponto, só onde os ``n`` meses são consecutivos."""
    out = []
    for i in range(n - 1, len(pontos)):
        janela = pontos[i - n + 1:i + 1]
        primeiro, ultimo = janela[0][0], janela[-1][0]
        if (ultimo.year - primeiro.year) * 12 + ultimo.month - primeiro.month == n - 1:
            out.append((ultimo, sum(valor for _, valor in janela)))
    return out


def _carrega_bcb(ordem: int) -> tuple[list, list, list]:
    """Lê os arquivos do Banco Central: (séries, pontos mensais, última observação das séries diárias)."""
    series, points, ultimos = [], [], []
    mensal: dict[str, list[tuple[dt.date, float]]] = {}
    for pos, (codigo, sid, nome, unidade, grupo, freq) in enumerate(BCB):
        src = _bcb_path(codigo)
        if not src.exists():
            continue
        data = json.loads(src.read_text(encoding="utf-8"))
        ate = dt.date.fromisoformat(data["ate"])
        obs = [(dia, valor) for dia, valor in ler_sgs(data["obs"]) if dia <= ate]
        if not obs:
            continue
        mensal[sid] = fim_de_mes(obs, ate)
        series.append((sid, nome, unidade, grupo, "M", "Banco Central", ordem + pos))
        points.extend((sid, mes, valor) for mes, valor in mensal[sid])
        if freq == "D":
            ultimos.append((sid, *obs[-1]))
    soma = soma_movel(mensal.get("idp", []))
    if soma:
        sid, nome, unidade, grupo = IDP_12M
        series.append((sid, nome, unidade, grupo, "M", "Banco Central", ordem + len(BCB)))
        points.extend((sid, mes, valor) for mes, valor in soma)
    return series, points, ultimos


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
    bcb_series, bcb_points, ultimos = _carrega_bcb(ordem=len(QUERIES) * 10)
    series += bcb_series
    points += bcb_points
    con.execute("CREATE OR REPLACE TABLE macro_serie (id VARCHAR, nome VARCHAR, unidade VARCHAR, grupo VARCHAR, "
                "freq VARCHAR, fonte VARCHAR, ordem INTEGER)")
    con.execute("CREATE OR REPLACE TABLE macro_ponto (id VARCHAR, dt DATE, valor DOUBLE)")
    con.execute("CREATE OR REPLACE TABLE macro_ultimo (id VARCHAR, dt DATE, valor DOUBLE)")
    if series:
        con.executemany("INSERT INTO macro_serie VALUES (?, ?, ?, ?, ?, ?, ?)", series)
        con.executemany("INSERT INTO macro_ponto VALUES (?, ?, ?)", points)
    if ultimos:
        con.executemany("INSERT INTO macro_ultimo VALUES (?, ?, ?)", ultimos)
    con.execute("CREATE OR REPLACE TABLE macro_taxa (nome VARCHAR, valor DOUBLE, em DATE)")
    src = RAW / "taxas.json"
    tem_juros = {"selic", "cdi"} <= {sid for sid, *_ in ultimos}
    if src.exists() and not tem_juros:      # reserva: taxas correntes da BrasilAPI
        data = json.loads(src.read_text(encoding="utf-8"))
        rows = [(t["nome"], float(t["valor"]), data["em"]) for t in data["taxas"]
                if isinstance(t, dict) and isinstance(t.get("valor"), (int, float))]
        if rows:
            con.executemany("INSERT INTO macro_taxa VALUES (?, ?, ?)", rows)
    log(f"macro: {len(series)} séries ({len(bcb_series)} do Banco Central), {len(points):,} observações")


def export(con: duckdb.DuckDBPyConnection) -> dict:
    from .export import dump, has

    if not has(con, "macro_serie"):
        return {}
    series = []
    ultimos = ({sid: [str(d), round(v, 4)] for sid, d, v in con.execute("SELECT id, dt, valor FROM macro_ultimo").fetchall()}
               if has(con, "macro_ultimo") else {})
    for sid, nome, unidade, grupo, freq, fonte in con.execute(
            "SELECT id, nome, unidade, grupo, freq, fonte FROM macro_serie ORDER BY ordem").fetchall():
        pts = con.execute("SELECT strftime(dt, '%Y-%m'), valor FROM macro_ponto WHERE id = ? ORDER BY dt", [sid]).fetchall()
        serie = {"id": sid, "nome": nome, "unidade": unidade, "grupo": grupo, "freq": freq, "fonte": fonte,
                 "pontos": [[p, round(v, 4)] for p, v in pts]}
        if sid in ultimos:      # séries diárias: a observação mais recente, com o dia
            serie["ult"] = ultimos[sid]
        series.append(serie)
    taxas = [{"nome": n, "valor": v, "em": str(d)} for n, v, d in
             con.execute("SELECT nome, valor, em FROM macro_taxa ORDER BY nome, em, valor").fetchall()]
    size = dump("macro.json", {"series": series, "taxas": taxas})
    log(f"export: macro.json — {len(series)} séries, {size / 1e3:.0f} KB")
    return {"macro": len(series)}
