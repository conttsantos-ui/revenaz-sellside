"""Mercado: códigos de negociação, cotações de fim de mês e fundos detentores.

O formulário cadastral (FCA) diz qual código pertence a qual companhia; as carteiras
de fundos (CDA) dizem o que de fato é negociado, a que preço e em quais fundos.

Saída (tabelas DuckDB):

- ``empresa_ticker``  códigos de negociação vigentes de cada companhia
- ``preco_mensal``    cotação de fechamento de fim de mês por código
- ``cotacao``         última cotação de cada código vigente
- ``unit``            composição das units (quantas ON e PN cada uma representa)
- ``detentor``        posição de cada fundo em cada ação, no último mês fora do sigilo
"""
from __future__ import annotations

import csv as _csv
import re

import duckdb

from . import config
from .util import log

W = config.WAREHOUSE / "cvm"
CDA = W / "cda"
REF = config.ROOT / "pipeline" / "ref" / "tickers.csv"

# Raiz de quatro posições + classe: 3 ON, 4 a 8 PN (PN, PNA, PNB…), 11 unit, 31 a 35 BDR.
TICKER = r"^[A-Z][A-Z0-9]{3}([3-8]|11|3[1-5])$"
MIN_FUNDS = 3       # fundos que precisam carregar o papel para valor ÷ quantidade valer como cotação
MAX_SPREAD = 0.01   # dispersão tolerada entre eles (intervalo interquartil ÷ mediana)
NEGLIGIBLE_CLASS = 0.001  # classe com menos de 0,1% das ações não precisa de cotação própria
PRICE_APLIC = ("Ações", "Certificado ou recibo de depósito de valores mobiliários",
               "Brazilian Depository Receipt - BDR")

_UNIT_PART = re.compile(
    r"(\d+)\s*(ON\b|PN[A-Z]?S?\b|A[CÇ](?:AO|ÃO|OES|ÕES)\s+ORDIN[AÁ]RIAS?|"
    r"A[CÇ](?:AO|ÃO|OES|ÕES)\s+PREFERENCIA(?:L|IS)|[A-Z][A-Z0-9]{3}[3-8]\b)")


def classe(ticker: str) -> str:
    suffix = ticker[4:]
    if suffix == "3":
        return "ON"
    if suffix == "11":
        return "UNT"
    return "PN" if len(suffix) == 1 else "BDR"


def unit_comp(text: str | None) -> tuple[int, int] | None:
    """Composição de uma unit: ``'1 ON + 2 PN'`` → ``(1, 2)``. None se o texto não fala de ações."""
    if not text:
        return None
    on = pn = 0
    for n, kind in _UNIT_PART.findall(text.upper()):
        if kind.startswith("ON") or "ORDIN" in kind or (len(kind) == 5 and kind[4] == "3"):
            on += int(n)
        else:
            pn += int(n)
    return (on, pn) if on + pn > 0 else None


def cap_recipe(on, pn, total, treasury, quotes: dict, unit: tuple[int, int] | None = None):
    """Receita do valor de mercado: ``[(código, multiplicador), ...]``; valor = Σ cotação × multiplicador.

    ``quotes`` é ``{código: (classe, fundos, recente)}`` com os códigos que têm cotação; ``recente`` diz
    se a cotação é do último fechamento disponível. Cada classe de ação é avaliada pela própria cotação,
    sobre todas as ações emitidas menos as em tesouraria. Faltando cotação recente de uma classe, usa a
    unit dividida pela sua composição; faltando também, aceita cotações mais antigas e, por fim, aplica
    a cotação que houver a todas as ações. Fora do primeiro caso o resultado é uma aproximação.

    Devolve ``(receita, aproximado)`` ou None quando não há cotação ou quantidade de ações.
    """
    on, pn = on or 0, pn or 0
    total = total or (on + pn)
    if on + pn <= 0:
        if total <= 0:
            return None
        on = total  # capital sem abertura por classe
    # Classe residual (ação de classe especial, "golden share") segue a cotação da classe principal.
    if 0 < pn < NEGLIGIBLE_CLASS * (on + pn):
        on, pn = on + pn, 0
    elif 0 < on < NEGLIGIBLE_CLASS * (on + pn):
        on, pn = 0, on + pn
    out = 1.0
    if treasury and total and 0 < treasury < total:
        out = 1 - treasury / total

    def best(kind: str, fresh_only: bool):
        found = [(funds or 0, tk) for tk, (k, funds, fresh) in quotes.items() if k == kind and (fresh or not fresh_only)]
        return max(found)[1] if found else None

    for fresh_only in (True, False):
        t_on, t_pn, t_unit = (best(k, fresh_only) for k in ("ON", "PN", "UNT"))
        exact = fresh_only
        if pn == 0 and t_on:
            return [(t_on, on * out)], not exact
        if on == 0 and t_pn:
            return [(t_pn, pn * out)], not exact
        if on and pn and t_on and t_pn:
            return [(t_on, on * out), (t_pn, pn * out)], not exact
        if t_unit and unit and sum(unit) > 0:
            return [(t_unit, (on + pn) * out / sum(unit))], True
    single = best("ON", False) or best("PN", False)
    if single:
        return [(single, (on + pn) * out)], True
    return None


