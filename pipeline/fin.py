"""Padronização das demonstrações financeiras da CVM.

Entrada: ``warehouse/cvm/fin/*.parquet`` (contas como reportadas, R$ mil).
Saída (tabelas DuckDB):

- ``fin_raw``      contas como reportadas, só na visão preferida de cada documento
- ``fin_anual``    um registro por companhia e exercício (DFP)
- ``fin_tri``      um registro por companhia e trimestre isolado (ITR + 4º tri derivado)
- ``fin_ltm``      últimos doze meses de cada companhia
- ``fin_copias``   entregas que a base da CVM traz em mais de uma cópia (``pipeline/copias.py``)
- ``fin_copia``    contas em que as cópias divergem: os valores que vieram e o que ficou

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

from collections import defaultdict
from pathlib import Path

import duckdb

from . import config, copias, escala
from .fre import ultima_gravacao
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
        sum(vl ORDER BY vl) FILTER ({dre} AND {g} AND cd_conta IN ('3.04.03', '3.04.04', '3.04.05')) AS outras_op,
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
        max(vl) FILTER ({dre} AND {lvl3} AND ds_norm LIKE 'atribuido a%socios nao controladores%') AS lucro_minoritarios,
        abs(max(vl) FILTER ({dva} AND {lvl3} AND ds_norm LIKE 'depreciacao, amortizacao e exaustao%')) AS da_dva,
        sum(vl ORDER BY vl) FILTER ({dfc} AND cd_conta LIKE '6.01.01.%' AND vl > 0
            AND regexp_matches(ds_norm, '{_DA}') AND NOT regexp_matches(ds_norm, '{_NOT_DA}')) AS da_dfc,
        max(vl) FILTER ({dfc} AND cd_conta = '6.01') AS fco,
        max(vl) FILTER ({dfc} AND cd_conta = '6.02') AS fci,
        max(vl) FILTER ({dfc} AND cd_conta = '6.03') AS fcf,
        -sum(vl ORDER BY vl) FILTER ({dfc} AND {g} AND cd_conta LIKE '6.02.%' AND {lvl3} AND vl < 0
            AND regexp_matches(ds_norm, '{_CAPEX}') AND NOT regexp_matches(ds_norm, '{_NOT_CAPEX}')) AS capex,
        -sum(vl ORDER BY vl) FILTER ({dfc} AND cd_conta LIKE '6.03.%' AND {lvl3} AND vl < 0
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


def scale_fixes(con: duckdb.DuckDBPyConnection) -> int:
    """
    Tabela ``fin_escala``: uma linha por entrega, com a escala declarada (``unidade`` = em reais) e a correção
    (``expoente`` de mil; 0 = a declaração está certa). Ver ``pipeline/escala.py``. Devolve quantas entregas corrige.
    """
    con.execute("""CREATE OR REPLACE TABLE fin_escala (cd_cvm INTEGER, doc VARCHAR, dt_refer DATE, unidade BOOLEAN,
                   expoente INTEGER)""")
    if not list(Path(FIN_GLOB).glob("esc_*.parquet")):
        log("fin: sem a escala declarada das entregas (rode a carga da CVM); nenhuma correção de escala")
        return 0
    filings: dict[int, dict[tuple, dict]] = defaultdict(dict)
    for cd, doc, consol, dt, unit, ativo, ativo_ant, dt_ant in con.execute(f"""
        SELECT cd_cvm, doc, consol, dt_refer, escala LIKE 'UNI%', ativo, ativo_ant, dt_ant
        FROM read_parquet('{FIN_GLOB}/esc_*.parquet') ORDER BY cd_cvm, dt_refer, doc, consol
    """).fetchall():
        f = filings[cd].setdefault((doc, dt), {"unit": bool(unit), "cur": {}, "prev": {}, "dt_ant": None, "capital": None})
        if ativo:
            f["cur"][consol] = ativo
        if ativo_ant and dt_ant:
            f["prev"][consol] = ativo_ant
            f["dt_ant"] = dt_ant
    # Capital social realizado de cada entrega (como a carga o deixou) e o capital em reais do formulário de referência.
    for cd, doc, dt, capital in con.execute(f"""
        SELECT cd_cvm, doc, dt_refer, max(vl)
        FROM read_parquet(['{FIN_GLOB}/dfp_*.parquet', '{FIN_GLOB}/itr_*.parquet'])
        WHERE stmt = 'BPP' AND vl > 0 AND lower(strip_accents(ds_conta)) LIKE 'capital social realizado%'
        GROUP BY ALL
    """).fetchall():
        if (doc, dt) in filings.get(cd, {}):
            filings[cd][(doc, dt)]["capital"] = capital
    fre = Path(FIN_GLOB).parent / "fre_capital.parquet"
    capital_fre: dict[int, float] = {}
    if fre.exists():
        capital_fre = dict(con.execute(f"""
            WITH k AS (
                SELECT CNPJ_Companhia AS cnpj, TRY_CAST(Valor_Capital AS DOUBLE) AS valor,
                       dense_rank() OVER (PARTITION BY CNPJ_Companhia
                                          ORDER BY Data_Referencia DESC, TRY_CAST(Versao AS INTEGER) DESC) AS r
                FROM {ultima_gravacao(fre, "ID_Capital_Social")}
                WHERE Tipo_Capital IN ('Capital Integralizado', 'Capital Emitido', 'Capital Subscrito'))
            SELECT c.cd_cvm, median(k.valor)
            FROM k JOIN (SELECT DISTINCT cnpj, cd_cvm FROM '{Path(FIN_GLOB).parent / "cad.parquet"}') c USING (cnpj)
            WHERE k.r = 1 AND k.valor > 0 GROUP BY 1
        """).fetchall())
    rows = []
    for cd, items in filings.items():
        fixes = escala.fix([escala.Filing(doc, dt, f["unit"], f["cur"], f["prev"], f["dt_ant"], f["capital"])
                            for (doc, dt), f in items.items()], capital_fre.get(cd))
        rows += [(cd, doc, dt, f["unit"], fixes.get((doc, dt), 0)) for (doc, dt), f in items.items()]
    con.executemany("INSERT INTO fin_escala VALUES (?, ?, ?, ?, ?)", rows)
    return sum(1 for r in rows if r[4])


DEM = ("cd_cvm", "doc", "consol", "stmt", "dt_refer", "dt_ini", "dt_fim")   # uma demonstração de uma entrega

# A carga divide por mil tudo o que a entrega declara em reais. Duas correções na leitura: a entrega que declarou a
# escala errada volta ao lugar (fin_escala), e o lucro por ação, que é sempre em reais por ação, volta ao que veio.
ESCALA = """CASE WHEN {f}.stmt = 'DRE' AND {f}.cd_conta LIKE '3.99%' THEN (CASE WHEN {x}.unidade THEN 1000 ELSE 1 END)
                 ELSE power(1000, coalesce({x}.expoente, 0)) END"""


def _seguinte(con: duckdb.DuckDBPyConnection, comparativo: Path | str) -> dict[tuple, dict[str, tuple]]:
    """O que as entregas seguintes repetem como comparativo das demonstrações em cópias (tabela ``dem_copias``).

    Por demonstração e conta, ``(valor, descrição)`` da entrega seguinte mais próxima que traz a conta com um valor
    só: se ela própria veio em cópias que divergem naquela conta, vale a entrega depois dela. Na escala da entrega
    que traz o comparativo.
    """
    dem = ", ".join("d." + c for c in DEM)
    seguinte: dict[tuple, dict[str, tuple]] = defaultdict(dict)
    for *chave, conta, vl, ds_norm in con.execute(f"""
        WITH c AS (
            SELECT c.cd_cvm, c.doc, c.consol, c.stmt, c.dt_refer, c.dt_ini, c.dt_fim, c.cd_conta,
                   c.vl * {ESCALA.format(f="c", x="x")} AS vl, lower(strip_accents(c.ds_conta)) AS ds_norm
            FROM '{comparativo}' c LEFT JOIN fin_escala x USING (cd_cvm, doc, dt_refer)),
        clara AS (
            SELECT {dem}, c.doc AS doc_seguinte, c.dt_refer AS dt_seguinte, c.cd_conta, min(c.vl) AS vl, min(c.ds_norm) AS ds_norm
            FROM dem_copias d JOIN c ON c.cd_cvm = d.cd_cvm AND c.consol = d.consol AND c.stmt = d.stmt
                 AND c.dt_ini IS NOT DISTINCT FROM d.dt_ini AND c.dt_fim = d.dt_fim AND c.dt_refer > d.dt_refer
            GROUP BY {dem}, c.doc, c.dt_refer, c.cd_conta HAVING count(DISTINCT c.vl) = 1)
        SELECT {", ".join(DEM)}, cd_conta, vl, ds_norm FROM clara
        QUALIFY row_number() OVER (PARTITION BY {", ".join(DEM)}, cd_conta ORDER BY dt_seguinte, doc_seguinte) = 1
    """).fetchall():
        seguinte[tuple(chave)][conta] = (vl, ds_norm)
    return seguinte


def sem_copias(con: duckdb.DuckDBPyConnection, lidas: str, comparativo: Path | str | None = None) -> None:
    """``all_fin``: as contas de ``lidas`` com cada conta valendo uma vez (ver ``pipeline/copias.py``).

    A demonstração que veio em cópias é reconhecida pela conta que a abre (ativo total, passivo total, receita…),
    que aparece uma vez por cópia. Só essas demonstrações passam pela escolha; as outras seguem como vieram, e nelas
    um código repetido são duas linhas de verdade (descrições diferentes, e o total da conta de cima soma as duas).
    ``comparativo``: o Parquet com os comparativos das entregas seguintes (``cvm.load_comparatives``), se houver.
    """
    dem = ", ".join(DEM)
    mesma = " AND ".join(f"d.{c} IS NOT DISTINCT FROM f.{c}" for c in DEM)
    entrega = " AND ".join(f"d.{c} = f.{c}" for c in ("cd_cvm", "doc", "consol", "dt_refer"))
    raiz = ", ".join(f"'{c}'" for c in copias.RAIZ)
    con.execute(f"CREATE OR REPLACE TEMP TABLE all_fin AS {lidas}")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE dem_copias AS
        SELECT {dem}, count(*) AS copias FROM all_fin WHERE cd_conta IN ({raiz}) GROUP BY ALL HAVING count(*) > 1
    """)
    con.execute("""
        CREATE OR REPLACE TABLE fin_copia (
            cd_cvm INTEGER, doc VARCHAR, consol VARCHAR, stmt VARCHAR, dt_refer DATE, dt_ini DATE, dt_fim DATE,
            cd_conta VARCHAR, ds_conta VARCHAR, copias INTEGER, como VARCHAR, vl DOUBLE, candidatos DOUBLE[])
    """)
    con.execute(f"CREATE OR REPLACE TEMP TABLE linhas_copias AS SELECT f.*, d.copias FROM all_fin f JOIN dem_copias d ON {mesma}")
    grupos: dict[tuple, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    n_copias: dict[tuple, int] = {}
    for *chave, n, conta, ds, vl, fixa, ds_norm in con.execute(
            f"SELECT {dem}, copias, cd_conta, ds_conta, vl, fixed, ds_norm FROM linhas_copias").fetchall():
        grupos[tuple(chave)][conta].append((vl, ds, fixa, ds_norm))
        n_copias[tuple(chave)] = n
    # modelo do plano de contas de cada entrega (pela conta 3.01), para os subtotais de cada demonstração
    modelos = {tuple(k): copias.modelo(ds) for *k, ds in con.execute(f"""
        SELECT f.cd_cvm, f.doc, f.consol, f.dt_refer, list(DISTINCT f.ds_norm) FROM all_fin f
        WHERE f.stmt = 'DRE' AND f.cd_conta = '3.01' AND EXISTS (SELECT 1 FROM dem_copias d WHERE {entrega})
        GROUP BY ALL
    """).fetchall()}
    con.execute(f"DELETE FROM all_fin f WHERE EXISTS (SELECT 1 FROM dem_copias d WHERE {mesma})")

    seguinte = _seguinte(con, comparativo) if comparativo and Path(comparativo).exists() and grupos else {}

    def escolhe(chave: tuple, outra: dict | None = None) -> dict:
        contas = grupos[chave]
        # comparativo igual a zero só vale de evidência se a linha é a mesma: conta fixa do plano, ou mesma descrição
        vale = {c: v for c, (v, ds) in seguinte.get(chave, {}).items()
                if c in contas and (v != 0 or any(l[2] for l in contas[c]) or ds in {l[3] for l in contas[c]})}
        return copias.resolve(chave[3], n_copias[chave], {c: [l[0] for l in linhas] for c, linhas in contas.items()},
                              tpl=modelos.get((chave[0], chave[1], chave[2], chave[4]), "geral"),
                              comparativo=vale, outra=outra)

    ordem = sorted(grupos, key=lambda k: tuple((v is not None, v) for v in k))
    escolhas = {chave: escolhe(chave) for chave in ordem}

    # Contas que duas demonstrações da mesma entrega repetem (copias.PAR): onde uma está confirmada e a outra não,
    # a confirmada entra como evidência. A demonstração par pode ter vindo uma vez só: aí o valor está em all_fin.
    def conta_par(chave: tuple) -> str | None:
        return copias.ancora(chave[3], {c: min((l[3] or "") for l in linhas) for c, linhas in grupos[chave].items()})

    firme: dict[tuple, float] = {}
    for chave in ordem:
        a = conta_par(chave)
        if a and escolhas[chave][a].como in copias.CONFIRMADA and escolhas[chave][a].valor:
            firme[chave] = escolhas[chave][a].valor
    simples: dict[tuple, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for *chave, conta, ds_norm, vl in con.execute(f"""
        SELECT {", ".join("f." + c for c in DEM)}, f.cd_conta, f.ds_norm, f.vl FROM all_fin f
        WHERE ((f.stmt = 'BPA' AND f.cd_conta = '1') OR (f.stmt = 'BPP' AND f.cd_conta = '2')
               OR (f.stmt = 'DRE' AND length(f.cd_conta) = 4) OR (f.stmt = 'DVA' AND length(f.cd_conta) = 7))
          AND EXISTS (SELECT 1 FROM dem_copias d WHERE {entrega})
    """).fetchall():
        simples[tuple(chave)][conta].append((ds_norm or "", vl))
    for chave, contas in simples.items():
        a = copias.ancora(chave[3], {c: linhas[0][0] for c, linhas in contas.items()})
        if a and len(contas[a]) == 1 and contas[a][0][1]:
            firme[chave] = contas[a][0][1]
    for chave in ordem:
        a, par = conta_par(chave), copias.PAR.get(chave[3])
        outra = (*chave[:3], par, *chave[4:])
        if a and outra in firme and escolhas[chave][a].como not in copias.CONFIRMADA:
            escolhas[chave] = escolhe(chave, {a: firme[outra]})

    divergentes = []
    for chave in ordem:
        for conta in sorted(grupos[chave]):
            e, linhas = escolhas[chave][conta], grupos[chave][conta]
            if e.como != "iguais":
                # a descrição acompanha o valor que ficou; se a conta saiu, a primeira em ordem alfabética
                ds = min((l[1] or "") for l in linhas if e.valor is None or l[0] == e.valor)
                divergentes.append((*chave, conta, ds, n_copias[chave], e.como, e.valor, list(e.candidatos)))
    if divergentes:
        con.executemany("INSERT INTO fin_copia VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", divergentes)
    # De volta a all_fin, uma linha por conta: o valor igual em todas as cópias, ou o escolhido (fin_copia);
    # a conta que saiu (valor nulo em fin_copia) não volta.
    mesma_conta = " AND ".join(f"k.{c} IS NOT DISTINCT FROM l.{c}" for c in (*DEM, "cd_conta"))
    con.execute(f"""
        INSERT INTO all_fin ({dem}, cd_conta, ds_conta, vl, fixed, ds_norm)
        SELECT {dem}, cd_conta, ds_conta, vl, fixed, lower(strip_accents(ds_conta)) FROM (
            SELECT {", ".join("l." + c for c in DEM)}, l.cd_conta,
                   min(coalesce(l.ds_conta, '')) FILTER (WHERE k.como IS NULL OR l.vl = k.vl) AS ds_conta,
                   coalesce(max(k.vl), min(l.vl)) AS vl, bool_or(l.fixed) AS fixed
            FROM linhas_copias l LEFT JOIN fin_copia k ON {mesma_conta}
            WHERE k.como IS NULL OR k.vl IS NOT NULL
            GROUP BY {", ".join("l." + c for c in DEM)}, l.cd_conta)
    """)
    con.execute("""
        CREATE OR REPLACE TABLE fin_copias AS
        SELECT cd_cvm, doc, dt_refer, consol, max(copias) AS copias, count(*) AS demonstracoes
        FROM dem_copias GROUP BY ALL
    """)
    n = con.execute("SELECT count(DISTINCT (cd_cvm, doc, dt_refer)) FROM fin_copias").fetchone()[0]
    por = dict(con.execute("SELECT como, count(*) FROM fin_copia GROUP BY 1").fetchall())
    log(f"fin: {n:,} entregas vieram em cópias; {sum(por.values()):,} contas com valores diferentes entre as cópias"
        + "".join(f", {por[k]:,} {texto}" for k, texto in copias.COMO.items() if por.get(k)))


def build(con: duckdb.DuckDBPyConnection) -> None:
    fixed = scale_fixes(con)
    log(f"fin: lendo contas reportadas ({fixed} entregas com a escala corrigida)")
    sem_copias(con, f"""
        SELECT f.cd_cvm, f.doc, f.consol, f.stmt, f.dt_refer, f.dt_ini, f.dt_fim, f.cd_conta, f.ds_conta,
               f.vl * {ESCALA.format(f="f", x="x")} AS vl, f.fixed, lower(strip_accents(f.ds_conta)) AS ds_norm
        FROM read_parquet(['{FIN_GLOB}/dfp_*.parquet', '{FIN_GLOB}/itr_*.parquet']) f
        LEFT JOIN fin_escala x USING (cd_cvm, doc, dt_refer)
    """, Path(FIN_GLOB) / "comparativo.parquet")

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
               CASE WHEN bool_or(ds_norm LIKE 'receitas d_ intermediacao financeira%') THEN 'banco'
                    WHEN bool_or(ds_norm LIKE 'receitas das operacoes%'
                                 OR ds_norm LIKE 'receitas das atividades segurador%') THEN 'seguradora'
                    ELSE 'geral' END AS tpl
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
        SELECT cd_cvm, doc, dt_refer, consol, min(tpl) AS tpl, dt_ini, max(dt_fim) AS dt_fim,
               {_flow_sql()}
        FROM fin_raw
        WHERE stmt IN ('DRE', 'DFC', 'DVA') AND dt_ini IS NOT NULL
        GROUP BY cd_cvm, doc, dt_refer, consol, dt_ini
    """)
    con.execute("""
        ALTER TABLE fluxo ADD COLUMN da DOUBLE;
        UPDATE fluxo SET da = CASE WHEN tpl = 'geral' THEN coalesce(nullif(da_dva, 0), da_dfc) END;
    """)
    # A linha "atribuído aos sócios da controladora" existe em toda DRE consolidada, mas desde 2021 muita companhia
    # a entrega zerada. Zero ali, com lucro diferente de zero e nada atribuído aos não controladores, é "não
    # informado", e não "lucro zero": some da conta em vez de entrar como zero nas somas.
    con.execute("""
        UPDATE fluxo SET lucro_controlador = NULL
        WHERE coalesce(lucro_controlador, 0) = 0 AND coalesce(lucro_minoritarios, 0) = 0
          AND abs(coalesce(lucro_liquido, 0)) > 1
    """)
    # Início do exercício declarado errado no DFP (01/12 em vez de 01/01, ou a data de constituição repetida todo ano):
    # o exercício começa no dia seguinte ao fim do anterior, e nunca cobre menos dias que os nove meses do próprio
    # ITR. As duas regras só alongam o período, até doze meses; exercícios curtos de verdade (primeiro ano, mudança
    # de data de encerramento) não têm DFP um ano antes nem ITR mais longo, e ficam como estão.
    con.execute("""
        CREATE OR REPLACE TABLE fin_periodo AS
        WITH dfp AS (
            SELECT cd_cvm, dt_refer, min(dt_ini) AS dt_ini FROM fluxo WHERE doc = 'DFP' GROUP BY ALL),
        itr AS (
            SELECT cd_cvm, dt_refer, min(dt_ini) AS dt_ini FROM fluxo WHERE doc = 'ITR' GROUP BY ALL),
        cand AS (
            SELECT d.cd_cvm, d.dt_refer, d.dt_ini AS declarado,
                   (SELECT max(p.dt_refer) + INTERVAL 1 DAY FROM dfp p
                    WHERE p.cd_cvm = d.cd_cvm AND date_diff('day', p.dt_refer, d.dt_refer) BETWEEN 360 AND 370) AS pelo_anterior,
                   (SELECT min(i.dt_ini) FROM itr i
                    WHERE i.cd_cvm = d.cd_cvm AND date_diff('day', i.dt_refer, d.dt_refer) BETWEEN 80 AND 100
                      AND date_diff('day', i.dt_ini, i.dt_refer) > date_diff('day', d.dt_ini, d.dt_refer)) AS pelo_itr
            FROM dfp d)
        SELECT cd_cvm, dt_refer, declarado, CAST(coalesce(pelo_anterior, pelo_itr) AS DATE) AS dt_ini,
               CASE WHEN pelo_anterior IS NOT NULL THEN 'anterior' ELSE 'itr' END AS regra
        FROM cand
        -- diferença de poucos dias é calendário (29 de fevereiro, exercício de 52 semanas), não erro
        WHERE date_diff('day', CAST(coalesce(pelo_anterior, pelo_itr) AS DATE), declarado) > 7
          AND date_diff('day', CAST(coalesce(pelo_anterior, pelo_itr) AS DATE), dt_refer) BETWEEN 300 AND 372
    """)
    con.execute("""
        UPDATE fluxo AS f SET dt_ini = p.dt_ini
        FROM fin_periodo p
        WHERE f.doc = 'DFP' AND f.cd_cvm = p.cd_cvm AND f.dt_refer = p.dt_refer AND f.dt_ini = p.declarado
    """)
    n_periodo = con.execute("SELECT count(*) FROM fin_periodo").fetchone()[0]
    if n_periodo:
        log(f"fin: {n_periodo:,} DFP com o início do exercício corrigido")
    # Entregas que podem ser somadas a uma vizinha de outra visão (individual × consolidado) sem trocar de empresa:
    # "estreia" = consolidada cujo comparativo consolidado do exercício anterior vem vazio (ou igual ao individual),
    # quando a DFP daquele exercício era só individual: a companhia não tinha o que consolidar antes;
    # "neutra"  = consolidado e individual com o mesmo ativo total: as controladas não pesam, tanto faz a visão.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE passagem AS
        WITH e AS (
            SELECT cd_cvm, doc, dt_refer,
                   max(ativo) FILTER (consol = 'con') AS con, max(ativo) FILTER (consol = 'ind') AS ind,
                   max(ativo_ant) FILTER (consol = 'con') AS con_ant, max(dt_ant) AS dt_ant
            FROM read_parquet('{FIN_GLOB}/esc_*.parquet') GROUP BY ALL)
        SELECT b.cd_cvm, b.doc, b.dt_refer,
               coalesce(b.con > 0 AND coalesce(a.con, 0) = 0
                        AND (coalesce(b.con_ant, 0) = 0
                             OR (a.ind > 0 AND abs(log10(b.con_ant / a.ind) - 3 * round(log10(b.con_ant / a.ind) / 3))
                                               <= log10(1.01))), false) AS estreia,
               coalesce(b.con > 0 AND b.ind > 0 AND abs(b.con - b.ind) <= 0.005 * b.con, false) AS neutra
        FROM e b LEFT JOIN e a ON a.cd_cvm = b.cd_cvm AND a.doc = 'DFP' AND a.dt_refer = b.dt_ant
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE estoque AS
        SELECT cd_cvm, doc, dt_refer, consol, min(tpl) AS tpl, {_stock_sql()}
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
        SELECT f.*, coalesce(g.estreia, false) AS estreia, coalesce(g.neutra, false) AS neutra,
               min(f.dt_ini) OVER w AS ini_exercicio,
               max(f.dt_ini) OVER w AS ini_trimestre
        FROM fluxo f LEFT JOIN passagem g USING (cd_cvm, doc, dt_refer)
        WHERE f.doc = 'ITR'
        WINDOW w AS (PARTITION BY f.cd_cvm, f.dt_refer, f.consol)
    """)
    acum = ", ".join(f"a.{c} AS {c}_acum" for c in FLOW)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE itr_acum AS
        SELECT a.cd_cvm, a.dt_refer, a.consol, a.tpl, a.ini_exercicio, a.neutra,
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
               q.estreia OR q.neutra AS passa, q.neutra,
               {q_dre}, {q_cash}
        FROM itr_periodos q
        JOIN itr_acum a USING (cd_cvm, dt_refer, consol)
        LEFT JOIN itr_acum p
          ON p.cd_cvm = q.cd_cvm AND p.ini_exercicio = q.ini_exercicio
         AND p.dt_refer = (
               SELECT max(x.dt_refer) FROM itr_acum x
               WHERE x.cd_cvm = q.cd_cvm AND x.ini_exercicio = q.ini_exercicio AND x.dt_refer < q.dt_refer)
         AND (p.consol = q.consol OR q.estreia OR q.neutra OR p.neutra)
        WHERE q.dt_ini = q.ini_trimestre
          -- sem o acumulado anterior não dá para isolar o fluxo de caixa do trimestre
          AND (q.ini_trimestre = q.ini_exercicio OR p.cd_cvm IS NOT NULL)
    """)
    # 4º trimestre = exercício − acumulado do último ITR do mesmo exercício (9 meses)
    q4 = ", ".join(f"y.{c} - a.{c} AS {c}" for c in FLOW)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE tri_4 AS
        SELECT y.cd_cvm, y.dt_fim, y.consol, y.tpl, y.dt_ini AS ini_exercicio,
               coalesce(g.estreia OR g.neutra, false) AS passa, coalesce(g.neutra, false) AS neutra, {q4}
        FROM fin_anual y
        JOIN itr_acum a
          ON a.cd_cvm = y.cd_cvm AND a.ini_exercicio = y.dt_ini
         AND a.dt_refer = (
               SELECT max(x.dt_refer) FROM itr_acum x
               WHERE x.cd_cvm = y.cd_cvm AND x.ini_exercicio = y.dt_ini)
        LEFT JOIN passagem g ON g.cd_cvm = y.cd_cvm AND g.doc = 'DFP' AND g.dt_refer = y.dt_fim
        WHERE y.meses = 12
          AND date_diff('day', a.dt_refer, y.dt_fim) BETWEEN 80 AND 100
          AND (a.consol = y.consol OR coalesce(g.estreia OR g.neutra, false) OR a.neutra)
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
    # O lucro dos controladores só entra se os quatro trimestres o informam (no individual, é o próprio lucro).
    parent = "coalesce(lucro_controlador, CASE WHEN consol = 'ind' THEN lucro_liquido END)"
    ltm_sum = ", ".join(
        f"CASE WHEN count({parent}) = count(*) THEN sum({parent} ORDER BY dt_fim) END AS {c}" if c == "lucro_controlador"
        else f"sum({c} ORDER BY dt_fim) AS {c}" for c in FLOW)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE tri_flag AS
        SELECT cd_cvm, dt_fim, bool_or(passa) AS passa, bool_or(neutra) AS neutra
        FROM (SELECT cd_cvm, dt_fim, passa, neutra FROM tri_123
              UNION ALL SELECT cd_cvm, dt_fim, passa, neutra FROM tri_4)
        GROUP BY ALL
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE fin_ltm AS
        WITH ranked AS (
            -- do mais recente para trás: "lead" é o trimestre anterior no tempo
            SELECT t.*, row_number() OVER w AS rn, lead(t.consol) OVER w AS consol_ant,
                   coalesce(g.passa, false) AS passa, coalesce(lead(g.neutra) OVER w, false) AS neutra_ant
            FROM fin_tri t LEFT JOIN tri_flag g USING (cd_cvm, dt_fim)
            WINDOW w AS (PARTITION BY t.cd_cvm ORDER BY t.dt_fim DESC)
        ),
        last4 AS (
            SELECT cd_cvm, max(dt_fim) AS dt_fim, min(dt_fim) AS primeiro, count(*) AS n,
                   any_value(consol ORDER BY dt_fim DESC) AS consol,
                   any_value(tpl ORDER BY dt_fim DESC) AS tpl,
                   count(DISTINCT consol) AS visoes,
                   -- trimestres de visões diferentes só se somam quando a passagem entre eles é válida
                   bool_and(rn = 4 OR consol_ant IS NULL OR consol = consol_ant OR passa OR neutra_ant) AS troca_ok,
                   {ltm_sum}
            FROM ranked WHERE rn <= 4 GROUP BY cd_cvm
        ),
        tri AS (
            SELECT l.cd_cvm, l.dt_fim, l.consol, l.tpl, 'LTM' AS base, l.visoes, {", ".join(f"l.{c}" for c in FLOW)}
            FROM last4 l
            WHERE l.n = 4 AND (l.visoes = 1 OR l.troca_ok) AND date_diff('day', l.primeiro, l.dt_fim) BETWEEN 260 AND 285
        ),
        anual AS (
            SELECT cd_cvm, dt_fim, consol, tpl, 'Exercício' AS base, 1 AS visoes, {", ".join(FLOW)}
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
