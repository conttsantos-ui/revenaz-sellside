"""Investidores financeiros: fundos de participações (FIP), gestoras e ofertas públicas.

Saída (tabelas DuckDB):

- ``fip``            um FIP por linha, com o informe mais recente e o gestor
- ``fip_historico``  patrimônio e capital por fundo ao fim de cada ano
- ``gestora``        gestoras agregadas (nº de fundos, patrimônio, capital a chamar)
- ``oferta``         ofertas públicas de distribuição (mercado de capitais)

"Capital a chamar" = capital comprometido − capital integralizado: é a medida
pública mais próxima do *dry powder* de cada fundo.
"""
from __future__ import annotations

import duckdb

from . import config
from .cvm_fundos import registro
from .util import log, norm_name

W = config.WAREHOUSE / "cvm"

# Um informe com patrimônio acima disto quase sempre é erro de digitação (valor em
# centavos, por exemplo); esses registros ficam fora dos totais por gestora.
PL_MAXIMO_PLAUSIVEL = 150e9
# Capital comprometido muito acima de tudo o que o fundo já recebeu e vale: mesma natureza de erro
# (um informe de 2026 traz R$ 305,9 bilhões comprometidos num fundo de R$ 0,4 bilhão).
CAPITAL_SUSPEITO = (
    "coalesce({a}capital_comprometido, 0) > 10e9 AND coalesce({a}capital_comprometido, 0) > "
    "50 * greatest(coalesce({a}pl, 0), coalesce({a}capital_integralizado, 0))"
)


def _tipo_fip(nome: str | None, classe: str | None) -> str:
    s = f"{nome or ''} {classe or ''}".upper()
    if "INFRAESTRUTURA" in s or "FIP-IE" in s or "FIP IE" in s or " IE " in f" {classe or ''} ":
        return "Infraestrutura"
    if "CAPITAL SEMENTE" in s or "FIP CS" in s:
        return "Capital Semente"
    if "EMPRESAS EMERGENTES" in s or "FIP EE" in s:
        return "Empresas Emergentes"
    if "PD&I" in s or "INOVA" in s:
        return "PD&I"
    if "MULTIESTRAT" in s or "FIP MULTI" in s:
        return "Multiestratégia"
    return "Outros"


