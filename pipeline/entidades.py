"""Cruzamento de entidades: quem, nas outras bases, é cada parte de um ato de concentração do CADE.

O CADE publica só o nome das requerentes, sem CNPJ. Três vínculos saem daqui, todos por nome exato
(``util.chave_sql``: sem acento, pontuação e forma societária; nada de semelhança aproximada):

- companhia com registro na CVM, pelo CNPJ que o nome encontra na Receita (``parte_raiz``, montada em
  ``privadas.build``) ou pela razão social do registro;
- empresa fechada do universo do terminal, pela raiz do CNPJ;
- gestora, quando a parte é um fundo de participações com o nome de um FIP registrado na CVM.

``parte_vinculo`` guarda os três por nome de parte; ``deal_empresa``, ``deal_privada`` e ``deal_gestora``
são o mesmo vínculo por operação.

Uma parte sem vínculo não está errada, só não foi encontrada: estrangeiras não têm CNPJ, pessoas físicas
ficam de fora e razões sociais repetidas no cadastro não são atribuídas a ninguém.
"""
from __future__ import annotations

import duckdb

from .util import chave_sql, log

# O nome de um fundo muda de sufixo entre as bases ("... Multiestratégia", "... Responsabilidade Limitada").
# A chave de fundo fica só com a parte que o distingue.
_GENERICO_FIP = (r"\b(CAPITAL SEMENTE|EMPRESAS EMERGENTES|PRODUCAO ECONOMICA INTENSIVA|PD I|FUNDOS?|DE|DO|DA|EM|E|"
                 r"INVESTIMENTOS?|PARTICIPACOES|FIP|FIC|FI|COTAS|MULTIESTRATEGIA|INFRAESTRUTURA|IE|RESPONSABILIDADE|"
                 r"LIMITADA|RL|NO|EXTERIOR|CLASSE|UNICA)\b")
FIP_MINIMO = 5     # letras que precisam sobrar no nome de um fundo para aceitar o vínculo


def chave_fip_sql(expr: str) -> str:
    """SQL da chave de nome de fundo: a chave estrita sem as palavras que todo FIP carrega."""
    return f"trim(regexp_replace(regexp_replace({chave_sql(expr)}, '{_GENERICO_FIP}', ' ', 'g'), '\\s+', ' ', 'g'))"


def build(con: duckdb.DuckDBPyConnection) -> None:
    from .export import has

    if not has(con, "deal_parte"):
        log("entidades: sem atos de concentração carregados — estágio pulado")
        return
    raiz = "substr(regexp_replace(cnpj, '\\D', '', 'g'), 1, 8)"
    recente = "coalesce(dt_registro, DATE '1900-01-01')"
    vazio = "SELECT NULL::VARCHAR AS {0}, NULL::{2} AS {1} WHERE false"
    # Companhias abertas: pela raiz do CNPJ e pela razão social; com mais de um registro, vale o mais recente.
    # (no empate da data, o registro de código maior: a escolha não pode depender da ordem de leitura)
    cvm_raiz = (f"SELECT {raiz} AS raiz, arg_max(cd_cvm, ({recente}, cd_cvm)) AS cd_cvm FROM empresa WHERE cnpj IS NOT NULL GROUP BY 1"
                if has(con, "empresa") else vazio.format("raiz", "cd_cvm", "INTEGER"))
    cvm_nome = (f"SELECT {chave_sql('razao_social')} AS chave, arg_max(cd_cvm, ({recente}, cd_cvm)) AS cd_cvm "
                f"FROM empresa WHERE razao_social IS NOT NULL GROUP BY 1"
                if has(con, "empresa") else vazio.format("chave", "cd_cvm", "INTEGER"))
    # Fundos: só o nome que leva a uma única gestora.
    gid = "coalesce(cnpj_gestor, 'nome:' || gestor_norm)"
    fip = (f"SELECT {chave_fip_sql('nome')} AS chave, min({gid}) AS gid FROM fip WHERE gestor IS NOT NULL "
           f"GROUP BY 1 HAVING count(DISTINCT {gid}) = 1"
           if has(con, "fip") else vazio.format("chave", "gid", "VARCHAR"))
    parte_raiz = "parte_raiz" if has(con, "parte_raiz") else "(SELECT NULL::VARCHAR AS nome, NULL::VARCHAR AS raiz WHERE false)"
    universo = "SELECT raiz FROM privada" if has(con, "privada") else "SELECT NULL::VARCHAR AS raiz WHERE false"
    con.execute(f"""
        CREATE OR REPLACE TABLE parte_vinculo AS
        WITH nomes AS (
            SELECT DISTINCT nome, {chave_sql('nome')} AS chave, {chave_fip_sql('nome')} AS chave_fip,
                   regexp_matches(upper(strip_accents(nome)), 'FUNDO DE INVESTIMENTO EM PARTICIPACOES|\\bFIP\\b') AS e_fip
            FROM deal_parte
        )
        SELECT n.nome,
               coalesce(cr.cd_cvm, cn.cd_cvm) AS cd_cvm,
               CASE WHEN pr.raiz IN ({universo}) THEN pr.raiz END AS raiz,
               CASE WHEN n.e_fip AND length(n.chave_fip) >= {FIP_MINIMO} THEN f.gid END AS gid
        FROM nomes n
        LEFT JOIN {parte_raiz} pr USING (nome)
        LEFT JOIN ({cvm_raiz}) cr ON cr.raiz = pr.raiz
        LEFT JOIN ({cvm_nome}) cn ON cn.chave = n.chave AND length(n.chave) >= 2
        LEFT JOIN ({fip}) f ON f.chave = n.chave_fip
    """)
    for tabela, coluna in (("deal_empresa", "cd_cvm"), ("deal_privada", "raiz"), ("deal_gestora", "gid")):
        con.execute(f"""
            CREATE OR REPLACE TABLE {tabela} AS
            SELECT DISTINCT p.num, v.{coluna} FROM deal_parte p JOIN parte_vinculo v USING (nome) WHERE v.{coluna} IS NOT NULL
        """)
    cvm, priv, gest, atos, nomes, ligados = con.execute("""
        SELECT (SELECT count(DISTINCT num) FROM deal_empresa), (SELECT count(DISTINCT num) FROM deal_privada),
               (SELECT count(DISTINCT num) FROM deal_gestora), (SELECT count(*) FROM deal),
               (SELECT count(*) FROM parte_vinculo),
               (SELECT count(*) FROM parte_vinculo WHERE cd_cvm IS NOT NULL OR raiz IS NOT NULL OR gid IS NOT NULL)
    """).fetchone()
    log(f"entidades: {ligados:,} de {nomes:,} nomes de partes identificados; de {atos:,} atos de concentração, {cvm:,} têm "
        f"companhia aberta, {priv:,} têm empresa fechada do universo e {gest:,} têm fundo de gestora conhecida")


def export(con: duckdb.DuckDBPyConnection) -> dict:
    from .export import has

    if not has(con, "deal_empresa"):
        return {}
    cvm, priv, gest = con.execute("""
        SELECT (SELECT count(DISTINCT num) FROM deal_empresa), (SELECT count(DISTINCT num) FROM deal_privada),
               (SELECT count(DISTINCT num) FROM deal_gestora)
    """).fetchone()
    return {"deals_com_aberta": cvm, "deals_com_fechada": priv, "deals_com_gestora": gest}
