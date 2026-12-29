"""Cadastro mestre de companhias registradas na CVM e suas tabelas de detalhe.

Saída (tabelas DuckDB):

- ``empresa``            uma linha por companhia: cadastro + último retrato financeiro
- ``empresa_acionista``  posição acionária do último formulário de referência
- ``empresa_admin``      conselho, diretoria e conselho fiscal
- ``empresa_participacao`` controladas e coligadas declaradas no FRE
"""
from __future__ import annotations

import re

import duckdb

from . import config
from .util import log, norm_name

W = config.WAREHOUSE / "cvm"

# O cadastro da CVM distingue a operadora da holding do mesmo setor
# ("Emp. Adm. Part. - Energia Elétrica"). Para análise setorial as duas contam
# como o mesmo setor; a condição de holding vira um atributo à parte.
SETOR_ALIAS = {
    "Const. Civil, Mat. Const. e Decoração": "Construção Civil, Mat. Constr. e Decoração",
    "Máqs., Equip., Veíc. e Peças": "Máquinas, Equipamentos, Veículos e Peças",
    "Serviços médicos": "Serviços Médicos",
    "Sem Setor Principal": "Holdings Diversificadas",
    "Bolsas de Valores/Mercadorias e Futuros": "Bolsas de Valores/Mercadorias e Futuros",
}


def setor_normalizado(setor_cvm: str | None) -> tuple[str, bool]:
    """Devolve (setor para análise, é holding?)."""
    if not setor_cvm:
        return "Não classificado", False
    s = setor_cvm.strip()
    holding = False
    for prefix in ("Emp. Adm. Part. - ", "Emp. Adm. Part.-", "Emp. Adm. Part. "):
        if s.startswith(prefix):
            s, holding = s[len(prefix):].strip(), True
            break
    if s in ("Emp. Adm. Participações", "Emp. Adm. Part."):
        return "Holdings Diversificadas", True
    return SETOR_ALIAS.get(s, s), holding


_STATUS_TAIL = re.compile(r"\s*[-–]\s*EM (RECUPERA[CÇ][AÃ]O JUDICIAL|LIQUIDA[CÇ][AÃ]O)\b.*$", re.I)
_SA_TAIL = re.compile(r"[\s,.\-–]*\b(S\s?[./]\s?A\.?|SA)$", re.I)
MAX_NAME = 30


def display_name(razao: str | None, comercial: str | None) -> str:
    """Nome curto para listas: a razão social sem o sufixo societário quando cabe; senão o nome comercial.

    O nome comercial do cadastro costuma estar desatualizado (o Banco BTG Pactual ainda aparece como
    "Banco UBS Pactual"), então a razão social, que acompanha as alterações estatutárias, tem prioridade.
    """
    def clean(text: str | None) -> str:
        text = re.sub(r"\s+", " ", text or "").strip()
        text = _STATUS_TAIL.sub("", text)
        return _SA_TAIL.sub("", text).strip(" ,.-–")

    r, c = clean(razao), clean(comercial)
    if r and len(r) <= MAX_NAME:
        return r
    return c or r or (razao or "").strip()


