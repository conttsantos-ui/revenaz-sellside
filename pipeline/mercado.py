"""Mercado: códigos de negociação, cotações de fim de mês e fundos detentores.

O formulário cadastral (FCA) diz qual código pertence a qual companhia; as carteiras
de fundos (CDA) dizem o que de fato é negociado, a que preço e em quais fundos.

Saída (tabelas DuckDB):

- ``empresa_ticker``  códigos de negociação vigentes de cada companhia
- ``preco_mensal``    cotação de fechamento de fim de mês por código
- ``cotacao_cvm``     última cotação de fim de mês de cada código vigente
- ``b3_fechamento``   fechamento diário oficial de cada código vigente (quando há arquivo da B3)
- ``b3_resumo``       por código: fechamento, média de 90 dias, giro médio e faixa de 52 semanas
- ``cotacao``         cotação em uso de cada código: a da B3 quando existe e é mais nova, senão a de fim de mês
- ``unit``            composição das units (quantas ON e PN cada uma representa)
- ``detentor``        posição de cada fundo em cada ação, no último mês fora do sigilo
"""
from __future__ import annotations

import csv as _csv
import re

import duckdb

from . import b3, config
from .cvm_fundos import registro
from .util import log

W = config.WAREHOUSE / "cvm"
CDA = W / "cda"
REF = config.ROOT / "pipeline" / "ref" / "tickers.csv"
B3_GLOB = str(config.WAREHOUSE / "b3" / "cotahist_*.parquet")
B3_STALE_DAYS = 100     # papel sem negócio há mais tempo que isto não tem cotação em uso (mesma régua das carteiras)
CONFERE_DIAS = 10       # o último negócio até o fim do mês vale para a conferência se for de até tantos dias antes
FRESH_DAYS = 7          # cotação a até uma semana da mais recente da base conta como atual na receita do valor de mercado
PRESENCA_MIN = 0.10     # papel com negócio em menos que esta fração dos últimos 63 pregões não tem negociação regular
# Trava de leitura do arquivo da B3: com pelo menos B3_TRAVA_PARES papéis comparados, B3_TRAVA_MIN deles têm de
# fechar a até B3_TRAVA_TOL do preço que os fundos informaram à CVM para o mesmo fim de mês.
B3_TRAVA_PARES, B3_TRAVA_MIN, B3_TRAVA_TOL = 30, 0.8, 0.05

# Raiz de quatro posições + classe: 3 ON, 4 a 8 PN (PN, PNA, PNB…), 11 unit, 31 a 35 BDR.
TICKER = r"^[A-Z][A-Z0-9]{3}([3-8]|11|3[1-5])$"
MIN_FUNDS = 3       # fundos que precisam carregar o papel para valor ÷ quantidade valer como cotação
MAX_SPREAD = 0.01   # dispersão tolerada entre eles (intervalo interquartil ÷ mediana)
NEGLIGIBLE_CLASS = 0.001  # classe com menos de 0,1% das ações não precisa de cotação própria
# Entre as linhas do formulário cadastral para o mesmo código (ou a mesma companhia), a que vale: em negociação,
# listada, de início mais recente. O resto da ordem só existe para a escolha nunca depender da ordem de leitura.
MELHOR_LINHA = ("vigente DESC, listado DESC, dt_inicio DESC NULLS LAST, dt_listagem DESC NULLS LAST, "
                "segmento NULLS LAST, mercado NULLS LAST, tipo NULLS LAST")
