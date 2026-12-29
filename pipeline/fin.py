"""Padronização das demonstrações financeiras da CVM.

Entrada: ``warehouse/cvm/fin/*.parquet`` (contas como reportadas, R$ mil).
Saída (tabelas DuckDB):

- ``fin_raw``      contas como reportadas, só na visão preferida de cada documento
- ``fin_anual``    um registro por companhia e exercício (DFP)
- ``fin_tri``      um registro por companhia e trimestre isolado (ITR + 4º tri derivado)
- ``fin_ltm``      últimos doze meses de cada companhia

Regras principais
-----------------
* Visão: consolidado quando existe, senão individual.
* Modelo de contas: ``geral`` (indústria, comércio, serviços), ``banco`` ou
  ``seguradora``, detectado pela descrição da conta 3.01. EBIT, EBITDA, dívida
  líquida e capex só são calculados no modelo geral.
* EBITDA = EBIT (conta 3.05) + depreciação e amortização — a definição da
  Resolução CVM 156. D&A vem da DVA (7.04.01); sem DVA, do fluxo de caixa.
* Dívida bruta = empréstimos e financiamentos de curto e longo prazo
  (2.01.04 + 2.02.01, que incluem debêntures e arrendamentos quando a companhia
  os classifica ali). Dívida líquida = dívida bruta − caixa − aplicações financeiras.
* Capex = saídas de caixa de investimento cuja descrição cita imobilizado,
  intangível ou ativo de contrato.
* Trimestre isolado: linhas da DRE do próprio trimestre; itens de fluxo de caixa
  e D&A pela diferença entre acumulados. 4º trimestre = exercício − acumulado de 9 meses.
"""
from __future__ import annotations

import duckdb

from . import config
from .util import log

FIN_GLOB = str(config.WAREHOUSE / "cvm" / "fin")

# Métricas de fluxo (acumulam no período) e de estoque (posição na data).
FLOW = [
    "receita", "custo", "lucro_bruto", "desp_vendas", "desp_ga", "outras_op", "equivalencia",
    "ebit", "res_financeiro", "rec_financeiras", "desp_financeiras", "lair", "ir_csll",
    "lucro_liquido", "lucro_controlador", "da", "fco", "fci", "fcf", "capex", "dividendos_pagos",
]
STOCK = [
    "ativo_total", "ativo_circulante", "caixa", "aplicacoes", "contas_receber", "estoques",
    "ativo_nao_circulante", "investimentos", "imobilizado", "intangivel",
    "passivo_circulante", "fornecedores", "divida_cp", "passivo_nao_circulante", "divida_lp",
    "patrimonio_liquido", "minoritarios",
]

_CAPEX = r"imobilizad|intangiv|ativo fixo|ativos? de contrato|ativo contratual|infraestrutura|bens de uso|direito de uso"
_NOT_CAPEX = r"venda|alienac|recebiment|baixa|resgate"
_DA = r"deprecia|amortiza|exaust"
_NOT_DA = r"capta|transac|agio|antecipad|juros|emprest|debent|divida|financiament|avp|provis|subvenc"
_DIVIDENDS = r"dividend|juros sobre o? ?capital|jcp|provento"