def build(con: duckdb.DuckDBPyConnection) -> None:
    # Normalizações feitas em Python viram tabelas de apoio (sem UDF, que exigiria numpy).
    setores = [r[0] for r in con.execute(f"SELECT DISTINCT setor_cvm FROM '{W}/cad.parquet'").fetchall()]
    con.execute("CREATE OR REPLACE TEMP TABLE setor_map (setor_cvm VARCHAR, setor VARCHAR, holding BOOLEAN)")
    con.executemany("INSERT INTO setor_map VALUES (?, ?, ?)", [(s, *setor_normalizado(s)) for s in setores])
    nomes = con.execute(f"SELECT DISTINCT razao_social, nome_comercial FROM '{W}/cad.parquet'").fetchall()
    con.execute("CREATE OR REPLACE TEMP TABLE nome_map (razao_social VARCHAR, nome_comercial VARCHAR, nome_norm VARCHAR, nome VARCHAR)")
    con.executemany("INSERT INTO nome_map VALUES (?, ?, ?, ?)",
                    [(r, c, norm_name(r), display_name(r, c)) for r, c in nomes])

    # ------------------------------------------------------------------ FCA mais recente
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE fca_doc AS
        SELECT TRY_CAST(Codigo_CVM AS INTEGER) AS cd_cvm, ID_Documento AS id_doc,
               nullif(trim(Descricao_Atividade), '') AS atividade,
               nullif(trim(Pagina_Web), '') AS site,
               nullif(trim(Especie_Controle_Acionario), '') AS controle_fca,
               TRY_CAST(Mes_Encerramento_Exercicio_Social AS INTEGER) AS mes_exercicio,
               nullif(trim(Pais_Origem), '') AS pais_origem
        FROM '{W}/fca_geral.parquet'
        QUALIFY row_number() OVER (
            PARTITION BY Codigo_CVM ORDER BY Data_Referencia DESC, TRY_CAST(Versao AS INTEGER) DESC) = 1
    """)
    # Códigos de negociação vêm do estágio ``mercado`` (FCA conferido com as carteiras de fundos).
    if not con.execute("""SELECT count(*) FROM information_schema.columns
                          WHERE table_name = 'empresa_ticker' AND column_name = 'fundos'""").fetchone()[0]:
        from . import mercado
        mercado.build(con)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE dri AS
        SELECT d.cd_cvm, any_value(trim(r.Responsavel)) AS dri_nome, any_value(nullif(trim(r.Email), '')) AS dri_email
        FROM '{W}/fca_dri.parquet' r JOIN fca_doc d ON d.id_doc = r.ID_Documento
        WHERE r.Tipo_Responsavel ILIKE '%Rela%Investidores%'
        GROUP BY d.cd_cvm
    """)

    # ------------------------------------------------------------------ FRE mais recente
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE fre_doc AS
        SELECT TRY_CAST(CD_CVM AS INTEGER) AS cd_cvm, ID_DOC AS id_doc,
               TRY_CAST(DT_REFER AS DATE) AS dt_refer, TRY_CAST(DT_RECEB AS DATE) AS dt_receb, LINK_DOC AS link
        FROM '{W}/fre_idx.parquet'
        QUALIFY row_number() OVER (
            PARTITION BY CD_CVM ORDER BY DT_REFER DESC, TRY_CAST(VERSAO AS INTEGER) DESC) = 1
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE empresa_acionista AS
        SELECT d.cd_cvm,
               a.ID_Acionista AS id,
               nullif(a.ID_Acionista_Relacionado, '') AS id_pai,
               trim(a.Acionista) AS nome,
               nullif(a.Tipo_Pessoa_Acionista, '') AS tipo_pessoa,
               -- CPF de pessoa física não é exportado: só CNPJ identifica o acionista
               CASE WHEN a.Tipo_Pessoa_Acionista = 'PJ' THEN nullif(trim(a.CPF_CNPJ_Acionista), '') END AS cnpj,
               TRY_CAST(a.Percentual_Acao_Ordinaria_Circulacao AS DOUBLE) AS pct_on,
               TRY_CAST(a.Percentual_Acao_Preferencial_Circulacao AS DOUBLE) AS pct_pn,
               TRY_CAST(a.Percentual_Total_Acoes_Circulacao AS DOUBLE) AS pct_total,
               TRY_CAST(a.Quantidade_Total_Acoes_Circulacao AS DOUBLE) AS qtd_total,
               nullif(trim(a.Nacionalidade), '') AS nacionalidade,
               a.Acionista_Controlador = 'S' AS controlador,
               a.Participante_Acordo_Acionistas = 'S' AS acordo,
               TRY_CAST(a.Data_Ultima_Alteracao AS DATE) AS dt_alteracao
        FROM '{W}/fre_acionistas.parquet' a
        JOIN fre_doc d ON d.id_doc = a.ID_Documento
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE empresa_admin AS
        SELECT d.cd_cvm,
               trim(m.Nome) AS nome,
               trim(m.Orgao_Administracao) AS orgao,
               trim(regexp_replace(m.Cargo_Eletivo_Ocupado, '^[0-9]+ - ', '')) AS cargo,
               nullif(trim(m.Complemento_Cargo_Eletivo_Ocupado), '') AS complemento,
               nullif(trim(m.Outro_Cargo_Funcao), '') AS outro_cargo,
               nullif(trim(m.Profissao), '') AS profissao,
               TRY_CAST(m.Data_Eleicao AS DATE) AS dt_eleicao,
               nullif(trim(m.Prazo_Mandato), '') AS mandato,
               m.Eleito_Controlador = 'S' AS eleito_controlador
        FROM '{W}/fre_administradores.parquet' m
        JOIN fre_doc d ON d.id_doc = m.ID_Documento
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE empresa_participacao AS
        SELECT d.cd_cvm,
               trim(p.Razao_Social) AS nome,
               nullif(regexp_replace(p.CNPJ, '\\D', '', 'g'), '') AS cnpj,
               nullif(trim(p.Tipo_Sociedade), '') AS tipo,
               nullif(trim(p.Descricao_Atividades), '') AS atividade,
               nullif(trim(p.Pais_Sede), '') AS pais,
               nullif(trim(p.UF_Sede), '') AS uf,
               TRY_CAST(p.Participacao_Emissor AS DOUBLE) AS pct,
               TRY_CAST(p.Valor_Contabil AS DOUBLE) AS valor_contabil,
               TRY_CAST(nullif(p.Codigo_CVM, '') AS INTEGER) AS cd_cvm_investida
        FROM '{W}/fre_participacoes.parquet' p
        JOIN fre_doc d ON d.id_doc = p.ID_Documento
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE empregados AS
        SELECT d.cd_cvm,
               sum(coalesce(TRY_CAST(e.Quantidade_Norte AS DOUBLE), 0) + coalesce(TRY_CAST(e.Quantidade_Nordeste AS DOUBLE), 0)
                 + coalesce(TRY_CAST(e.Quantidade_Centro_Oeste AS DOUBLE), 0) + coalesce(TRY_CAST(e.Quantidade_Sudeste AS DOUBLE), 0)
                 + coalesce(TRY_CAST(e.Quantidade_Sul AS DOUBLE), 0) + coalesce(TRY_CAST(e.Quantidade_Exterior AS DOUBLE), 0)) AS empregados
        FROM '{W}/fre_empregados.parquet' e JOIN fre_doc d ON d.id_doc = e.ID_Documento
        GROUP BY d.cd_cvm
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE free_float AS
        SELECT d.cd_cvm, TRY_CAST(f.Percentual_Total_Acoes_Circulacao AS DOUBLE) AS free_float,
               TRY_CAST(f.Quantidade_Acionistas_PF AS DOUBLE) AS acionistas_pf,
               TRY_CAST(f.Quantidade_Acionistas_PJ AS DOUBLE) AS acionistas_pj,
               TRY_CAST(f.Quantidade_Acionistas_Investidores_Institucionais AS DOUBLE) AS acionistas_inst
        FROM '{W}/fre_free_float.parquet' f JOIN fre_doc d ON d.id_doc = f.ID_Documento
        QUALIFY row_number() OVER (PARTITION BY d.cd_cvm ORDER BY 1) = 1
    """)

    # ------------------------------------------------------------------ ações em circulação
    # Quantidade de ações: o formulário de referência traz a contagem exata, em unidades, e é reapresentado
    # a cada alteração do capital. A "composição do capital" das DFP/ITR vem em unidades ou em milhares
    # conforme a companhia, sem coluna que diga qual — serve só para as ações em tesouraria, depois de
    # descoberta a escala pela comparação com o total do formulário de referência.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE acoes AS
        WITH fre AS (
            SELECT k.CNPJ_Companhia AS cnpj,
                   TRY_CAST(k.Quantidade_Acoes_Ordinarias AS DOUBLE) AS on_total,
                   TRY_CAST(k.Quantidade_Acoes_Preferenciais AS DOUBLE) AS pn_total,
                   TRY_CAST(k.Quantidade_Total_Acoes AS DOUBLE) AS total,
                   coalesce(TRY_CAST(i.DT_RECEB AS DATE), TRY_CAST(k.Data_Autorizacao_Aprovacao AS DATE)) AS dt
            FROM '{W}/fre_capital.parquet' k LEFT JOIN '{W}/fre_idx.parquet' i ON i.ID_DOC = k.ID_Documento
            WHERE k.Tipo_Capital <> 'Capital Autorizado' AND TRY_CAST(k.Quantidade_Total_Acoes AS DOUBLE) > 0
            QUALIFY row_number() OVER (
                PARTITION BY k.CNPJ_Companhia
                ORDER BY k.Data_Referencia DESC, TRY_CAST(k.Versao AS INTEGER) DESC,
                         CASE k.Tipo_Capital WHEN 'Capital Integralizado' THEN 0 WHEN 'Capital Subscrito' THEN 1 ELSE 2 END,
                         TRY_CAST(k.Data_Autorizacao_Aprovacao AS DATE) DESC NULLS LAST) = 1
        ),
        dem AS (
            SELECT cnpj, total, treasury FROM read_parquet('{W}/fin/cap_*.parquet')
            WHERE total > 0
            QUALIFY row_number() OVER (PARTITION BY cnpj ORDER BY dt_refer DESC, versao DESC) = 1
        )
        SELECT c.cd_cvm, f.dt AS dt_acoes, f.on_total, f.pn_total, f.total,
               CASE WHEN f.total / d.total BETWEEN 0.3 AND 3 THEN d.treasury
                    WHEN f.total / d.total BETWEEN 300 AND 3000 THEN d.treasury * 1000 END AS treasury
        FROM fre f JOIN '{W}/cad.parquet' c ON c.cnpj = f.cnpj LEFT JOIN dem d ON d.cnpj = f.cnpj
        QUALIFY row_number() OVER (PARTITION BY c.cd_cvm ORDER BY f.dt DESC NULLS LAST) = 1
    """)

    # ------------------------------------------------------------------ crescimento
    # Receita e EBITDA do último exercício completo, do anterior e de três anos antes.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE hist AS
        WITH a AS (
            SELECT cd_cvm, dt_fim, receita, ebitda, lucro_liquido,
                   row_number() OVER (PARTITION BY cd_cvm ORDER BY dt_fim DESC) AS rn
            FROM fin_anual WHERE meses = 12
        )
        SELECT cd_cvm,
               max(dt_fim) FILTER (rn = 1) AS dt_ult_exercicio,
               max(receita) FILTER (rn = 1) AS receita_0,
               max(receita) FILTER (rn = 2) AS receita_1,
               max(receita) FILTER (rn = 4) AS receita_3,
               max(ebitda) FILTER (rn = 1) AS ebitda_0,
               max(ebitda) FILTER (rn = 2) AS ebitda_1,
               count(*) AS exercicios,
               min(dt_fim) AS dt_primeiro_exercicio
        FROM a GROUP BY cd_cvm
    """)

    # LTM anterior (trimestres 5 a 8, do mais recente para trás) para medir crescimento recente.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE ltm_ant AS
        WITH r AS (
            SELECT cd_cvm, dt_fim, receita, ebitda, lucro_liquido,
                   row_number() OVER (PARTITION BY cd_cvm ORDER BY dt_fim DESC) AS rn
            FROM fin_tri
        )
        SELECT cd_cvm, sum(receita) AS receita_ltm_ant, sum(ebitda) AS ebitda_ltm_ant,
               sum(lucro_liquido) AS lucro_ltm_ant
        FROM r WHERE rn BETWEEN 5 AND 8
        GROUP BY cd_cvm
        HAVING count(*) = 4 AND date_diff('day', min(dt_fim), max(dt_fim)) BETWEEN 260 AND 285
    """)

    con.execute(f"""
        CREATE OR REPLACE TABLE empresa AS
        SELECT c.cd_cvm, c.cnpj, c.razao_social,
               nm.nome AS nome, nullif(c.nome_comercial, c.razao_social) AS nome_comercial,
               nm.nome_norm,
               c.situacao, c.categoria, c.setor_cvm,
               sm.setor, sm.holding,
               coalesce(c.controle, f.controle_fca) AS controle,
               c.municipio, c.uf, c.pais, c.dt_registro, c.dt_constituicao, c.dt_cancelamento,
               c.motivo_cancelamento, c.situacao_emissor, c.auditor,
               f.atividade, f.site, f.mes_exercicio, f.pais_origem,
               coalesce(r.dri_nome, c.dri) AS dri_nome, coalesce(r.dri_email, c.email) AS dri_email,
               -- o código mais presente nas carteiras de fundos vem primeiro (PETR4 antes de PETR3)
               (SELECT list(t.ticker ORDER BY t.fundos DESC, t.ticker) FROM empresa_ticker t WHERE t.cd_cvm = c.cd_cvm) AS tickers,
               (SELECT any_value(t.segmento) FROM empresa_ticker t
                 WHERE t.cd_cvm = c.cd_cvm AND t.segmento IS NOT NULL) AS segmento,
               e.empregados, ff.free_float, ff.acionistas_pf, ff.acionistas_pj, ff.acionistas_inst,
               k.dt_acoes, k.on_total, k.pn_total, k.total AS acoes_total, k.treasury AS acoes_tesouraria,
               l.base, l.dt_fim AS dt_base, l.consol, l.tpl,
               l.receita, l.lucro_bruto, l.ebit, l.ebitda, l.da, l.lucro_liquido, l.lucro_controlador,
               l.fco, l.capex, l.dividendos_pagos,
               l.ativo_total, l.caixa, l.aplicacoes, l.divida_bruta, l.divida_liquida,
               l.patrimonio_liquido, l.minoritarios,
               h.dt_ult_exercicio, h.exercicios, h.dt_primeiro_exercicio,
               h.receita_0, h.receita_1, h.receita_3, h.ebitda_0, h.ebitda_1,
               CASE WHEN l.base = 'LTM' THEN la.receita_ltm_ant END AS receita_ltm_ant,
               CASE WHEN l.base = 'LTM' THEN la.ebitda_ltm_ant END AS ebitda_ltm_ant,
               CASE WHEN l.base = 'LTM' THEN la.lucro_ltm_ant END AS lucro_ltm_ant,
               d.dt_refer AS fre_dt, d.link AS fre_link
        FROM '{W}/cad.parquet' c
        LEFT JOIN setor_map sm ON sm.setor_cvm IS NOT DISTINCT FROM c.setor_cvm
        LEFT JOIN nome_map nm ON nm.razao_social IS NOT DISTINCT FROM c.razao_social
                             AND nm.nome_comercial IS NOT DISTINCT FROM c.nome_comercial
        LEFT JOIN fca_doc f USING (cd_cvm)
        LEFT JOIN dri r USING (cd_cvm)
        LEFT JOIN empregados e USING (cd_cvm)
        LEFT JOIN free_float ff USING (cd_cvm)
        LEFT JOIN acoes k USING (cd_cvm)
        LEFT JOIN fin_ltm l USING (cd_cvm)
        LEFT JOIN hist h USING (cd_cvm)
        LEFT JOIN ltm_ant la USING (cd_cvm)
        LEFT JOIN fre_doc d USING (cd_cvm)
        -- universo do terminal: quem está ativo ou tem demonstrações no formato atual
        WHERE c.situacao <> 'CANCELADA' OR l.cd_cvm IS NOT NULL OR h.cd_cvm IS NOT NULL
    """)
    total, ativas, listadas, com_fin = con.execute("""
        SELECT count(*), count(*) FILTER (situacao = 'ATIVO'),
               count(*) FILTER (len(tickers) > 0), count(*) FILTER (receita IS NOT NULL)
        FROM empresa
    """).fetchone()
    log(f"empresas: {total:,} companhias ({ativas:,} ativas, {listadas:,} com ticker, {com_fin:,} com demonstrações)")
