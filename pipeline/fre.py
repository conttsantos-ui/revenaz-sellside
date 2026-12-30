"""Formulário de Referência (FRE): o documento que vale e, dentro dele, a gravação que vale.

Na base aberta da CVM, alguns documentos trazem a mesma seção gravada mais de uma vez. Acontece quando o formulário
é reenviado sem mudar de número (no pedido de registro de uma companhia nova, por exemplo, que vai e volta durante a
análise): a cada envio a seção inteira é gravada de novo e as linhas antigas continuam no arquivo. Lidas todas
juntas, dão acionistas com 300% do capital, controladas repetidas e conselheiros que já saíram.

Vale a última gravação de cada seção. Como ela é reconhecida:

* nas seções em que a CVM numera cada linha (acionistas, participações, capital, auditores), cada gravação recebe
  uma faixa nova de números. Dentro de uma gravação os números são vizinhos (em mais de dois mil documentos, o maior
  salto é de 10); entre duas gravações o salto é de centenas ou milhares (o menor é de 555). Um salto maior que
  ``SALTO`` separa uma gravação da seguinte, e vale a faixa mais alta;
* a seção de administradores não tem número de linha. Só é cortada nos documentos em que alguma seção numerada
  mostra mais de uma gravação, e pela ordem do arquivo (coluna ``linha``, posta na carga): vale o último trecho em
  que ninguém se repete no mesmo órgão e cargo. Quando esse trecho não começa num ponto em que alguém volta a
  aparecer, o corte fica marcado como incerto: pode ter sobrado quem saiu entre uma gravação e a seguinte.

A tabela ``fre_gravacao`` guarda, por companhia e seção, quantas gravações havia e quantas linhas ficaram; é dela
que sai o aviso na conferência "Formulário de referência" (``pipeline/auditoria.py``). A seção de auditores entra só
para reconhecer o documento gravado mais de uma vez: o terminal não a lê, e o aviso fala das seções que ele lê.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Sequence

import duckdb

SALTO = 100     # salto na numeração interna que separa duas gravações da mesma seção
NUMERADAS = {"acionistas": "ID_Acionista", "participacoes": "ID_Sociedade", "capital": "ID_Capital_Social",
             "auditor": "ID_Auditor"}
ROTULO = {"acionistas": "acionistas", "participacoes": "participações em sociedades", "capital": "capital social",
          "auditor": "auditores", "administradores": "administradores"}
ORDEM = tuple(ROTULO)
USADAS = ("acionistas", "participacoes", "capital", "administradores")     # as seções que o terminal lê


def ultima_gravacao(arquivo: Path | str, coluna: str) -> str:
    """Subconsulta com as linhas da última gravação de cada documento, numa seção numerada (as mesmas colunas)."""
    n = f"TRY_CAST({coluna} AS BIGINT)"
    return f"""(
        SELECT * EXCLUDE (_n, _salto, _inicio)
        FROM (SELECT *, max(CASE WHEN _salto > {SALTO} THEN _n END) OVER (PARTITION BY ID_Documento) AS _inicio
              FROM (SELECT *, {n} AS _n, {n} - lag({n}) OVER (PARTITION BY ID_Documento ORDER BY {n}) AS _salto
                    FROM '{arquivo}'))
        WHERE _inicio IS NULL OR _n >= _inicio)"""


def secao(pasta: Path | str, nome: str) -> str:
    """A seção numerada ``nome`` (``acionistas``, ``participacoes``, ``capital``, ``auditor``), só a última gravação."""
    return ultima_gravacao(Path(pasta) / f"fre_{nome}.parquet", NUMERADAS[nome])


def ultimo_trecho(chaves: Sequence) -> tuple[int, int, bool]:
    """Onde começa a última gravação de uma lista gravada várias vezes em sequência.

    ``chaves`` identifica cada linha, na ordem do arquivo. Devolve ``(início, gravações, seguro)``. A última gravação
    é o maior trecho final em que nenhuma chave se repete; repetição em linhas vizinhas não conta, é a mesma pessoa
    listada duas vezes na mesma gravação. ``gravações`` é em quantos trechos a lista se divide lida do começo para
    o fim, cortando a cada chave que volta. O corte é ``seguro`` quando o início coincide com um desses pontos: fora
    disso há linhas que tanto podem ser de quem saiu na gravação anterior quanto de quem entrou na última.
    """
    inicio = 0
    depois: dict = {}                  # chave → posição da ocorrência seguinte, lendo do fim para o começo
    for i in range(len(chaves) - 1, -1, -1):
        k = chaves[i]
        if k in depois and depois[k] != i + 1:
            inicio = i + 1
            break
        depois[k] = i
    cortes = {0}
    antes: dict = {}                   # chave → última posição no trecho corrente, lendo do começo para o fim
    for i, k in enumerate(chaves):
        if k in antes and antes[k] != i - 1:
            cortes.add(i)
            antes = {}
        antes[k] = i
    return inicio, len(cortes), inicio in cortes


def prepara(con: duckdb.DuckDBPyConnection, pasta: Path | str) -> None:
    """Tabelas ``fre_doc`` (o formulário em uso de cada companhia), ``fre_gravacao`` e ``fre_admin_corte``."""
    pasta = Path(pasta)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE fre_doc AS
        SELECT TRY_CAST(CD_CVM AS INTEGER) AS cd_cvm, ID_DOC AS id_doc,
               TRY_CAST(DT_REFER AS DATE) AS dt_refer, TRY_CAST(DT_RECEB AS DATE) AS dt_receb, LINK_DOC AS link
        FROM '{pasta}/fre_idx.parquet'
        -- o exercício mais recente, na versão mais alta; em empate, a entrega mais nova
        QUALIFY row_number() OVER (
            PARTITION BY CD_CVM ORDER BY DT_REFER DESC, TRY_CAST(VERSAO AS INTEGER) DESC,
                                         DT_RECEB DESC NULLS LAST, TRY_CAST(ID_DOC AS BIGINT) DESC NULLS LAST, ID_DOC DESC) = 1
    """)
    con.execute("""CREATE OR REPLACE TABLE fre_gravacao (cd_cvm INTEGER, secao VARCHAR, gravacoes INTEGER,
                                                         linhas INTEGER, usadas INTEGER, seguro BOOLEAN)""")
    for nome, coluna in NUMERADAS.items():
        n = f"TRY_CAST({coluna} AS BIGINT)"
        con.execute(f"""
            INSERT INTO fre_gravacao
            SELECT d.cd_cvm, '{nome}', 1 + count(*) FILTER (s.salto > {SALTO}), count(*),
                   count(*) FILTER (s.inicio IS NULL OR s.n >= s.inicio), true
            FROM (SELECT *, max(CASE WHEN salto > {SALTO} THEN n END) OVER (PARTITION BY ID_Documento) AS inicio
                  FROM (SELECT ID_Documento, {n} AS n, {n} - lag({n}) OVER (PARTITION BY ID_Documento ORDER BY {n}) AS salto
                        FROM '{pasta}/fre_{nome}.parquet')) s
            JOIN fre_doc d ON d.id_doc = s.ID_Documento
            GROUP BY d.cd_cvm HAVING count(*) FILTER (s.salto > {SALTO}) > 0
        """)
    # Administradores: só nos documentos que alguma seção numerada mostrou gravados mais de uma vez.
    listas: dict[int, list] = defaultdict(list)
    for cd, linha, *chave in con.execute(f"""
        SELECT d.cd_cvm, m.linha, trim(m.Nome), trim(m.Orgao_Administracao), trim(m.Cargo_Eletivo_Ocupado)
        FROM '{pasta}/fre_administradores.parquet' m JOIN fre_doc d ON d.id_doc = m.ID_Documento
        WHERE d.cd_cvm IN (SELECT cd_cvm FROM fre_gravacao)
        ORDER BY d.cd_cvm, m.ano_arquivo, m.linha
    """).fetchall():
        listas[cd].append((linha, tuple(chave)))
    cortes, resumo = [], []
    for cd, itens in listas.items():
        inicio, gravacoes, seguro = ultimo_trecho([k for _, k in itens])
        if inicio:
            cortes.append((cd, itens[inicio][0]))
            resumo.append((cd, "administradores", gravacoes, len(itens), len(itens) - inicio, seguro))
    con.execute("CREATE OR REPLACE TEMP TABLE fre_admin_corte (cd_cvm INTEGER, linha BIGINT)")
    if cortes:
        con.executemany("INSERT INTO fre_admin_corte VALUES (?, ?)", cortes)
        con.executemany("INSERT INTO fre_gravacao VALUES (?, ?, ?, ?, ?, ?)", resumo)