def _flow_sql() -> str:
    g = "tpl = 'geral'"
    dre, dfc, dva = "stmt = 'DRE'", "stmt = 'DFC'", "stmt = 'DVA'"
    lvl2, lvl3 = "length(cd_conta) = 4", "length(cd_conta) = 7"
    return f"""
        max(vl) FILTER ({dre} AND cd_conta = '3.01') AS receita,
        max(vl) FILTER ({dre} AND cd_conta = '3.02') AS custo,
        max(vl) FILTER ({dre} AND cd_conta = '3.03') AS lucro_bruto,
        max(vl) FILTER ({dre} AND {g} AND cd_conta = '3.04.01') AS desp_vendas,
        max(vl) FILTER ({dre} AND {g} AND cd_conta = '3.04.02') AS desp_ga,
        sum(vl) FILTER ({dre} AND {g} AND cd_conta IN ('3.04.03', '3.04.04', '3.04.05')) AS outras_op,
        max(vl) FILTER ({dre} AND {lvl3} AND ds_norm LIKE 'resultado d_ equivalencia patrimonial%') AS equivalencia,
        max(vl) FILTER ({dre} AND {lvl2} AND ds_norm LIKE 'resultado antes do resultado financeiro e dos tributos%') AS ebit,
        max(vl) FILTER ({dre} AND {lvl2} AND ds_norm = 'resultado financeiro') AS res_financeiro,
        max(vl) FILTER ({dre} AND {g} AND cd_conta = '3.06.01') AS rec_financeiras,
        max(vl) FILTER ({dre} AND {g} AND cd_conta = '3.06.02') AS desp_financeiras,
        max(vl) FILTER ({dre} AND {lvl2} AND ds_norm LIKE 'resultado antes dos tributos sobre o lucro%') AS lair,
        max(vl) FILTER ({dre} AND {lvl2} AND ds_norm LIKE 'imposto de renda e contribuicao social sobre o lucro%') AS ir_csll,
        max(vl) FILTER ({dre} AND {lvl2} AND regexp_matches(ds_norm,
            '^lucro ?(/|ou) ?prejuizo( liquido)?( consolidado)? do periodo')) AS lucro_liquido,
        max(vl) FILTER ({dre} AND {lvl3} AND ds_norm LIKE 'atribuido a%socios da empresa controladora%') AS lucro_controlador,
        abs(max(vl) FILTER ({dva} AND {lvl3} AND ds_norm LIKE 'depreciacao, amortizacao e exaustao%')) AS da_dva,
        sum(vl) FILTER ({dfc} AND cd_conta LIKE '6.01.01.%' AND vl > 0
            AND regexp_matches(ds_norm, '{_DA}') AND NOT regexp_matches(ds_norm, '{_NOT_DA}')) AS da_dfc,
        max(vl) FILTER ({dfc} AND cd_conta = '6.01') AS fco,
        max(vl) FILTER ({dfc} AND cd_conta = '6.02') AS fci,
        max(vl) FILTER ({dfc} AND cd_conta = '6.03') AS fcf,
        -sum(vl) FILTER ({dfc} AND {g} AND cd_conta LIKE '6.02.%' AND {lvl3} AND vl < 0
            AND regexp_matches(ds_norm, '{_CAPEX}') AND NOT regexp_matches(ds_norm, '{_NOT_CAPEX}')) AS capex,
        -sum(vl) FILTER ({dfc} AND cd_conta LIKE '6.03.%' AND {lvl3} AND vl < 0
            AND regexp_matches(ds_norm, '{_DIVIDENDS}')) AS dividendos_pagos
    """


def _stock_sql() -> str:
    g = "tpl = 'geral'"
    a, p = "stmt = 'BPA'", "stmt = 'BPP'"
    lvl2 = "length(cd_conta) = 4"
    return f"""
        max(vl) FILTER ({a} AND cd_conta = '1') AS ativo_total,
        max(vl) FILTER ({a} AND {g} AND cd_conta = '1.01') AS ativo_circulante,
        max(vl) FILTER ({a} AND ds_norm LIKE 'caixa e equivalentes de caixa%'
            AND cd_conta IN ('1.01', '1.01.01')) AS caixa,
        max(vl) FILTER ({a} AND {g} AND cd_conta = '1.01.02') AS aplicacoes,
        max(vl) FILTER ({a} AND {g} AND cd_conta = '1.01.03') AS contas_receber,
        max(vl) FILTER ({a} AND {g} AND cd_conta = '1.01.04') AS estoques,
        max(vl) FILTER ({a} AND {g} AND cd_conta = '1.02') AS ativo_nao_circulante,
        max(vl) FILTER ({a} AND ds_norm = 'investimentos' AND cd_conta IN ('1.02.02', '1.05')) AS investimentos,
        max(vl) FILTER ({a} AND ds_norm = 'imobilizado' AND cd_conta IN ('1.02.03', '1.06')) AS imobilizado,
        max(vl) FILTER ({a} AND ds_norm = 'intangivel' AND cd_conta IN ('1.02.04', '1.07')) AS intangivel,
        max(vl) FILTER ({p} AND {g} AND cd_conta = '2.01') AS passivo_circulante,
        max(vl) FILTER ({p} AND {g} AND cd_conta = '2.01.02') AS fornecedores,
        max(vl) FILTER ({p} AND {g} AND cd_conta = '2.01.04') AS divida_cp,
        max(vl) FILTER ({p} AND {g} AND cd_conta = '2.02') AS passivo_nao_circulante,
        max(vl) FILTER ({p} AND {g} AND cd_conta = '2.02.01') AS divida_lp,
        max(vl) FILTER ({p} AND {lvl2} AND regexp_matches(ds_norm, '^patrimonio liquido( consolidado)?$')) AS patrimonio_liquido,
        max(vl) FILTER ({p} AND regexp_matches(ds_norm,
            '^(participacao dos acionistas nao controladores|patrimonio liquido atribuido aos nao controladores)')) AS minoritarios
    """


