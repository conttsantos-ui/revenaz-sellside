"""BNDES: financiamentos contratados de forma direta ou indireta não automática e a carteira da BNDESPAR.

As operações indiretas automáticas (1,2 GB) ficam de fora: nelas o CNPJ do cliente vem
mascarado e não dá para ligar o contrato a uma empresa.
"""
from __future__ import annotations

import duckdb

from . import config
from .util import fetch, log, shard, to_utf8

RAW = config.RAW / "bndes"
BASE = "https://dadosabertos.bndes.gov.br/dataset"
OPERACOES = "10e21ad1-568e-45e5-a8af-43f2c05ef1a2"
BNDESPAR = "0f87a724-3025-4e2d-a707-ea4d5cfeb9a5"
FILES = {
    "operacoes": (OPERACOES, "6f56b78c-510f-44b6-8274-78a5b7e931f4",
                  "operacoes-financiamento-operacoes-nao-automaticas.csv"),
    "participacoes": (BNDESPAR, "8fdf87c4-9f60-4dc3-bd53-d9f291d5530c",
                      "renda-variavel-participacoes-acionarias-historico-da-carteira.csv"),
    "fundos": (BNDESPAR, "a086290e-6cbd-4947-aa7a-ec4e26314228",
               "renda-variavel-fundos-de-investimentos-historico-da-carteira.csv"),
    "debentures": (BNDESPAR, "8881462b-3e5b-4f44-972a-dadc2318baac",
                   "renda-variavel-debentures-historico-da-carteira.csv"),
    "desembolsos": (BNDESPAR, "d446ae3e-5ef8-47e4-bfe8-fbb51fbea20d",
                    "renda-variavel-desembolsos-via-renda-variavel.csv"),
}
SHARDS = 16


def download(force: bool = False) -> None:
    got = 0
    for name, (dataset, resource, filename) in FILES.items():
        got += fetch(f"{BASE}/{dataset}/resource/{resource}/download/{filename}", RAW / f"{name}.csv",
                     force=force, timeout=600)
    log(f"bndes: {got} arquivos atualizados")


def _csv(name: str) -> str:
    path = to_utf8(RAW / f"{name}.csv", RAW / "utf8" / f"{name}.csv")
    return f"read_csv('{path}', delim=';', quote='\"', escape='\"', header=true, all_varchar=true)"


_NUM = "TRY_CAST(replace({c}, ',', '.') AS DOUBLE)"
_TXT = "nullif(regexp_replace(trim({c}), '\\s+', ' ', 'g'), '')"
_DOC = "regexp_replace({c}, '\\D', '', 'g')"
_SIM = "(upper(trim({c})) = 'SIM')"