def descreve(secoes: list[tuple]) -> tuple[str, str]:
    """Nível e texto da conferência, a partir das linhas de ``fre_gravacao`` de uma companhia.

    ``secoes``: ``(seção, gravações, linhas, usadas, seguro)``. Sem linhas, o formulário veio gravado uma vez só.
    """
    if not secoes:
        return "ok", "Cada seção do formulário de referência aparece gravada uma vez na base da CVM."
    outras = [ROTULO[s[0]] for s in sorted(secoes, key=lambda s: ORDEM.index(s[0])) if s[0] not in USADAS]
    secoes = sorted((s for s in secoes if s[0] in USADAS), key=lambda s: ORDEM.index(s[0]))
    if not secoes:
        return "ok", ("As seções do formulário de referência que o terminal usa aparecem gravadas uma vez na base da "
                      f"CVM; gravada mais de uma vez, só a de {' e '.join(outras)}.")
    partes = [f"{ROTULO[s]} {g} vezes ({u} de {n} linhas ficam)" for s, g, n, u, _ in secoes]
    texto = ("A base da CVM traz seções do formulário de referência gravadas mais de uma vez no mesmo documento: "
             + "; ".join(partes) + ". O terminal usa só a última gravação de cada seção.")
    if any(not seguro for *_, seguro in secoes):
        return "atencao", texto + (" Na lista de administradores o ponto de corte não é certo: pode ter ficado quem "
                                   "saiu entre uma gravação e a seguinte.")
    return "nota", texto
