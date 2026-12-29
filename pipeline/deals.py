"""Operações: os atos de concentração do CADE no formato que o terminal mostra.

``cade.load`` deixa um caso por processo, com termos de vocabulário e listas — bons para
cruzar e filtrar. Aqui eles viram o que se lê na tela: uma linha por operação, com as
requerentes numa só célula (adquirente primeiro, quando se sabe quem é), rótulos em
português para tipo e decisão, um setor curto e um resumo de até 500 caracteres. A tabela
de partes leva a chave de nome com que as outras bases são comparadas.

O CADE não divulga o valor das operações: é informação de acesso restrito do processo.
"""
from __future__ import annotations

import html
import re
import unicodedata

import duckdb

from .cade import OUT as CADE
from .util import log, norm_name

TIPOS = {
    "aquisicao_controle": "Aquisição de controle",
    "aquisicao_participacao": "Aquisição de participação",
    "aquisicao_ativos": "Aquisição de ativos",
    "consolidacao_controle": "Consolidação de controle",
    "joint_venture": "Joint venture",
    "fusao": "Fusão",
    "incorporacao": "Incorporação",
    "contrato_associativo": "Contrato associativo",
    "aquisicao_outros": "Aquisição",
    "outros": "Outra",
}
DECISOES = {
    "aprovacao_sem_restricoes": "Aprovado sem restrições",
    "aprovacao_com_restricoes": "Aprovado com restrições",
    "nao_conhecimento": "Não conhecido",
    "reprovacao": "Reprovado",
    "arquivamento": "Arquivado",
    "impugnacao_tribunal": "Impugnado ao Tribunal",
    "em_analise": "Em análise",
}
# Caso antigo cuja decisão não está nas fontes carregadas (editais de 2015, anteriores ao CSV e ao
# índice de despachos). Não é "Em análise": foi decidido há anos, só não se sabe como.
SEM_DECISAO = "Sem informação"
RESUMO_MAX = 500
SETOR_MAX = 90


def _rotulo(expr: str, rotulos: dict[str, str], padrao: str | None = None) -> str:
    """SQL que troca o termo em ``expr`` pelo seu rótulo."""
    casos = " ".join(f"WHEN '{termo}' THEN '{rotulo}'" for termo, rotulo in rotulos.items())
    senao = f"'{padrao}'" if padrao else "NULL"
    return f"CASE {expr} {casos} ELSE {senao} END"


def _cortado(expr: str, limite: int) -> str:
    """SQL que limita ``expr`` a ``limite`` caracteres, cortando no fim de uma palavra e marcando com reticências."""
    return (f"CASE WHEN length({expr}) <= {limite} THEN {expr} "
            f"ELSE rtrim(regexp_replace(left({expr}, {limite}), '\\s+\\S*$', ''), ' ,;:.(–-') || '…' END")


# O que o edital diz da operação, para os casos sem o resumo do CSV (os que ainda não transitaram em julgado).
_DO_EDITAL = ("nullif(concat_ws(' ', 'Natureza da operação: ' || c.operacao_txt || '.', "
              "'Setor econômico envolvido: ' || c.setor_txt || '.'), '')")
# Setor em texto livre: sem as menções a códigos ("(CNAE 3511-5/01)", "CNAE 45.11-1 - ") e com inicial maiúscula.
_SETOR_LIVRE = ("trim(regexp_replace(regexp_replace(c.setor_txt, '\\s*\\(\\s*CNAEs?\\b[^)]*\\)', '', 'gi'), "
                "'\\bCNAEs?\\s*(n[ºo°.]\\s*)?[0-9][0-9./-]*\\s*[-–:]?\\s*', '', 'gi'), ' ,;.-–')")