def load(con: duckdb.DuckDBPyConnection) -> None:
    if not all((RAW / f"{name}.csv").exists() for name in FILES):
        log("bndes: arquivos ausentes; rode o fetch")
        return
    num, txt, doc, sim = (lambda c: _NUM.format(c=c)), (lambda c: _TXT.format(c=c)), (lambda c: _DOC.format(c=c)), \
                         (lambda c: _SIM.format(c=c))
    # Cada linha da fonte é um subcrédito; o contrato soma os subcréditos (linhas idênticas são
    # subcréditos de mesmo valor, não duplicatas: a frota financiada em parcelas iguais, por exemplo).
    # Os atributos do contrato são os do maior subcrédito. O fim da ordem só desempata, por todas as colunas, para
    # a escolha não depender da ordem de leitura e os atributos virem da mesma linha.
    ordem = ("valor DESC NULLS LAST, projeto, produto, instrumento, uf, municipio, setor, subsetor, cnae, cnae_nome, "
             "porte, natureza, agente, garantia, forma, modalidade, custo, situacao, cliente, desembolsado, juros, "
             "carencia, amortizacao")
    maior = lambda c: f"first({c} ORDER BY {ordem}) FILTER (WHERE {c} IS NOT NULL) AS {c}"
    con.execute(f"""
        CREATE OR REPLACE TABLE bndes_operacao AS
        WITH s AS (
            SELECT {doc('cnpj')} AS cnpj, {txt('cliente')} AS cliente, trim(numero_do_contrato) AS contrato,
                   TRY_CAST(data_da_contratacao AS DATE) AS dt,
                   {num('valor_contratado_reais')} AS valor, {num('valor_desembolsado_reais')} AS desembolsado,
                   {txt('descricao_do_projeto')} AS projeto, {txt('uf')} AS uf, {txt('municipio')} AS municipio,
                   {txt('produto')} AS produto, {txt('forma_de_apoio')} AS forma, {txt('modalidade_de_apoio')} AS modalidade,
                   {txt('instrumento_financeiro')} AS instrumento, {sim('inovacao')} AS inovacao,
                   {txt('custo_financeiro')} AS custo, {num('juros')} AS juros,
                   TRY_CAST(prazo_carencia_meses AS INTEGER) AS carencia,
                   TRY_CAST(prazo_amortizacao_meses AS INTEGER) AS amortizacao,
                   {txt('setor_bndes')} AS setor, {txt('subsetor_bndes')} AS subsetor,
                   {txt('subsetor_cnae_codigo')} AS cnae, {txt('subsetor_cnae_nome')} AS cnae_nome,
                   {txt('porte_do_cliente')} AS porte, {txt('natureza_do_cliente')} AS natureza,
                   nullif({txt('instituicao_financeira_credenciada')}, '----------') AS agente,
                   {txt('tipo_de_garantia')} AS garantia, {txt('situacao_do_contrato')} AS situacao
            FROM {_csv('operacoes')}
        )
        SELECT cnpj, substr(cnpj, 1, 8) AS raiz, contrato, min(dt) AS dt, {maior('cliente')},
               sum(valor ORDER BY valor) AS valor, sum(desembolsado ORDER BY desembolsado) AS desembolsado,
               count(*) AS subcreditos,
               {maior('projeto')}, {maior('uf')}, {maior('municipio')},
               {maior('produto')}, {maior('forma')}, {maior('modalidade')},
               {maior('instrumento')}, bool_or(inovacao) AS inovacao,
               string_agg(DISTINCT custo, ' / ' ORDER BY custo) AS custo,
               sum(juros * valor ORDER BY juros, valor)
                   / nullif(sum(CASE WHEN juros IS NOT NULL THEN valor END ORDER BY juros, valor), 0) AS juros,
               max(carencia) AS carencia, max(amortizacao) AS amortizacao,
               {maior('setor')}, {maior('subsetor')}, {maior('cnae')},
               {maior('cnae_nome')}, {maior('porte')}, {maior('natureza')},
               {maior('agente')}, {maior('garantia')},
               bool_or(situacao = 'ATIVO') AS ativo
        FROM s WHERE length(cnpj) = 14 AND dt IS NOT NULL
        GROUP BY cnpj, contrato
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE bndespar_participacao AS
        SELECT {txt('sigla')} AS sigla, {txt('razao_social')} AS razao_social, {doc('cnpj')} AS cnpj,
               TRY_CAST(ano AS INTEGER) AS ano, {txt('setor_de_atividade')} AS setor,
               {num('total_pp')} AS total_pp, {num('on_pp')} AS on_pp, {num('pn_pp')} AS pn_pp,
               (upper(trim(aberta_fechada)) = 'ABERTA') AS aberta, {sim('acordo_de_acionistas_em_vigor')} AS acordo,
               {sim('indicado_para_conselho_de_administracao')} AS conselho_adm,
               {sim('indicado_para_conselho_fiscal')} AS conselho_fiscal
        FROM {_csv('participacoes')}
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE bndespar_fundo AS
        SELECT {txt('sigla')} AS sigla, {txt('razao_social')} AS razao_social, {doc('cnpj')} AS cnpj,
               TRY_CAST(ano AS INTEGER) AS ano, {num('participacao_pp_final')} AS participacao_pp
        FROM {_csv('fundos')}
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE bndespar_debenture AS
        SELECT {txt('sigla')} AS sigla, {txt('razao_social')} AS razao_social, {doc('cnpj')} AS cnpj,
               TRY_CAST(ano AS INTEGER) AS ano, {txt('setor_de_atividade')} AS setor,
               TRY_CAST(quantidade_final AS BIGINT) AS quantidade, (upper(trim(aberta_fechada)) = 'ABERTA') AS aberta
        FROM {_csv('debentures')}
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE bndespar_desembolso AS
        SELECT TRY_CAST(ano AS INTEGER) AS ano, {txt('razao_social')} AS razao_social, {txt('sigla')} AS sigla,
               {doc('cnpj')} AS cnpj, (upper(trim(aberta_fechada)) = 'ABERTA') AS aberta, {txt('tipo_de_ativo')} AS tipo,
               {num('valor_desembolsado_reais')} AS valor, {txt('objetivo_predominante')} AS objetivo,
               {txt('descricao_resumida_da_operacao')} AS descricao, {txt('setor')} AS setor
        FROM {_csv('desembolsos')}
    """)
    n, clientes, total, ultimo = con.execute(
        "SELECT count(*), count(DISTINCT raiz), sum(valor), max(dt) FROM bndes_operacao").fetchone()
    log(f"bndes: {n:,} contratos de {clientes:,} clientes, R$ {total / 1e9:,.0f} bi contratados até {ultimo}")