def _overrides() -> list[tuple[str, int]]:
    if not REF.exists():
        return []
    with REF.open(encoding="utf-8", newline="") as fh:
        return [(row["raiz"].strip().upper(), int(row["cd_cvm"])) for row in _csv.DictReader(fh, delimiter=";")]


def build(con: duckdb.DuckDBPyConnection) -> None:
    has_cda = any(CDA.glob("*.parquet"))

    # ------------------------------------------------------------------ o que o FCA declara
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE fca_tk AS
        WITH doc AS (
            SELECT TRY_CAST(Codigo_CVM AS INTEGER) AS cd_cvm, ID_Documento AS id_doc,
                   row_number() OVER (PARTITION BY Codigo_CVM
                                      ORDER BY Data_Referencia DESC, TRY_CAST(Versao AS INTEGER) DESC) AS rn
            FROM '{W}/fca_geral.parquet'
        )
        SELECT d.cd_cvm, d.rn = 1 AS atual,
               upper(trim(v.Codigo_Negociacao)) AS ticker,
               trim(v.Valor_Mobiliario) AS tipo,
               nullif(trim(v.Mercado), '') AS mercado, nullif(trim(v.Segmento), '') AS segmento,
               coalesce(trim(v.Data_Fim_Negociacao), '') = '' AS vigente,
               nullif(trim(v.Composicao_BDR_Unit), '') AS composicao
        FROM '{W}/fca_valores.parquet' v JOIN doc d ON d.id_doc = v.ID_Documento
        WHERE d.cd_cvm IS NOT NULL
    """)
    # Raiz do código → companhia. Vale qualquer versão do FCA (pega códigos antigos, como ELET antes de AXIA).
    con.execute("""
        CREATE OR REPLACE TEMP TABLE raiz AS
        SELECT substr(ticker, 1, 4) AS raiz, arg_max(cd_cvm, CASE WHEN atual THEN 2 ELSE 1 END) AS cd_cvm
        FROM fca_tk
        WHERE regexp_matches(ticker, '^[A-Z][A-Z0-9]{3}([0-9]{1,2})?$')
        GROUP BY 1
    """)
    over = _overrides()
    if over:
        con.execute("CREATE OR REPLACE TEMP TABLE raiz_ref (raiz VARCHAR, cd_cvm INTEGER)")
        con.executemany("INSERT INTO raiz_ref VALUES (?, ?)", over)
        bad = con.execute(
            f"SELECT raiz FROM raiz_ref WHERE cd_cvm NOT IN (SELECT cd_cvm FROM '{W}/cad.parquet')").fetchall()
        if bad:
            log(f"mercado: ref/tickers.csv aponta para código CVM inexistente: {', '.join(b[0] for b in bad)}")
        con.execute("DELETE FROM raiz WHERE raiz IN (SELECT raiz FROM raiz_ref)")
        con.execute(f"INSERT INTO raiz SELECT * FROM raiz_ref WHERE cd_cvm IN (SELECT cd_cvm FROM '{W}/cad.parquet')")

    # Composição das units, lida do texto livre do FCA.
    units = []
    for cd, text in con.execute(
            "SELECT cd_cvm, composicao FROM fca_tk WHERE atual AND tipo ILIKE 'Unit%' AND composicao IS NOT NULL").fetchall():
        comp = unit_comp(text)
        if comp:
            units.append((cd, comp[0], comp[1]))
    con.execute("CREATE OR REPLACE TABLE unit (cd_cvm INTEGER, n_on INTEGER, n_pn INTEGER)")
    if units:
        con.executemany("INSERT INTO unit VALUES (?, ?, ?)", units)

    # ------------------------------------------------------------------ o que os fundos carregam
    if has_cda:
        con.execute(f"CREATE OR REPLACE TEMP VIEW cda AS SELECT * FROM '{CDA}/*.parquet'")
    else:
        con.execute("""CREATE OR REPLACE TEMP VIEW cda AS
            SELECT NULL::DATE AS dt, NULL::VARCHAR AS cnpj, NULL::VARCHAR AS fundo, NULL::VARCHAR AS aplic,
                   NULL::VARCHAR AS tipo, NULL::VARCHAR AS ticker, NULL::VARCHAR AS ds, NULL::VARCHAR AS isin,
                   NULL::DOUBLE AS qt, NULL::DOUBLE AS vl WHERE false""")
        log("mercado: sem carteiras de fundos (rode fetch/load --only cvm_cda); só os códigos do FCA")
    price_aplic = ", ".join("'" + a + "'" for a in PRICE_APLIC)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE cda_tk AS
        SELECT ticker, arg_max(tipo, dt) AS tipo, max(dt) AS dt, count(DISTINCT cnpj) AS fundos, sum(vl) AS vl
        FROM cda
        WHERE dt >= (SELECT max(dt) FROM cda) - INTERVAL 100 DAY
          AND regexp_matches(ticker, '{TICKER}') AND aplic IN ({price_aplic})
        GROUP BY 1
    """)

    con.execute(f"""
        CREATE OR REPLACE TABLE empresa_ticker AS
        WITH fca AS (
            SELECT cd_cvm, ticker, any_value(tipo) AS tipo, any_value(mercado) AS mercado,
                   any_value(segmento) AS segmento, bool_or(vigente) AS vigente
            FROM fca_tk WHERE atual AND regexp_matches(ticker, '{TICKER}')
            GROUP BY 1, 2
        ),
        mkt AS (
            SELECT r.cd_cvm, c.ticker, c.tipo, c.fundos
            FROM cda_tk c JOIN raiz r ON r.raiz = substr(c.ticker, 1, 4)
        ),
        todos AS (
            SELECT cd_cvm, ticker FROM fca WHERE vigente
            UNION
            -- Um BDR só pertence à companhia se ela mesma o declara: o BDR de uma sucessora estrangeira
            -- pode herdar a raiz do código antigo (JBSS32 é da JBS N.V., não da JBS S.A.).
            SELECT cd_cvm, ticker FROM mkt WHERE length(ticker) = 5 OR ticker LIKE '____11'
        )
        SELECT t.cd_cvm, t.ticker,
               CASE WHEN t.ticker LIKE '____3' THEN 'ON' WHEN t.ticker LIKE '____11' THEN 'UNT'
                    WHEN length(t.ticker) = 5 THEN 'PN' ELSE 'BDR' END AS classe,
               coalesce(f.tipo, m.tipo) AS tipo, f.mercado,
               coalesce(f.segmento, (SELECT any_value(x.segmento) FROM fca_tk x
                                      WHERE x.cd_cvm = t.cd_cvm AND x.atual AND x.segmento IS NOT NULL
                                        AND x.tipo NOT ILIKE 'Deb%' AND x.tipo NOT ILIKE 'Nota%')) AS segmento,
               m.ticker IS NOT NULL AS negociado, coalesce(m.fundos, 0) AS fundos
        FROM todos t LEFT JOIN fca f USING (cd_cvm, ticker) LEFT JOIN mkt m USING (cd_cvm, ticker)
    """)

    # ------------------------------------------------------------------ cotações de fim de mês
    con.execute(f"""
        CREATE OR REPLACE TABLE preco_mensal AS
        SELECT r.cd_cvm, c.ticker, c.dt, median(c.vl / c.qt) AS preco, count(DISTINCT c.cnpj) AS fundos
        FROM cda c JOIN raiz r ON r.raiz = substr(c.ticker, 1, 4)
        WHERE regexp_matches(c.ticker, '{TICKER}') AND c.aplic IN ({price_aplic})
        GROUP BY 1, 2, 3
        HAVING count(DISTINCT c.cnpj) >= {MIN_FUNDS}
           AND quantile_cont(c.vl / c.qt, 0.75) - quantile_cont(c.vl / c.qt, 0.25) <= {MAX_SPREAD} * median(c.vl / c.qt)
    """)
    con.execute("""
        CREATE OR REPLACE TABLE cotacao AS
        SELECT p.cd_cvm, p.ticker, t.classe, p.preco, p.dt, p.fundos
        FROM preco_mensal p JOIN empresa_ticker t USING (cd_cvm, ticker)
        WHERE p.dt >= (SELECT max(dt) FROM preco_mensal) - INTERVAL 100 DAY
        QUALIFY row_number() OVER (PARTITION BY p.ticker ORDER BY p.dt DESC) = 1
    """)

    # ------------------------------------------------------------------ fundos detentores
    registry = all((W / f).exists() for f in ("fundo_classe.parquet", "fundo_ids.parquet", "fundo_registro.parquet"))
    if registry:
        legacy = (f"UNION ALL SELECT cnpj, gestor, cnpj_gestor, 3 FROM '{W}/fundo_cad_legado.parquet' WHERE gestor IS NOT NULL"
                  if (W / "fundo_cad_legado.parquet").exists() else "")
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE fundo_gestor AS
            SELECT cnpj, arg_min(gestor, p) AS gestor, arg_min(cnpj_gestor, p) AS cnpj_gestor FROM (
                SELECT k.cnpj, f.gestor, f.cnpj_gestor, 1 AS p
                FROM '{W}/fundo_classe.parquet' k JOIN '{W}/fundo_ids.parquet' i USING (id_fundo)
                JOIN '{W}/fundo_registro.parquet' f ON f.cnpj = i.cnpj WHERE f.gestor IS NOT NULL
                UNION ALL SELECT cnpj, gestor, cnpj_gestor, 2 FROM '{W}/fundo_registro.parquet' WHERE gestor IS NOT NULL
                {legacy}
            ) GROUP BY cnpj
        """)
    else:
        con.execute("CREATE OR REPLACE TEMP TABLE fundo_gestor (cnpj VARCHAR, gestor VARCHAR, cnpj_gestor VARCHAR)")
    # Mês de referência: o mais recente em que a contagem de fundos já voltou ao normal (fora do sigilo).
    con.execute(f"""
        CREATE OR REPLACE TABLE detentor AS
        WITH meses AS (
            SELECT dt, count(DISTINCT cnpj) AS n FROM cda
            WHERE dt >= (SELECT max(dt) FROM cda) - INTERVAL 13 MONTH GROUP BY dt
        ),
        ref AS (SELECT max(dt) AS dt FROM meses WHERE n >= 0.85 * (SELECT max(n) FROM meses)),
        pos AS (
            SELECT r.cd_cvm, c.ticker, c.cnpj, any_value(c.fundo) AS fundo, sum(c.qt) AS qt, sum(c.vl) AS vl, c.dt
            FROM cda c JOIN ref ON c.dt = ref.dt JOIN raiz r ON r.raiz = substr(c.ticker, 1, 4)
            WHERE regexp_matches(c.ticker, '{TICKER}') AND c.aplic <> 'Brazilian Depository Receipt - BDR'
            GROUP BY r.cd_cvm, c.ticker, c.cnpj, c.dt
        )
        SELECT p.*, g.gestor, g.cnpj_gestor FROM pos p LEFT JOIN fundo_gestor g ON g.cnpj = p.cnpj
    """)

    tk, cos, traded = con.execute(
        "SELECT count(*), count(DISTINCT cd_cvm), count(*) FILTER (negociado) FROM empresa_ticker").fetchone()
    quoted, last = con.execute("SELECT count(*), max(dt) FROM cotacao").fetchone()
    held, funds, ref_dt = con.execute("SELECT count(DISTINCT cd_cvm), count(DISTINCT cnpj), max(dt) FROM detentor").fetchone()
    log(f"mercado: {tk:,} códigos de {cos:,} companhias ({traded:,} em carteiras de fundos); "
        f"{quoted:,} com cotação até {last}; detentores de {held or 0:,} companhias em {funds or 0:,} fundos ({ref_dt})")
    missing = con.execute("""
        SELECT c.ticker, round(c.vl / 1e6) FROM cda_tk c
        WHERE substr(c.ticker, 1, 4) NOT IN (SELECT raiz FROM raiz) AND c.tipo LIKE 'Ação%' AND c.vl > 50e6
        ORDER BY c.vl DESC LIMIT 12
    """).fetchall()
    if missing:
        log("mercado: papéis sem companhia ligada (acrescente em pipeline/ref/tickers.csv): "
            + ", ".join(f"{t} (R$ {int(v):,} mi em fundos)" for t, v in missing))