def limpa(texto: str | None) -> str | None:
    """Nome de parte ou de grupo como se lê: sem os resíduos de codificação que vêm das fontes.

    Os dados abertos trazem escapes de JavaScript ("D%u2019Or"), entidades HTML ("&quot;") e acentos como
    marcas combinantes soltas ("Soluc&#807;o&#771;es"); alguns grupos vêm com pontuação ou aspas sobrando.
    """
    if texto is None:
        return None
    t = re.sub(r"%u([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), texto)
    t = unicodedata.normalize("NFC", html.unescape(t))
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^[.;,:–-]+\s*", "", t)
    if t[:1] in "“\"" and t.count("”") + t.count("\"") - (t[:1] == "\"") == 0:
        t = t[1:].lstrip()
    if t[-1:] in "”\"" and t.count("“") + t.count("\"") - (t[-1:] == "\"") == 0:
        t = t[:-1].rstrip()
    return t or None


def _partes(con: duckdb.DuckDBPyConnection, parte) -> None:
    """``deal_parte``: as partes de cada operação, com a chave de comparação de nomes (``util.norm_name``)."""
    nomes = [linha[0] for linha in con.execute(f"SELECT DISTINCT nome FROM read_parquet('{parte}')").fetchall()]
    grupos = [linha[0] for linha in con.execute(f"SELECT DISTINCT grupo FROM read_parquet('{parte}') WHERE grupo IS NOT NULL").fetchall()]
    limpos = [limpa(nome) or nome for nome in nomes]
    # Limpeza e chave são calculadas em Python e entram como tabelas de apoio (sem UDF, que exigiria numpy).
    con.execute("CREATE OR REPLACE TEMP TABLE deal_nome AS SELECT unnest(?::VARCHAR[]) AS bruto, unnest(?::VARCHAR[]) AS nome, "
                "unnest(?::VARCHAR[]) AS nome_norm", [nomes, limpos, [norm_name(nome) for nome in limpos]])
    con.execute("CREATE OR REPLACE TEMP TABLE deal_grupo AS SELECT unnest(?::VARCHAR[]) AS bruto, unnest(?::VARCHAR[]) AS grupo",
                [grupos, [limpa(grupo) for grupo in grupos]])
    con.execute(f"""
        CREATE OR REPLACE TABLE deal_parte AS
        SELECT p.processo AS num, p.ordem, n.nome, n.nome_norm, g.grupo, p.nacionalidade, p.papel
        FROM read_parquet('{parte}') p
        JOIN deal_nome n ON n.bruto = p.nome
        LEFT JOIN deal_grupo g ON g.bruto = p.grupo
        ORDER BY num, ordem
    """)
    con.execute("DROP TABLE deal_nome")
    con.execute("DROP TABLE deal_grupo")


def build(con: duckdb.DuckDBPyConnection) -> None:
    caso, parte = CADE / "caso.parquet", CADE / "parte.parquet"
    if not (caso.exists() and parte.exists()):
        log("deals: sem dados do CADE (rode fetch e load com --only cade) — estágio pulado")
        return
    _partes(con, parte)
    setor_livre = f"upper(left({_SETOR_LIVRE}, 1)) || substr({_SETOR_LIVRE}, 2)"
    con.execute(f"""
        CREATE OR REPLACE TABLE deal AS
        WITH p AS (
            SELECT num, count(*) AS n_partes,
                   string_agg(nome, '; ' ORDER BY (papel IS NOT DISTINCT FROM 'adquirente') DESC, ordem) AS partes
            FROM deal_parte GROUP BY num
        )
        SELECT c.processo AS num,
               coalesce(c.dt_notificacao, c.dt_edital, c.dt_publicacao) AS dt,
               coalesce(p.partes, '') AS partes,
               {_rotulo("c.tipo_operacao[1]", TIPOS)} AS tipo,
               coalesce(c.cnae_desc, nullif({_cortado(setor_livre, SETOR_MAX)}, '')) AS setor,
               c.rito,
               {_rotulo("c.decisao", DECISOES, SEM_DECISAO)} AS decisao,
               c.dt_decisao AS dtd,
               {_cortado(f"coalesce(c.resumo, {_DO_EDITAL})", RESUMO_MAX)} AS resumo,
               c.url_edital AS url,
               coalesce(p.n_partes, 0) AS n_partes
        FROM read_parquet('{caso}') c LEFT JOIN p ON p.num = c.processo
        ORDER BY dt DESC, num DESC
    """)
    n, partes = con.execute("SELECT (SELECT count(*) FROM deal), (SELECT count(*) FROM deal_parte)").fetchone()
    log(f"deals: {n:,} operações e {partes:,} partes")


# Países como o CADE os escreve → nome curto.
PAISES = {
    "Estados Unidos da América": "Estados Unidos", "Reino Unido da Grã-Bretanha e Irlanda do Norte": "Reino Unido",
    "Países Baixos (Holanda)": "Países Baixos", "Coreia (do Sul), República da": "Coreia do Sul",
    "República Popular da China": "China", "Emirados Árabes Unidos": "Emirados Árabes",
}
SEM_GRUPO = {"", "-", "N/A", "NA", "Não informado", "Não se aplica", "Não há", "Não possui"}
PAPEL = {"adquirente": 1, "alvo": 2}


def export(con: duckdb.DuckDBPyConnection) -> dict:
    """``deals.json``: uma linha por operação, com as requerentes em ``ps``.

    ``div`` são as divisões CNAE (dois dígitos) das atividades envolvidas. Cada requerente de ``ps`` é
    ``[nome, papel, grupo, país, código CVM, raiz do CNPJ, gestora]``: papel 1 = adquirente, 2 = alvo, 0 = não
    informado; os três últimos são os vínculos com as outras bases (0 quando não há), feitos em ``entidades``.
    As adquirentes vêm primeiro. O terminal monta a coluna de requerentes a partir desta lista.
    """
    from .export import dump, has, table

    if not has(con, "deal"):
        return {}
    caso = CADE / "caso.parquet"
    divisoes = (f"LEFT JOIN (SELECT processo AS num, list_sort(list_distinct(list_transform(cnaes, lambda x: substr(x, 1, 2)))) AS div "
                f"FROM read_parquet('{caso}')) c USING (num)" if caso.exists() else "LEFT JOIN (SELECT NULL AS num, NULL::VARCHAR[] AS div) c ON false")
    deals = table(con, f"""
        SELECT d.num, d.dt, d.tipo, d.setor, d.rito, d.decisao, d.dtd, d.resumo, d.url, coalesce(c.div, []) AS div
        FROM deal d {divisoes}
        ORDER BY d.dt DESC NULLS LAST, d.num DESC
    """)
    vinculo = ("LEFT JOIN parte_vinculo v USING (nome)" if has(con, "parte_vinculo")
               else "LEFT JOIN (SELECT NULL AS nome, NULL::INTEGER AS cd_cvm, NULL::VARCHAR AS raiz, NULL::VARCHAR AS gid) v ON false")
    partes: dict[str, list] = {}
    for num, nome, papel, grupo, pais, cd, raiz, gid in con.execute(f"""
        SELECT p.num, p.nome, p.papel, p.grupo, p.nacionalidade, v.cd_cvm, v.raiz, v.gid
        FROM deal_parte p {vinculo}
        ORDER BY p.num, (p.papel IS NOT DISTINCT FROM 'adquirente') DESC, p.ordem
    """).fetchall():
        grupo = None if (grupo or "").strip() in SEM_GRUPO else grupo.strip()
        partes.setdefault(num, []).append([nome, PAPEL.get(papel, 0), grupo or 0, PAISES.get(pais, pais) or 0, cd or 0, raiz or 0, gid or 0])
    deals["cols"].append("ps")
    for row in deals["rows"]:
        row.append(partes.get(row[0], []))
    tamanho = dump("deals.json", deals)
    log(f"export: deals.json com {len(deals['rows']):,} operações, {tamanho / 1e6:.1f} MB")
    return {"deals": len(deals["rows"])}