def build(con: duckdb.DuckDBPyConnection) -> None:
    log("fin: lendo contas reportadas")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE all_fin AS
        SELECT cd_cvm, doc, consol, stmt, dt_refer, dt_ini, dt_fim, cd_conta, ds_conta, vl, fixed,
               lower(strip_accents(ds_conta)) AS ds_norm
        FROM read_parquet(['{FIN_GLOB}/dfp_*.parquet', '{FIN_GLOB}/itr_*.parquet'])
    """)

    # Visão preferida por documento: consolidado se a companhia apresentou ativo consolidado.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE visao AS
        SELECT cd_cvm, doc, dt_refer,
               CASE WHEN bool_or(consol = 'con' AND vl <> 0) THEN 'con' ELSE 'ind' END AS consol
        FROM all_fin WHERE stmt = 'BPA' AND cd_conta = '1'
        GROUP BY ALL
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE modelo AS
        SELECT cd_cvm, doc, dt_refer, consol,
               any_value(CASE
                   WHEN ds_norm LIKE 'receitas d_ intermediacao financeira%' THEN 'banco'
                   WHEN ds_norm LIKE 'receitas das operacoes%'
                     OR ds_norm LIKE 'receitas das atividades segurador%' THEN 'seguradora'
                   ELSE 'geral' END) AS tpl
        FROM all_fin WHERE stmt = 'DRE' AND cd_conta = '3.01'
        GROUP BY ALL
    """)
    con.execute("""
        CREATE OR REPLACE TABLE fin_raw AS
        SELECT f.*, coalesce(m.tpl, 'geral') AS tpl
        FROM all_fin f
        JOIN visao v USING (cd_cvm, doc, dt_refer, consol)
        LEFT JOIN modelo m USING (cd_cvm, doc, dt_refer, consol)
    """)
    con.execute("DROP TABLE all_fin")

    log("fin: padronizando fluxos e estoques")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE fluxo AS
        SELECT cd_cvm, doc, dt_refer, consol, any_value(tpl) AS tpl, dt_ini, max(dt_fim) AS dt_fim,
               {_flow_sql()}
        FROM fin_raw
        WHERE stmt IN ('DRE', 'DFC', 'DVA') AND dt_ini IS NOT NULL
        GROUP BY cd_cvm, doc, dt_refer, consol, dt_ini
    """)
    con.execute("""
        ALTER TABLE fluxo ADD COLUMN da DOUBLE;
        UPDATE fluxo SET da = CASE WHEN tpl = 'geral' THEN coalesce(nullif(da_dva, 0), da_dfc) END;
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE estoque AS
        SELECT cd_cvm, doc, dt_refer, consol, any_value(tpl) AS tpl, {_stock_sql()}
        FROM fin_raw
        WHERE stmt IN ('BPA', 'BPP')
        GROUP BY cd_cvm, doc, dt_refer, consol
    """)

    flow_cols = ", ".join(f"f.{c}" for c in FLOW)
    stock_cols = ", ".join(f"s.{c}" for c in STOCK)

    # ------------------------------------------------------------------ anual
    con.execute(f"""
        CREATE OR REPLACE TABLE fin_anual AS
        SELECT s.cd_cvm, s.dt_refer AS dt_fim, f.dt_ini, s.consol, s.tpl,
               CAST(round(date_diff('day', f.dt_ini, s.dt_refer) / 30.44) AS INTEGER) AS meses,
               {flow_cols}, {stock_cols}
        FROM estoque s
        LEFT JOIN (
            -- o DFP tem um único período de fluxo; se houver mais de um, vale o mais longo
            SELECT * FROM fluxo WHERE doc = 'DFP'
            QUALIFY row_number() OVER (PARTITION BY cd_cvm, dt_refer ORDER BY dt_ini) = 1
        ) f USING (cd_cvm, doc, dt_refer, consol)
        WHERE s.doc = 'DFP'
    """)

    # ------------------------------------------------------------------ trimestral
    # Em cada ITR: o acumulado do exercício começa na menor data de início; o trimestre
    # isolado, na maior. No 1º trimestre as duas coincidem.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE itr_periodos AS
        SELECT *,
               min(dt_ini) OVER w AS ini_exercicio,
               max(dt_ini) OVER w AS ini_trimestre
        FROM fluxo WHERE doc = 'ITR'
        WINDOW w AS (PARTITION BY cd_cvm, dt_refer, consol)
    """)
    acum = ", ".join(f"a.{c} AS {c}_acum" for c in FLOW)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE itr_acum AS
        SELECT a.cd_cvm, a.dt_refer, a.consol, a.tpl, a.ini_exercicio,
               {", ".join(f"a.{c}" for c in FLOW)}
        FROM itr_periodos a WHERE a.dt_ini = a.ini_exercicio
    """)
    dre_only = [c for c in FLOW if c not in ("da", "fco", "fci", "fcf", "capex", "dividendos_pagos")]
    cash_like = [c for c in FLOW if c not in dre_only]
    # Trimestres 1 a 3
    q_dre = ", ".join(f"q.{c}" for c in dre_only)
    q_cash = ", ".join(f"a.{c} - coalesce(p.{c}, 0) AS {c}" for c in cash_like)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE tri_123 AS
        SELECT q.cd_cvm, q.dt_refer AS dt_fim, q.consol, q.tpl, q.ini_exercicio,
               {q_dre}, {q_cash}
        FROM itr_periodos q
        JOIN itr_acum a USING (cd_cvm, dt_refer, consol)
        LEFT JOIN itr_acum p
          ON p.cd_cvm = q.cd_cvm AND p.consol = q.consol AND p.ini_exercicio = q.ini_exercicio
         AND p.dt_refer = (
               SELECT max(x.dt_refer) FROM itr_acum x
               WHERE x.cd_cvm = q.cd_cvm AND x.consol = q.consol
                 AND x.ini_exercicio = q.ini_exercicio AND x.dt_refer < q.dt_refer)
        WHERE q.dt_ini = q.ini_trimestre
          -- sem o acumulado anterior não dá para isolar o fluxo de caixa do trimestre
          AND (q.ini_trimestre = q.ini_exercicio OR p.cd_cvm IS NOT NULL)
    """)
    # 4º trimestre = exercício − acumulado do último ITR do mesmo exercício (9 meses)
    q4 = ", ".join(f"y.{c} - a.{c} AS {c}" for c in FLOW)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE tri_4 AS
        SELECT y.cd_cvm, y.dt_fim, y.consol, y.tpl, y.dt_ini AS ini_exercicio, {q4}
        FROM fin_anual y
        JOIN itr_acum a
          ON a.cd_cvm = y.cd_cvm AND a.consol = y.consol AND a.ini_exercicio = y.dt_ini
         AND a.dt_refer = (
               SELECT max(x.dt_refer) FROM itr_acum x
               WHERE x.cd_cvm = y.cd_cvm AND x.consol = y.consol AND x.ini_exercicio = y.dt_ini)
        WHERE y.meses = 12
          AND date_diff('day', a.dt_refer, y.dt_fim) BETWEEN 80 AND 100
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE fin_tri AS
        WITH t AS (
            SELECT cd_cvm, dt_fim, consol, tpl, ini_exercicio, {", ".join(FLOW)} FROM tri_123
            UNION ALL
            SELECT cd_cvm, dt_fim, consol, tpl, ini_exercicio, {", ".join(FLOW)} FROM tri_4
        )
        SELECT t.*, {stock_cols}
        FROM t
        LEFT JOIN (
            SELECT * FROM estoque
            -- no fim do exercício existem DFP e, às vezes, ITR: o DFP é o auditado
            QUALIFY row_number() OVER (PARTITION BY cd_cvm, dt_refer, consol ORDER BY doc) = 1
        ) s ON s.cd_cvm = t.cd_cvm AND s.dt_refer = t.dt_fim AND s.consol = t.consol
        QUALIFY row_number() OVER (PARTITION BY t.cd_cvm, t.dt_fim ORDER BY t.consol) = 1
    """)

    # ------------------------------------------------------------------ LTM
    # Soma dos quatro trimestres mais recentes, se forem consecutivos; senão, o último exercício.
    ltm_sum = ", ".join(f"sum({c}) AS {c}" for c in FLOW)
    con.execute(f"""
        CREATE OR REPLACE TABLE fin_ltm AS
        WITH ranked AS (
            SELECT *, row_number() OVER (PARTITION BY cd_cvm ORDER BY dt_fim DESC) AS rn
            FROM fin_tri
        ),
        last4 AS (
            SELECT cd_cvm, max(dt_fim) AS dt_fim, min(dt_fim) AS primeiro, count(*) AS n,
                   any_value(consol ORDER BY dt_fim DESC) AS consol,
                   any_value(tpl ORDER BY dt_fim DESC) AS tpl,
                   count(DISTINCT consol) AS visoes,
                   {ltm_sum}
            FROM ranked WHERE rn <= 4 GROUP BY cd_cvm
        ),
        tri AS (
            SELECT l.cd_cvm, l.dt_fim, l.consol, l.tpl, 'LTM' AS base, {", ".join(f"l.{c}" for c in FLOW)}
            FROM last4 l
            WHERE l.n = 4 AND l.visoes = 1 AND date_diff('day', l.primeiro, l.dt_fim) BETWEEN 260 AND 285
        ),
        anual AS (
            SELECT cd_cvm, dt_fim, consol, tpl, 'Exercício' AS base, {", ".join(FLOW)}
            FROM fin_anual WHERE meses = 12
            QUALIFY row_number() OVER (PARTITION BY cd_cvm ORDER BY dt_fim DESC) = 1
        ),
        escolha AS (
            SELECT * FROM tri
            UNION ALL
            SELECT a.* FROM anual a
            WHERE NOT EXISTS (SELECT 1 FROM tri t WHERE t.cd_cvm = a.cd_cvm AND t.dt_fim >= a.dt_fim)
        ),
        balanco AS (
            SELECT cd_cvm, dt_refer, consol, {", ".join(STOCK)}
            FROM estoque
            QUALIFY row_number() OVER (PARTITION BY cd_cvm, dt_refer, consol ORDER BY doc) = 1
        )
        SELECT e.*, {", ".join(f"b.{c}" for c in STOCK)}
        FROM escolha e
        LEFT JOIN balanco b ON b.cd_cvm = e.cd_cvm AND b.dt_refer = e.dt_fim AND b.consol = e.consol
        QUALIFY row_number() OVER (PARTITION BY e.cd_cvm ORDER BY e.dt_fim DESC) = 1
    """)

    for table in ("fin_anual", "fin_tri", "fin_ltm"):
        _add_derived(con, table)
        n, cos = con.execute(f"SELECT count(*), count(DISTINCT cd_cvm) FROM {table}").fetchone()
        log(f"fin: {table} — {n:,} períodos, {cos:,} companhias")


def _add_derived(con: duckdb.DuckDBPyConnection, table: str) -> None:
    """Métricas derivadas, só onde fazem sentido para o modelo de contas."""
    con.execute(f"""
        ALTER TABLE {table} ADD COLUMN ebitda DOUBLE;
        ALTER TABLE {table} ADD COLUMN divida_bruta DOUBLE;
        ALTER TABLE {table} ADD COLUMN divida_liquida DOUBLE;
        UPDATE {table} SET
            ebitda = CASE WHEN tpl = 'geral' AND ebit IS NOT NULL THEN ebit + coalesce(da, 0) END,
            divida_bruta = CASE WHEN tpl = 'geral' THEN coalesce(divida_cp, 0) + coalesce(divida_lp, 0) END,
            divida_liquida = CASE WHEN tpl = 'geral'
                THEN coalesce(divida_cp, 0) + coalesce(divida_lp, 0) - coalesce(caixa, 0) - coalesce(aplicacoes, 0) END;
    """)