# Clientes que interessam a um mandato: empresas. Estados, municípios e a União ficam fora.
EMPRESA = "natureza NOT LIKE 'ADMINISTRAÇÃO PÚBLICA%' AND raiz <> '00000000'"


def export(con: duckdb.DuckDBPyConnection) -> dict:
    from .export import dump, has, table

    if not has(con, "bndes_operacao"):
        return {}
    cvm = ("LEFT JOIN (SELECT substr(regexp_replace(cnpj, '\\D', '', 'g'), 1, 8) AS r, min(cd_cvm) AS cd FROM empresa "
           "GROUP BY 1) e ON e.r = {key}") if has(con, "empresa") else "LEFT JOIN (SELECT NULL AS r, NULL AS cd) e ON false"
    # nome, UF e porte do contrato mais recente (no empate, o maior); setor do maior contrato
    do_ultimo = lambda c: (f"first(o.{c} ORDER BY o.dt DESC, o.valor DESC NULLS LAST, o.contrato, o.cnpj) "
                           f"FILTER (WHERE o.{c} IS NOT NULL)")
    clientes = table(con, f"""
        SELECT o.raiz, {do_ultimo('cliente')} AS cliente, {do_ultimo('uf')} AS uf,
               first(o.subsetor ORDER BY o.valor DESC NULLS LAST, o.dt DESC, o.contrato, o.cnpj)
                   FILTER (WHERE o.subsetor IS NOT NULL) AS setor, {do_ultimo('porte')} AS porte,
               count(*) AS contratos, sum(o.valor ORDER BY o.valor, o.contrato, o.cnpj) AS valor,
               sum(o.desembolsado ORDER BY o.desembolsado, o.contrato, o.cnpj) AS desembolsado,
               min(o.dt) AS primeiro, max(o.dt) AS ultimo, bool_or(o.ativo) AS ativo, min(e.cd) AS cd
        FROM bndes_operacao o {cvm.format(key='o.raiz')}
        WHERE {EMPRESA}
        GROUP BY o.raiz ORDER BY valor DESC NULLS LAST, o.raiz
    """)
    anual = table(con, f"""
        SELECT year(dt) AS ano, setor, count(*) AS contratos, sum(valor ORDER BY valor) AS valor
        FROM bndes_operacao WHERE {EMPRESA} GROUP BY 1, 2 ORDER BY 1, 2
    """)
    # Carteira da BNDESPAR: a posição do último ano publicado e desde quando cada nome está nela.
    par = table(con, f"""
        WITH u AS (SELECT max(ano) AS ano FROM bndespar_participacao)
        SELECT p.sigla, p.razao_social AS razao, p.cnpj, p.setor, p.total_pp, p.on_pp, p.pn_pp, p.aberta, p.acordo,
               p.conselho_adm, p.conselho_fiscal,
               (SELECT min(ano) FROM bndespar_participacao h WHERE h.cnpj = p.cnpj) AS desde, e.cd
        FROM bndespar_participacao p JOIN u ON p.ano = u.ano {cvm.format(key="substr(p.cnpj, 1, 8)")}
        ORDER BY p.total_pp DESC NULLS LAST, p.cnpj, p.sigla
    """, decimals={"total_pp": 2, "on_pp": 2, "pn_pp": 2})
    par_fundos = table(con, """
        WITH u AS (SELECT max(ano) AS ano FROM bndespar_fundo)
        SELECT f.sigla, f.razao_social AS razao, f.cnpj, f.participacao_pp AS pp,
               (SELECT min(ano) FROM bndespar_fundo h WHERE h.cnpj = f.cnpj) AS desde
        FROM bndespar_fundo f JOIN u ON f.ano = u.ano ORDER BY f.participacao_pp DESC NULLS LAST, f.cnpj, f.sigla
    """, decimals={"pp": 2})
    par_desemb = table(con, f"""
        SELECT d.ano, d.razao_social AS razao, d.cnpj, d.aberta, d.tipo, d.valor, d.objetivo, d.descricao, d.setor, e.cd
        FROM bndespar_desembolso d {cvm.format(key="substr(d.cnpj, 1, 8)")}
        ORDER BY d.ano DESC, d.valor DESC NULLS LAST, d.cnpj, d.tipo, d.objetivo, d.descricao, d.razao_social, d.setor,
                 d.aberta, e.cd
    """)
    par_ano = con.execute("SELECT max(ano) FROM bndespar_participacao").fetchone()[0]
    size = dump("bndes.json", {"clientes": clientes, "anual": anual, "par": par, "par_fundos": par_fundos,
                               "par_desemb": par_desemb, "par_ano": par_ano, "fatias": SHARDS})

    # Contratos por cliente, em fatias pela raiz do CNPJ, lidas só quando um perfil é aberto.
    rows = con.execute(f"""
        SELECT raiz, dt, contrato, valor, desembolsado, projeto, produto, forma, custo, juros, carencia, amortizacao,
               ativo, agente, inovacao, cnpj
        FROM bndes_operacao WHERE {EMPRESA} ORDER BY raiz, dt DESC, valor DESC NULLS LAST, contrato, cnpj
    """).fetchall()
    shards: list[dict] = [{} for _ in range(SHARDS)]
    for raiz, dt_, contrato, valor, desemb, projeto, produto, forma, custo, juros, carencia, amort, ativo, agente, inov, cnpj in rows:
        shards[shard(raiz, SHARDS)].setdefault(raiz, []).append([
            str(dt_), contrato, round(valor or 0), round(desemb or 0), (projeto or "")[:260], produto, forma, custo,
            None if juros is None else round(juros, 2), carencia, amort, bool(ativo), agente, bool(inov), cnpj])
    extra = sum(dump(f"bndes/c{i:02d}.json", shard, by_key=True) for i, shard in enumerate(shards))
    log(f"export: bndes.json — {len(clientes['rows']):,} clientes ({size / 1e6:.1f} MB) e {len(rows):,} contratos "
        f"em {SHARDS} fatias ({extra / 1e6:.1f} MB)")
    return {"bndes": len(rows)}
