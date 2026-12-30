"""Cadastro mestre de companhias registradas na CVM e suas tabelas de detalhe.

Saída (tabelas DuckDB):

- ``empresa``            uma linha por companhia: cadastro + último retrato financeiro
- ``empresa_acionista``  posição acionária do último formulário de referência
- ``empresa_admin``      conselho, diretoria e conselho fiscal
- ``empresa_participacao`` controladas e coligadas declaradas no FRE
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date

import duckdb

from . import acoes as A
from . import config
from . import fre as fre_cvm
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


def share_counts(con: duckdb.DuckDBPyConnection, today: date | None = None) -> None:
    """
    Tabela temporária ``acoes``: a quantidade de ações de cada companhia, decidida por ``pipeline/acoes.py`` entre o
    formulário de referência e a composição do capital das DFP/ITR, com a fonte, o estado e a alternativa.

    Quando a B3 marcou grupamento ou desdobramento (``b3_evento``, feita em ``mercado``) e a contagem escolhida
    não o reflete, a companhia fica sem quantidade (estado 'defasada', com a contagem antiga em ``alt_total`` e a
    data do evento em ``t0``): cotação na base nova vezes quantidade na base antiga daria um valor de mercado
    errado na proporção do evento.
    """
    # "Hoje" é o dia da última entrega de formulário de referência na base, e não o dia em que o pipeline roda:
    # a mesma base bruta tem de dar o mesmo resultado em qualquer data.
    if today is None:
        (ultimo,) = con.execute(f"SELECT max(TRY_CAST(DT_RECEB AS DATE)) FROM '{W}/fre_idx.parquet'").fetchone()
        today = ultimo or date.today()
    # Grupamentos e desdobramentos marcados pela B3, por companhia: (data, razão de preços média das classes).
    marks: dict[int, list] = defaultdict(list)
    marked: set[int] = set()
    balances: list[tuple] = []     # (companhia, data do balanço, total como veio) das companhias com evento marcado
    if con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'b3_evento'").fetchone()[0]:
        marked = {cd for (cd,) in con.execute("SELECT DISTINCT cd_cvm FROM b3_evento").fetchall()}
        for cd, d, letras, razao in con.execute("""
            SELECT cd_cvm, dt, string_agg(DISTINCT evento, '' ORDER BY evento), exp(avg(ln(razao) ORDER BY razao))
            FROM b3_evento WHERE razao > 0 GROUP BY cd_cvm, dt ORDER BY cd_cvm, dt
        """).fetchall():
            if ("G" in letras and razao > 1) or ("B" in letras and razao < 1):
                marks[cd].append((d, razao))
    fre: dict[str, list] = defaultdict(list)
    for cnpj, tipo, dt, q_on, q_pn, total in con.execute(f"""
        WITH k AS (
            SELECT CNPJ_Companhia AS cnpj, Tipo_Capital AS tipo, TRY_CAST(Data_Autorizacao_Aprovacao AS DATE) AS dt,
                   TRY_CAST(Quantidade_Acoes_Ordinarias AS DOUBLE) AS q_on,
                   TRY_CAST(Quantidade_Acoes_Preferenciais AS DOUBLE) AS q_pn,
                   TRY_CAST(Quantidade_Total_Acoes AS DOUBLE) AS total,
                   dense_rank() OVER (PARTITION BY CNPJ_Companhia
                                      ORDER BY Data_Referencia DESC, TRY_CAST(Versao AS INTEGER) DESC) AS r
            FROM {fre_cvm.secao(W, "capital")})
        SELECT cnpj, tipo, dt, q_on, q_pn, total FROM k WHERE r = 1 AND total > 0
    """).fetchall():
        fre[cnpj].append((tipo, dt, q_on, q_pn, total))

    dem: dict[str, list] = defaultdict(list)   # do balanço mais recente para o mais antigo
    for cnpj, dt, q_on, q_pn, total, tes in con.execute(f"""
        SELECT cnpj, dt_refer, on_total, pn_total, total, treasury FROM read_parquet('{W}/fin/cap_*.parquet')
        WHERE total > 0
        QUALIFY row_number() OVER (PARTITION BY cnpj, dt_refer ORDER BY versao DESC) = 1
        ORDER BY cnpj, dt_refer DESC
    """).fetchall():
        dem[cnpj].append(A.Count(q_on or 0.0, q_pn or 0.0, total, tes, dt))

    # Lucro por ação básico e lucro de cada período da última entrega (no ITR, o acumulado do exercício e o
    # trimestre), do mais longo para o mais curto. O lucro que se compara é o dos controladores; quando a entrega
    # não o informa, vale o lucro total só se não há não controladores (individual, ou minoritários sem peso).
    sem_minoritarios = {cd for cd, in con.execute("""
        SELECT cd_cvm FROM fin_ltm
        WHERE coalesce(minoritarios, 0) = 0 OR abs(minoritarios) <= 0.005 * abs(patrimonio_liquido)
    """).fetchall()}
    eps: dict[int, list] = defaultdict(list)     # cd -> [(dt_fim, Eps)]
    sem_controlador: set[int] = set()
    for cd, consol, dt_ini, dt_fim, e_on, e_pn, e_any, lucro_c, lucro_m, lucro in con.execute("""
        WITH last AS (
            SELECT DISTINCT cd_cvm, doc, dt_refer FROM fin_raw
            WHERE stmt = 'DRE' AND cd_conta LIKE '3.99.01%'
            QUALIFY dense_rank() OVER (PARTITION BY cd_cvm ORDER BY dt_refer DESC, doc) = 1)
        SELECT f.cd_cvm, f.consol, f.dt_ini, f.dt_fim,
               first(f.vl ORDER BY f.cd_conta, f.vl) FILTER (f.cd_conta LIKE '3.99.01.%' AND f.vl <> 0
                   AND regexp_matches(upper(trim(f.ds_conta)), '^(ON|ORD)')),
               first(f.vl ORDER BY f.cd_conta, f.vl) FILTER (f.cd_conta LIKE '3.99.01.%' AND f.vl <> 0
                   AND regexp_matches(upper(trim(f.ds_conta)), '^(PN|PREF)')),
               first(f.vl ORDER BY f.cd_conta, f.vl) FILTER (f.cd_conta LIKE '3.99.01.%' AND f.vl <> 0),
               max(f.vl) FILTER (length(f.cd_conta) = 7 AND f.ds_norm LIKE 'atribuido a%socios da empresa controladora%'),
               max(f.vl) FILTER (length(f.cd_conta) = 7 AND f.ds_norm LIKE 'atribuido a%socios nao controladores%'),
               max(f.vl) FILTER (length(f.cd_conta) = 4 AND regexp_matches(f.ds_norm,
                   '^lucro ?(/|ou) ?prejuizo( liquido)?( consolidado)? do periodo'))
        FROM fin_raw f JOIN last l USING (cd_cvm, doc, dt_refer)
        WHERE f.stmt = 'DRE' AND f.dt_ini IS NOT NULL
        GROUP BY ALL
        ORDER BY f.cd_cvm, f.dt_ini
    """).fetchall():
        if e_on is None and e_pn is None:
            e_on = e_any
        if lucro_c or lucro_m:
            ref = lucro_c
        elif consol == "ind" or cd in sem_minoritarios:
            ref = lucro
        else:
            ref = None
            sem_controlador.add(cd)
        eps[cd].append((dt_fim, A.Eps(e_on, e_pn, ref, dt_ini)))

    rows = []
    done: set[int] = set()
    for cnpj, cd in con.execute(f"SELECT cnpj, cd_cvm FROM '{W}/cad.parquet' WHERE cnpj IS NOT NULL ORDER BY cd_cvm").fetchall():
        if cd in done or cnpj not in fre:
            continue
        hist = dem.get(cnpj, [])
        latest = hist[0] if hist else None
        f = A.pick_fre(fre[cnpj], today, latest.total if latest else None)
        # só vale o lucro por ação do mesmo balanço da composição do capital; o primeiro período é o acumulado
        periods = [e for dt, e in eps.get(cd, []) if latest and dt == latest.dt]
        r = A.resolve(f, latest, periods[0] if periods else None, [(h.dt, h.total) for h in hist[1:]])
        if r is None:
            continue
        if r.fator and r.fonte == "DEM" and r.t0 is None:
            scaled = [(h.dt, A.scale_dem(h, r.total)[0].total) for h in hist[1:]]
            r.t0 = A.event_start(scaled, r.total)
        done.add(cd)
        if cd in marked:
            # A escala dos balanços é a do último, quando ele coincide com a contagem em uso; senão, a mais próxima.
            s0 = A.scale_dem(hist[0], r.total)[1] if hist else 1
            firm = bool(hist) and abs(hist[0].total * s0 / r.total - 1) <= A.SAME
            known = [(h.dt, h.total * s0 if firm else A.scale_dem(h, r.total)[0].total) for h in hist]
            balances += [(cd, h.dt, h.total) for h in hist]
            stale = next(((d, k) for d, k in reversed(marks.get(cd, ())) if not A.count_reflects(d, k, r.total, r.dt, known)), None)
            if stale:
                rows.append((cd, None, None, None, None, None, r.fonte, "defasada", r.total, r.dt, None, None, stale[0],
                             None, None, None, None, None))
                continue
        # Conferência do lucro por ação com a contagem escolhida.
        k = A.eps_check(A.Count(r.on, r.pn, r.total), r.tes, periods, r.estado,
                        [(h.dt, A.scale_dem(h, r.total)[0].total) for h in hist])
        if k is None and periods and cd in sem_controlador:
            k = A.EpsCheck("sem_controlador", 0.0, 0.0)
        rows.append((cd, r.dt, r.on, r.pn, r.total, r.tes, r.fonte, r.estado, r.alt_total, r.alt_dt, r.eps_total, r.fator, r.t0,
                     *((k.motivo, k.erro, k.margem, k.media, k.de) if k else (None,) * 5)))

    con.execute("""CREATE OR REPLACE TEMP TABLE acoes (cd_cvm INTEGER, dt_acoes DATE, on_total DOUBLE, pn_total DOUBLE,
                   total DOUBLE, treasury DOUBLE, fonte VARCHAR, estado VARCHAR, alt_total DOUBLE, alt_dt DATE,
                   eps_total DOUBLE, fator DOUBLE, t0 DATE, lpa_motivo VARCHAR, lpa_erro DOUBLE, lpa_margem DOUBLE,
                   lpa_media DOUBLE, lpa_de DOUBLE)""")
    if rows:
        con.executemany("INSERT INTO acoes VALUES (" + ", ".join("?" * 18) + ")", rows)
    # A contagem de cada balanço das companhias com evento marcado, como veio (unidades ou milhares): denominador
    # das posições de fundos, que são de uma data anterior (ver ``acoes.count_on``, que confere a escala).
    con.execute("CREATE OR REPLACE TABLE acoes_balanco (cd_cvm INTEGER, dt DATE, total DOUBLE)")
    if balances:
        con.executemany("INSERT INTO acoes_balanco VALUES (?, ?, ?)", balances)
    states = defaultdict(int)
    for row in rows:
        states[row[7]] += 1
    log("empresas: quantidade de ações — " + ", ".join(f"{k} {v}" for k, v in sorted(states.items(), key=lambda x: -x[1])))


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
                          WHERE table_name = 'empresa_ticker' AND column_name = 'vigente'""").fetchone()[0]:
        from . import mercado
        mercado.build(con)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE dri AS
        -- O formulário guarda o histórico dos diretores: vale quem está no cargo (sem data de fim), o de posse mais
        -- recente; nome e e-mail saem da mesma linha.
        SELECT d.cd_cvm, trim(r.Responsavel) AS dri_nome, nullif(trim(r.Email), '') AS dri_email
        FROM '{W}/fca_dri.parquet' r JOIN fca_doc d ON d.id_doc = r.ID_Documento
        WHERE r.Tipo_Responsavel ILIKE '%Rela%Investidores%'
        QUALIFY row_number() OVER (
            PARTITION BY d.cd_cvm
            ORDER BY (coalesce(trim(r.Data_Fim_Atuacao), '') = '') DESC,
                     TRY_CAST(trim(r.Data_Inicio_Atuacao) AS DATE) DESC NULLS LAST,
                     trim(r.Responsavel), nullif(trim(r.Email), '') NULLS LAST) = 1
    """)

    # ------------------------------------------------------------------ FRE mais recente
    # O formulário em uso de cada companhia e, nas seções que a base traz gravadas mais de uma vez, só a última
    # gravação (``pipeline/fre.py``).
    fre_cvm.prepara(con, W)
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
        FROM {fre_cvm.secao(W, "acionistas")} a
        JOIN fre_doc d ON d.id_doc = a.ID_Documento
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE empresa_admin AS
        -- DISTINCT: a mesma pessoa, no mesmo cargo e com os mesmos dados, listada duas vezes aparece uma vez
        SELECT DISTINCT d.cd_cvm,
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
        LEFT JOIN fre_admin_corte c ON c.cd_cvm = d.cd_cvm
        WHERE c.linha IS NULL OR m.linha >= c.linha
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE empresa_participacao AS
        -- DISTINCT: há formulário que lista a mesma sociedade, com os mesmos dados, mais de uma vez
        SELECT DISTINCT d.cd_cvm,
               trim(p.Razao_Social) AS nome,
               nullif(regexp_replace(p.CNPJ, '\\D', '', 'g'), '') AS cnpj,
               nullif(trim(p.Tipo_Sociedade), '') AS tipo,
               nullif(trim(p.Descricao_Atividades), '') AS atividade,
               nullif(trim(p.Pais_Sede), '') AS pais,
               nullif(trim(p.UF_Sede), '') AS uf,
               TRY_CAST(p.Participacao_Emissor AS DOUBLE) AS pct,
               TRY_CAST(p.Valor_Contabil AS DOUBLE) AS valor_contabil,
               TRY_CAST(nullif(p.Codigo_CVM, '') AS INTEGER) AS cd_cvm_investida
        FROM {fre_cvm.secao(W, "participacoes")} p
        JOIN fre_doc d ON d.id_doc = p.ID_Documento
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE empregados AS
        SELECT d.cd_cvm,
               sum(coalesce(TRY_CAST(e.Quantidade_Norte AS DOUBLE), 0) + coalesce(TRY_CAST(e.Quantidade_Nordeste AS DOUBLE), 0)
                 + coalesce(TRY_CAST(e.Quantidade_Centro_Oeste AS DOUBLE), 0) + coalesce(TRY_CAST(e.Quantidade_Sudeste AS DOUBLE), 0)
                 + coalesce(TRY_CAST(e.Quantidade_Sul AS DOUBLE), 0) + coalesce(TRY_CAST(e.Quantidade_Exterior AS DOUBLE), 0)) AS empregados
        FROM (SELECT * FROM '{W}/fre_empregados.parquet'
              -- uma linha por posição (liderança, não liderança): se a seção vier gravada duas vezes, vale a última
              QUALIFY row_number() OVER (PARTITION BY ID_Documento, Posicao ORDER BY ano_arquivo DESC, linha DESC) = 1) e
        JOIN fre_doc d ON d.id_doc = e.ID_Documento
        GROUP BY d.cd_cvm
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE free_float AS
        SELECT d.cd_cvm, TRY_CAST(f.Percentual_Total_Acoes_Circulacao AS DOUBLE) AS free_float,
               TRY_CAST(f.Quantidade_Acionistas_PF AS DOUBLE) AS acionistas_pf,
               TRY_CAST(f.Quantidade_Acionistas_PJ AS DOUBLE) AS acionistas_pj,
               TRY_CAST(f.Quantidade_Acionistas_Investidores_Institucionais AS DOUBLE) AS acionistas_inst
        FROM '{W}/fre_free_float.parquet' f JOIN fre_doc d ON d.id_doc = f.ID_Documento
        -- a seção tem uma linha por formulário; se vier gravada duas vezes, vale a última
        QUALIFY row_number() OVER (PARTITION BY d.cd_cvm ORDER BY f.ano_arquivo DESC, f.linha DESC) = 1
    """)

    # ------------------------------------------------------------------ ações em circulação
    share_counts(con)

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
        SELECT cd_cvm, sum(receita ORDER BY dt_fim) AS receita_ltm_ant, sum(ebitda ORDER BY dt_fim) AS ebitda_ltm_ant,
               sum(lucro_liquido ORDER BY dt_fim) AS lucro_ltm_ant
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
               -- segmento de listagem: o do código em vigor de início mais recente (o histórico fica para trás)
               (SELECT (list(t.segmento ORDER BY t.vigente DESC NULLS LAST, t.dt_inicio DESC NULLS LAST,
                                              t.fundos DESC, t.ticker))[1]
                  FROM empresa_ticker t WHERE t.cd_cvm = c.cd_cvm AND t.segmento IS NOT NULL) AS segmento,
               e.empregados, ff.free_float, ff.acionistas_pf, ff.acionistas_pj, ff.acionistas_inst,
               k.dt_acoes, k.on_total, k.pn_total, k.total AS acoes_total, k.treasury AS acoes_tesouraria,
               k.fonte AS acoes_fonte, k.estado AS acoes_estado, k.alt_total AS acoes_alt, k.alt_dt AS acoes_alt_dt,
               k.eps_total AS acoes_eps, k.fator AS acoes_fator, k.t0 AS acoes_t0,
               k.lpa_motivo, k.lpa_erro, k.lpa_margem, k.lpa_media, k.lpa_de,
               l.base, l.dt_fim AS dt_base, l.consol, l.tpl, l.visoes,
               l.receita, l.lucro_bruto, l.ebit, l.ebitda, l.da, l.lucro_liquido,
               -- lucro dos controladores: o informado; sem ele, o lucro total quando não há não controladores
               -- (com não controladores de até 2% do patrimônio o lucro total serve de aproximação, e a ficha avisa)
               CASE WHEN l.lucro_controlador IS NOT NULL THEN l.lucro_controlador
                    WHEN coalesce(l.minoritarios, 0) = 0 OR abs(l.minoritarios) <= 0.02 * abs(l.patrimonio_liquido)
                    THEN l.lucro_liquido END AS lucro_controlador,
               CASE WHEN l.lucro_liquido IS NULL THEN NULL
                    WHEN l.lucro_controlador IS NOT NULL THEN 'informado'
                    WHEN coalesce(l.minoritarios, 0) = 0 THEN 'total'
                    WHEN abs(l.minoritarios) <= 0.02 * abs(l.patrimonio_liquido) THEN 'aprox'
                    ELSE 'falta' END AS lucro_c_fonte,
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