def build(con: duckdb.DuckDBPyConnection) -> None:
    if not (W / "fip_informe.parquet").exists():
        log("fundos: sem dados de FIP no warehouse — etapa pulada")
        return

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE fip_base AS
        WITH ult AS (
            SELECT * FROM '{W}/fip_informe.parquet'
            QUALIFY row_number() OVER (PARTITION BY cnpj ORDER BY dt DESC, pl DESC NULLS LAST, nome NULLS LAST) = 1
        ),
        classe AS (
            -- pós-RCVM 175 o informe vem pelo CNPJ da classe: o id interno leva ao fundo e ao gestor
            SELECT c.cnpj, i.cnpj AS cnpj_fundo, c.classificacao, c.situacao
            FROM '{W}/fundo_classe.parquet' c JOIN '{W}/fundo_ids.parquet' i USING (id_fundo)
            QUALIFY row_number() OVER (PARTITION BY c.cnpj ORDER BY c.dt_pl DESC NULLS LAST, i.cnpj,
                                                                    c.classificacao NULLS LAST, c.situacao NULLS LAST) = 1
        ),
        reg AS (
            -- uma linha por fundo: registro em funcionamento, mais recente; na cogestão, a gestora de mais fundos
            SELECT * FROM {registro(W / 'fundo_registro.parquet')}
        )
        SELECT u.cnpj, coalesce(r.nome, r2.nome, u.nome) AS nome, u.dt, u.pl,
               u.capital_comprometido, u.capital_subscrito, u.capital_integralizado, u.cotistas,
               u.publico_alvo,
               u.pct_pf, u.pct_pj_nao_financ, u.pct_banco, u.pct_pj_financ, u.pct_invnr, u.pct_eapc,
               u.pct_efpc, u.pct_rpps, u.pct_segur, u.pct_fi, u.pct_fii, u.pct_outro,
               coalesce(r.gestor, r2.gestor, l.gestor) AS gestor,
               coalesce(r.cnpj_gestor, r2.cnpj_gestor, l.cnpj_gestor) AS cnpj_gestor,
               coalesce(r.admin, r2.admin, l.admin) AS admin,
               coalesce(r.cnpj_admin, r2.cnpj_admin, l.cnpj_admin) AS cnpj_admin,
               coalesce(c.situacao, r.situacao, r2.situacao, l.situacao) AS situacao,
               coalesce(r.dt_registro, r2.dt_registro, l.dt_registro) AS dt_registro,
               coalesce(c.classificacao, l.classe) AS classe_cvm
        FROM ult u
        LEFT JOIN classe c USING (cnpj)
        LEFT JOIN reg r ON r.cnpj = u.cnpj
        LEFT JOIN reg r2 ON r2.cnpj = c.cnpj_fundo
        LEFT JOIN '{W}/fundo_cad_legado.parquet' l ON l.cnpj = u.cnpj
    """)
    rows = con.execute("SELECT cnpj, nome, classe_cvm, gestor FROM fip_base").fetchall()
    con.execute("CREATE OR REPLACE TEMP TABLE fip_extra (cnpj VARCHAR, tipo VARCHAR, gestor_norm VARCHAR)")
    con.executemany("INSERT INTO fip_extra VALUES (?, ?, ?)",
                    [(c, _tipo_fip(n, k), norm_name(g)) for c, n, k, g in rows])
    con.execute(f"""
        CREATE OR REPLACE TABLE fip AS
        SELECT b.*, x.tipo, x.gestor_norm,
               greatest(coalesce(b.capital_comprometido, 0) - coalesce(b.capital_integralizado, 0), 0) AS capital_a_chamar,
               b.dt >= (SELECT max(dt) FROM fip_base) - INTERVAL 14 MONTH
                   AND coalesce(b.situacao, '') NOT ILIKE '%cancel%' AS ativo,
               b.pl > {PL_MAXIMO_PLAUSIVEL} AS pl_suspeito,
               {CAPITAL_SUSPEITO.format(a='b.')} AS capital_suspeito
        FROM fip_base b JOIN fip_extra x USING (cnpj)
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE fip_historico AS
        SELECT cnpj, year(dt) AS ano, dt, pl, capital_comprometido, capital_integralizado
        FROM '{W}/fip_informe.parquet'
        QUALIFY row_number() OVER (PARTITION BY cnpj, year(dt) ORDER BY dt DESC) = 1
    """)
    gestoras(con)

    if (W / "oferta.parquet").exists():
        con.execute(f"""
            CREATE OR REPLACE TABLE oferta AS
            SELECT *,
                   CASE
                       WHEN regexp_matches(a, 'acoes|acao|bdr|certificado de deposito|units?\\b|bonus de subscricao') THEN 'Ações'
                       WHEN regexp_matches(a, 'debenture') THEN 'Debêntures'
                       WHEN regexp_matches(a, 'nota') THEN 'Notas comerciais'
                       WHEN regexp_matches(a, 'imobiliarios|\\bcri\\b') THEN 'CRI'
                       WHEN regexp_matches(a, 'agronegocio|\\bcra\\b|cdca|produto rural') THEN 'CRA e agro'
                       WHEN regexp_matches(a, 'fidc|direitos creditorios') THEN 'FIDC'
                       WHEN regexp_matches(a, 'fii|imobiliario') THEN 'FII'
                       WHEN regexp_matches(a, 'fip|participacoes') THEN 'FIP'
                       WHEN regexp_matches(a, 'fiagro') THEN 'Fiagro'
                       WHEN regexp_matches(a, 'securitizacao|recebiveis') THEN 'Securitização'
                       WHEN regexp_matches(a, 'fundo|cotas|quotas') THEN 'Outros fundos'
                       ELSE 'Outros'
                   END AS classe
            FROM (SELECT *, lower(strip_accents(ativo)) AS a FROM '{W}/oferta.parquet' WHERE dt IS NOT NULL)
        """)
        con.execute("ALTER TABLE oferta DROP COLUMN a")

    n, ativos, g = con.execute(
        "SELECT (SELECT count(*) FROM fip), (SELECT count(*) FROM fip WHERE ativo), (SELECT count(*) FROM gestora WHERE fundos > 0)"
    ).fetchone()
    log(f"fundos: {n:,} FIPs ({ativos:,} ativos) de {g:,} gestoras")


def gestoras(con: duckdb.DuckDBPyConnection) -> None:
    """
    Tabela ``gestora``, a partir de ``fip``: fundos agrupados pelo CNPJ do gestor (sem CNPJ, pelo nome padronizado).
    O nome exibido é o mais frequente e a estratégia predominante é a de mais fundos ativos; os empates têm critério
    (ordem alfabética; maior patrimônio, depois ordem alfabética) para a mesma base dar sempre a mesma resposta.
    """
    con.execute("""
        CREATE OR REPLACE TABLE gestora AS
        WITH f AS (
            SELECT *, coalesce(cnpj_gestor, 'nome:' || gestor_norm) AS id FROM fip WHERE gestor IS NOT NULL
        ),
        nm AS (
            SELECT id, gestor AS nome FROM (SELECT id, gestor, count(*) AS n FROM f GROUP BY 1, 2)
            QUALIFY row_number() OVER (PARTITION BY id ORDER BY n DESC, gestor) = 1
        ),
        tp AS (
            SELECT id, tipo AS tipo_predominante FROM (
                SELECT id, tipo, count(*) AS n, coalesce(sum(pl ORDER BY cnpj, pl) FILTER (NOT pl_suspeito), 0) AS pl
                FROM f WHERE ativo GROUP BY 1, 2)
            QUALIFY row_number() OVER (PARTITION BY id ORDER BY n DESC, round(pl) DESC, tipo) = 1
        )
        SELECT f.id,
               min(n.nome) AS nome,                       -- um só por gestora (nm)
               max(f.cnpj_gestor) AS cnpj,
               count(*) FILTER (ativo) AS fundos,
               count(*) AS fundos_historico,
               -- somas na ordem do CNPJ do fundo: soma de ponto flutuante em outra ordem muda o último algarismo
               sum(pl ORDER BY f.cnpj, pl) FILTER (ativo AND NOT pl_suspeito) AS pl,
               sum(capital_comprometido ORDER BY f.cnpj, capital_comprometido)
                   FILTER (ativo AND NOT pl_suspeito AND NOT capital_suspeito) AS capital_comprometido,
               sum(capital_integralizado ORDER BY f.cnpj, capital_integralizado)
                   FILTER (ativo AND NOT pl_suspeito) AS capital_integralizado,
               sum(capital_a_chamar ORDER BY f.cnpj, capital_a_chamar)
                   FILTER (ativo AND NOT pl_suspeito AND NOT capital_suspeito) AS capital_a_chamar,
               min(dt_registro) AS desde,
               min(t.tipo_predominante) AS tipo_predominante   -- idem (tp)
        FROM f JOIN nm n USING (id) LEFT JOIN tp t USING (id)
        GROUP BY f.id
    """)