# Espécie do valor mobiliário, pelo texto do formulário cadastral ou das carteiras de fundos ({tipo} = a coluna).
E_ACAO = "regexp_matches(lower(strip_accents({tipo})), '^(acoes|acao|units?|certificados? de deposito|bdr)')"
E_PN = "regexp_matches(lower(strip_accents({tipo})), '^(acoes preferenciais|acao preferencial)')"
E_BONUS = "regexp_matches(lower(strip_accents({tipo})), '^bonus')"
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

    ``quotes`` é ``{código: (classe, peso, recente[, rara])}`` com os códigos que têm cotação; ``recente``
    diz se a cotação é do último fechamento disponível e ``rara`` se o papel não tem negociação regular (ver
    ``rara``). Cada classe de ação é avaliada pela própria cotação, sobre todas as ações emitidas menos as em
    tesouraria. Faltando cotação recente de uma classe, usa a unit dividida pela sua composição; faltando
    também, aceita cotações mais antigas e, por fim, aplica a cotação que houver a todas as ações. Fora do
    primeiro caso o resultado é uma aproximação.

    Cotação de papel sem negociação regular não é preço de mercado da classe (um lote de cem ações a preço
    parado avaliaria milhões delas): fica fora da conta sempre que a companhia tem cotação de papel negociado, e
    a classe segue a regra acima como se não tivesse cotação. Quando as cotações de papel negociado não bastam
    para a conta (não há nenhuma, ou só a de uma unit sem composição conhecida), as raras entram e o resultado é
    sempre aproximação.

    Devolve ``(receita, aproximado)`` ou None quando não há cotação ou quantidade de ações.
    """
    quotes = {tk: q for tk, q in quotes.items() if q[0] in ("ON", "PN", "UNT")}
    firmes = {tk: q for tk, q in quotes.items() if not (len(q) > 3 and q[3])}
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

    def solve(pool: dict):
        def best(kind: str, fresh_only: bool):
            found = [(q[1] or 0, tk) for tk, q in pool.items() if q[0] == kind and (q[2] or not fresh_only)]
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

    found = solve(firmes) if firmes else None
    if found is None and len(firmes) < len(quotes):
        found = solve(quotes)
        if found:
            found = found[0], True
    return found


def peso(fonte: str | None, fundos, giro) -> float:
    """
    Desempate entre códigos da mesma classe na receita do valor de mercado: o giro na B3 quando o fechamento é
    dela (sempre à frente dos de fim de mês), senão quantos fundos informam o papel. A página repete a regra
    (app/js/store.js, valuation).
    """
    return 1e6 + (giro or 0) if fonte == "b3" else float(fundos or 0)


def rara(dias, pregoes) -> bool:
    """
    O papel não tem negociação regular? ``dias`` = pregões com negócio entre os últimos ``pregoes`` do mercado
    (63, ver ``b3.resumo``). Abaixo de ``PRESENCA_MIN`` deles, o fechamento é de negócio isolado: o preço pode
    ficar meses parado enquanto a classe negociada da companhia se move, e não serve para avaliar a classe
    inteira (``cap_recipe``). Sem a contagem (base só com fim de mês da CVM) nada é raro.
    """
    return bool(pregoes) and dias is not None and dias < PRESENCA_MIN * pregoes


def recente(dt, ultimo) -> bool:
    """A cotação é atual? Vale a do pregão mais recente da base e as de até uma semana antes dele."""
    return ultimo is not None and dt is not None and (ultimo - dt).days <= FRESH_DAYS


def b3_cotacoes(con: duckdb.DuckDBPyConnection, glob: str | None = None) -> int:
    """
    Põe o fechamento oficial da B3 por cima do fechamento de fim de mês das carteiras de fundos.

    Lê ``cotahist_*.parquet`` e precisa de ``raiz`` (raiz do código → companhia), ``empresa_ticker`` e
    ``cotacao_cvm``. Cria:

    - ``b3_fechamento``  série diária dos códigos vigentes (quando o código muda, a série continua sob o atual)
    - ``b3_resumo``      por código: ver ``b3.resumo``; ``bdi`` é a situação do papel no último pregão
    - ``b3_parado``      códigos com negócio no arquivo, mas não nos últimos 100 dias: data e preço do último
    - ``b3_evento``      grupamentos, bonificações e desdobramentos que a B3 marcou no papel, com o salto do preço
    - ``b3_confere``     o fechamento da B3 no fim do mês contra o preço que os fundos informaram à CVM
    - ``cotacao``        a cotação em uso, com ``fonte`` ('b3' ou 'cvm'), ``giro`` (R$ por dia, só da B3) e ``rara``
                         (papel sem negociação regular: ver ``rara``; o preço de fundos de um papel que o arquivo
                         da B3 alcança e que não negocia há mais de 100 dias também é raro)

    A B3 vale sempre que o papel tem negócio nos últimos 100 dias e o arquivo dela alcança a data da CVM: o
    preço dos fundos é o do último negócio, e a B3 diz de quando ele é. Sem arquivo da B3, ``cotacao`` é a
    ``cotacao_cvm``; idem se o arquivo não passar na trava de leitura (menos de ``B3_TRAVA_MIN`` dos papéis
    comparados a até ``B3_TRAVA_TOL`` do preço dos fundos). Devolve quantos códigos ficaram com a B3.
    """
    import glob as _glob
    glob = glob or B3_GLOB
    con.execute("""CREATE OR REPLACE TABLE b3_resumo (cd_cvm INTEGER, ticker VARCHAR, classe VARCHAR, dt DATE, px DOUBLE,
        px_ant DOUBLE, dt_ant DATE, media90 DOUBLE, dias90 INTEGER, giro21 DOUBLE, giro63 DOUBLE, dias63 INTEGER,
        pregoes63 INTEGER, max52 DOUBLE, min52 DOUBLE, desde DATE, quebra DATE, bdi VARCHAR, evento VARCHAR,
        salto DATE, salto_var DOUBLE)""")
    con.execute("CREATE OR REPLACE TABLE b3_parado (cd_cvm INTEGER, ticker VARCHAR, dt DATE, preco DOUBLE)")
    con.execute("CREATE OR REPLACE TABLE b3_evento (cd_cvm INTEGER, ticker VARCHAR, dt DATE, evento VARCHAR, razao DOUBLE)")
    con.execute("CREATE OR REPLACE TABLE b3_fechamento (cd_cvm INTEGER, ticker VARCHAR, dt DATE, preco DOUBLE, volume DOUBLE)")
    con.execute("""CREATE OR REPLACE TABLE b3_confere (cd_cvm INTEGER, ticker VARCHAR, dt_cvm DATE, px_cvm DOUBLE,
        dt_b3 DATE, px_b3 DOUBLE, dif DOUBLE)""")
    fim = lido = None
    if _glob.glob(glob):
        pregoes = [r[0] for r in con.execute(f"SELECT DISTINCT dt FROM '{glob}' ORDER BY dt").fetchall()]
        fim = pregoes[-1] if pregoes else None
        # Papel da companhia = mesma raiz (qualquer versão do formulário cadastral) e mesmo sufixo de um código vigente.
        rows = con.execute(f"""
            SELECT t.cd_cvm, t.ticker, t.classe, d.dt, d.fechamento, d.maxima, d.minima, d.quantidade, d.volume, d.bdi, d.especi
            FROM '{glob}' d JOIN raiz r ON r.raiz = substr(d.ticker, 1, 4)
            JOIN empresa_ticker t ON t.cd_cvm = r.cd_cvm AND substr(t.ticker, 5) = substr(d.ticker, 5)
            WHERE regexp_matches(d.ticker, '{TICKER}')
            ORDER BY t.cd_cvm, t.ticker, d.dt
        """).fetchall()
        series: dict[tuple, dict] = {}
        for cd, tk, cl, d, px, hi, lo, qt, vol, bdi, esp in rows:
            # código antigo e novo no mesmo dia não acontece; por garantia, fica o registro de maior volume
            day = series.setdefault((cd, tk, cl), {})
            if d not in day or vol > day[d][5]:
                day[d] = (d, px, hi, lo, qt, vol, bdi, esp)
        cvm = {(cd, tk): (d, px) for cd, tk, d, px in con.execute("SELECT cd_cvm, ticker, dt, preco FROM cotacao_cvm").fetchall()}
        out, daily, confere, parado, marcados = [], [], [], [], []
        for (cd, tk, cl), day in series.items():
            pts = [day[d] for d in sorted(day)]
            r = b3.resumo(pts, pregoes)
            if not r:
                continue
            marcados += [(cd, tk, d, letras, razao) for d, letras, razao in r["eventos"]]
            if (fim - r["dt"]).days > B3_STALE_DAYS:
                parado.append((cd, tk, r["dt"], r["px"]))
                continue
            out.append((cd, tk, cl, r["dt"], r["px"], r["px_ant"], r["dt_ant"], r["media90"], r["dias90"], r["giro21"], r["giro63"],
                        r["dias63"], r["pregoes63"], r["max52"], r["min52"], r["desde"], r["quebra"], pts[-1][6],
                        r["evento"], r["salto"], r["salto_var"]))
            daily += [(cd, tk, pt[0], pt[1], pt[5]) for pt in pts]
            ref = cvm.get((cd, tk))
            if ref and ref[1] and ref[1] > 0:
                # Os fundos informam a posição do último dia do mês pelo preço do último negócio até ali.
                same = [pt for pt in pts if pt[0] <= ref[0] and (ref[0] - pt[0]).days <= CONFERE_DIAS]
                if same:
                    confere.append((cd, tk, ref[0], ref[1], same[-1][0], same[-1][1], same[-1][1] / ref[1] - 1))
        # Trava de leitura: as duas fontes são independentes e, lido direito, o arquivo confere em quase todos os papéis.
        # Se a maioria diverge, o problema é o arquivo ou a leitura dele: a rodada fica só com a CVM.
        perto = sum(1 for c in confere if abs(c[6]) <= B3_TRAVA_TOL)
        if len(confere) >= B3_TRAVA_PARES and perto < B3_TRAVA_MIN * len(confere):
            log(f"mercado: ATENÇÃO, o fechamento da B3 só confere com as carteiras de fundos em {perto} de {len(confere)} papéis; "
                "o arquivo parece fora do leiaute esperado. As cotações da B3 ficam fora desta rodada e a base segue com o fim de mês da CVM.")
            out, daily, confere, parado, marcados = [], [], [], [], []
        lido = fim if out else None
        if marcados:
            con.executemany("INSERT INTO b3_evento VALUES (?, ?, ?, ?, ?)", marcados)
        if out:
            con.executemany("INSERT INTO b3_resumo VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", out)
            _bulk(con, "b3_fechamento", daily)
        if parado:
            con.executemany("INSERT INTO b3_parado VALUES (?, ?, ?, ?)", parado)
        if confere:
            con.executemany("INSERT INTO b3_confere VALUES (?, ?, ?, ?, ?, ?, ?)", confere)
    con.execute("""
        CREATE OR REPLACE TABLE cotacao AS
        WITH j AS (
            SELECT coalesce(b.cd_cvm, c.cd_cvm) AS cd_cvm, coalesce(b.ticker, c.ticker) AS ticker,
                   coalesce(b.classe, c.classe) AS classe,
                   b.dt IS NOT NULL AND (c.dt IS NULL OR b.dt >= c.dt OR ?::DATE >= c.dt) AS usa_b3,
                   b.px, b.dt AS dt_b3, c.preco AS px_cvm, c.dt AS dt_cvm, coalesce(c.fundos, 0) AS fundos,
                   coalesce(b.giro63, b.giro21) AS giro, b.dias63, b.pregoes63
            FROM b3_resumo b FULL JOIN cotacao_cvm c ON c.cd_cvm = b.cd_cvm AND c.ticker = b.ticker
        )
        SELECT cd_cvm, ticker, classe, CASE WHEN usa_b3 THEN px ELSE px_cvm END AS preco,
               CASE WHEN usa_b3 THEN dt_b3 ELSE dt_cvm END AS dt, fundos,
               CASE WHEN usa_b3 THEN 'b3' ELSE 'cvm' END AS fonte, CASE WHEN usa_b3 THEN giro END AS giro,
               coalesce(CASE WHEN usa_b3 THEN pregoes63 > 0 AND dias63 < ? * pregoes63
                             ELSE ?::DATE IS NOT NULL AND dt_cvm <= ?::DATE END, false) AS rara
        FROM j
    """, [fim, PRESENCA_MIN, lido, lido])
    return con.execute("SELECT count(*) FROM cotacao WHERE fonte = 'b3'").fetchone()[0]


def _bulk(con: duckdb.DuckDBPyConnection, table: str, rows: list[tuple]) -> None:
    """Carga da série diária (cd_cvm, código, data, preço, volume) por arquivo temporário: linha a linha é lento."""
    import os
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8", newline="") as fh:
        _csv.writer(fh).writerows(rows)
        name = fh.name
    try:
        con.execute(f"INSERT INTO {table} SELECT * FROM read_csv('{name}', header=false, columns={{'cd_cvm': 'INTEGER', "
                    "'ticker': 'VARCHAR', 'dt': 'DATE', 'preco': 'DOUBLE', 'volume': 'DOUBLE'}) ORDER BY ticker, dt")
    finally:
        os.unlink(name)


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
               coalesce(trim(v.Data_Fim_Listagem), '') = '' AS listado,
               TRY_CAST(trim(v.Data_Inicio_Negociacao) AS DATE) AS dt_inicio,
               TRY_CAST(trim(v.Data_Inicio_Listagem) AS DATE) AS dt_listagem,
               nullif(trim(v.Composicao_BDR_Unit), '') AS composicao
        FROM '{W}/fca_valores.parquet' v JOIN doc d ON d.id_doc = v.ID_Documento
        WHERE d.cd_cvm IS NOT NULL
    """)
    # Raiz do código → companhia. Vale qualquer versão do FCA (pega códigos antigos, como ELET antes de AXIA).
    # Duas companhias com a mesma raiz: fica a que a declara no formulário atual, depois a que a tem em negociação,
    # depois o registro mais novo na CVM. O critério é fixo para a base não mudar de uma geração para outra.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE raiz AS
        SELECT raiz, cd_cvm, n_atuais FROM (
            SELECT *, count(*) FILTER (atual) OVER (PARTITION BY raiz) AS n_atuais FROM (
                SELECT substr(ticker, 1, 4) AS raiz, cd_cvm, bool_or(atual) AS atual, bool_or(atual AND vigente) AS vigente
                FROM fca_tk
                WHERE regexp_matches(ticker, '^[A-Z][A-Z0-9]{3}([0-9]{1,2})?$')
                GROUP BY 1, 2))
        QUALIFY row_number() OVER (PARTITION BY raiz ORDER BY atual DESC, vigente DESC, cd_cvm DESC) = 1
    """)
    over = _overrides()
    fixadas = {raiz for raiz, _ in over}
    disputadas = [r for (r,) in con.execute("SELECT raiz FROM raiz WHERE n_atuais > 1 ORDER BY 1").fetchall() if r not in fixadas]
    if disputadas:
        log(f"mercado: raiz declarada por mais de uma companhia ({', '.join(disputadas)}); "
            "ficou a de registro mais novo. Para fixar outra, use pipeline/ref/tickers.csv")
    con.execute("ALTER TABLE raiz DROP COLUMN n_atuais")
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
        SELECT ticker, max({{'dt': dt, 'tipo': tipo}}).tipo AS tipo, max(dt) AS dt, count(DISTINCT cnpj) AS fundos,
               sum(vl ORDER BY vl) AS vl
        FROM cda
        WHERE dt >= (SELECT max(dt) FROM cda) - INTERVAL 100 DAY
          AND regexp_matches(ticker, '{TICKER}') AND aplic IN ({price_aplic})
        GROUP BY 1
    """)

    con.execute(f"""
        CREATE OR REPLACE TABLE empresa_ticker AS
        WITH fca AS (
            -- O formulário lista o histórico do código (o segmento antigo, com data de fim, e o atual): vale a linha
            -- em vigor de início mais recente.
            SELECT cd_cvm, ticker, tipo, mercado, segmento, vigente, dt_inicio
            FROM fca_tk WHERE atual AND regexp_matches(ticker, '{TICKER}')
            QUALIFY row_number() OVER (PARTITION BY cd_cvm, ticker ORDER BY {MELHOR_LINHA}) = 1
        ),
        seg AS (
            -- Segmento de listagem da companhia: o da linha de ação ou unit em vigor de início mais recente.
            SELECT cd_cvm, segmento FROM fca_tk
            WHERE atual AND segmento IS NOT NULL AND {E_ACAO.format(tipo='tipo')}
            QUALIFY row_number() OVER (PARTITION BY cd_cvm ORDER BY {MELHOR_LINHA}) = 1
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
               -- Final 11 é unit, mas a B3 também o usa para ação preferencial de classe alta (BRGE11, a classe E).
               CASE WHEN t.ticker LIKE '____3' THEN 'ON'
                    WHEN t.ticker LIKE '____11' THEN CASE WHEN {E_PN.format(tipo='coalesce(f.tipo, m.tipo)')} THEN 'PN' ELSE 'UNT' END
                    WHEN length(t.ticker) = 5 THEN 'PN' ELSE 'BDR' END AS classe,
               coalesce(f.tipo, m.tipo) AS tipo, f.mercado,
               coalesce(f.segmento, s.segmento) AS segmento,
               m.ticker IS NOT NULL AS negociado, coalesce(m.fundos, 0) AS fundos,
               f.vigente, f.dt_inicio
        FROM todos t LEFT JOIN fca f USING (cd_cvm, ticker) LEFT JOIN mkt m USING (cd_cvm, ticker)
        LEFT JOIN seg s USING (cd_cvm)
        -- Bônus de subscrição também leva final 11 e não é ação: fora do cadastro, para ninguém o tomar por unit.
        WHERE NOT {E_BONUS.format(tipo="coalesce(f.tipo, m.tipo, '')")}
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
        CREATE OR REPLACE TABLE cotacao_cvm AS
        SELECT p.cd_cvm, p.ticker, t.classe, p.preco, p.dt, p.fundos
        FROM preco_mensal p JOIN empresa_ticker t USING (cd_cvm, ticker)
        WHERE p.dt >= (SELECT max(dt) FROM preco_mensal) - INTERVAL 100 DAY
        QUALIFY row_number() OVER (PARTITION BY p.ticker ORDER BY p.dt DESC) = 1
    """)
    n_b3 = b3_cotacoes(con)
    n_all = con.execute("SELECT count(*) FROM cotacao").fetchone()[0]
    log(f"mercado: {n_all} códigos com cotação" + (f", {n_b3} pelo fechamento diário da B3" if n_b3 else " (fim de mês, CVM)"))

    # ------------------------------------------------------------------ fundos detentores
    registry = all((W / f).exists() for f in ("fundo_classe.parquet", "fundo_ids.parquet", "fundo_registro.parquet"))
    if registry:
        reg = registro(W / "fundo_registro.parquet", com_gestor=True)   # uma linha por fundo (ver a cogestão lá)
        legacy = (f"UNION ALL SELECT cnpj, gestor, cnpj_gestor, 3 FROM '{W}/fundo_cad_legado.parquet' WHERE gestor IS NOT NULL"
                  if (W / "fundo_cad_legado.parquet").exists() else "")
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE fundo_gestor AS
            SELECT cnpj, gestor, cnpj_gestor FROM (
                SELECT k.cnpj, f.gestor, f.cnpj_gestor, 1 AS p
                FROM '{W}/fundo_classe.parquet' k JOIN '{W}/fundo_ids.parquet' i USING (id_fundo)
                JOIN {reg} f ON f.cnpj = i.cnpj
                UNION ALL SELECT cnpj, gestor, cnpj_gestor, 2 FROM {reg}
                {legacy}
            ) QUALIFY row_number() OVER (PARTITION BY cnpj ORDER BY p, gestor, cnpj_gestor NULLS LAST) = 1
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
            SELECT r.cd_cvm, c.ticker, c.cnpj, min(c.fundo) AS fundo, sum(c.qt ORDER BY c.qt) AS qt,
                   sum(c.vl ORDER BY c.vl) AS vl, c.dt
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
