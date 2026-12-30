"""CVM (Comissão de Valores Mobiliários) — download e carga bruta.

Fonte: Portal de Dados Abertos da CVM (https://dados.cvm.gov.br/dados/).

- cadastro de companhias abertas (``CIA_ABERTA/CAD``)
- DFP (demonstrações anuais) e ITR (trimestrais), desde 2010/2011
- FRE (formulário de referência): acionistas, administradores, participações
- FCA (formulário cadastral): tickers, segmento de listagem, DRI, site
- IPE (documentos eventuais): fatos relevantes, comunicados, laudos de avaliação
- FIP (fundos de investimento em participações) e cadastro de fundos

A carga converte cada CSV (Windows-1252, ``;``) em Parquet no warehouse, já filtrando o
exercício corrente de cada documento (``ORDEM_EXERC = 'ÚLTIMO'``) e normalizando a
escala para R$ mil.
"""
from __future__ import annotations

import os
from pathlib import Path

import duckdb

from . import config, copias
from .util import fetch, log, to_utf8, unzip

RAW = config.RAW / "cvm"
OUT = config.WAREHOUSE / "cvm"

# Demonstrações usadas pelo terminal. DMPL e parecer ficam de fora: são grandes e
# não entram em nenhuma métrica.
STATEMENTS = ("BPA", "BPP", "DRE", "DFC_MI", "DFC_MD", "DVA")
# Contas até o 4º nível (ex.: 2.01.04.02) bastam para padronização e para a leitura
# "como reportado"; níveis mais fundos são detalhamentos livres de cada companhia.
MAX_ACCOUNT_LEN = 10


def csv(path: Path | str) -> str:
    """Expressão DuckDB para ler um CSV da CVM já convertido para UTF-8 (sem aspas, tudo texto)."""
    return (
        f"read_csv('{path}', delim=';', header=true, all_varchar=true, quote='', escape='', "
        "null_padding=true, max_line_size=4000000)"
    )


# --------------------------------------------------------------------------- download


def sources() -> list[tuple[str, Path]]:
    cia = f"{config.CVM_BASE}/CIA_ABERTA"
    items: list[tuple[str, Path]] = [(f"{cia}/CAD/DADOS/cad_cia_aberta.csv", RAW / "cad_cia_aberta.csv")]
    for y in config.years(config.FIRST_DFP_YEAR):
        items.append((f"{cia}/DOC/DFP/DADOS/dfp_cia_aberta_{y}.zip", RAW / f"dfp_cia_aberta_{y}.zip"))
    for y in config.years(config.FIRST_ITR_YEAR):
        items.append((f"{cia}/DOC/ITR/DADOS/itr_cia_aberta_{y}.zip", RAW / f"itr_cia_aberta_{y}.zip"))
    for y in config.years(config.THIS_YEAR - config.FRE_LOOKBACK_YEARS + 1):
        items.append((f"{cia}/DOC/FRE/DADOS/fre_cia_aberta_{y}.zip", RAW / f"fre_cia_aberta_{y}.zip"))
        items.append((f"{cia}/DOC/FCA/DADOS/fca_cia_aberta_{y}.zip", RAW / f"fca_cia_aberta_{y}.zip"))
    for y in config.years(config.FIRST_IPE_YEAR):
        items.append((f"{cia}/DOC/IPE/DADOS/ipe_cia_aberta_{y}.zip", RAW / f"ipe_cia_aberta_{y}.zip"))
    return items


def download(force: bool = False) -> None:
    got = 0
    for url, dest in sources():
        try:
            if fetch(url, dest, force=force):
                got += 1
                log(f"cvm: baixado {dest.name} ({dest.stat().st_size / 1e6:.1f} MB)")
        except RuntimeError as err:
            # O arquivo do ano corrente pode ainda não existir no começo do ano.
            log(f"cvm: {err}")
    log(f"cvm: {got} arquivo(s) novo(s) ou atualizado(s)")


# --------------------------------------------------------------------------- carga


def _extract(zip_name: str, keep) -> Path:
    out = RAW / "x" / zip_name.removesuffix(".zip")
    unzip(RAW / zip_name, out, keep=keep)
    return out


def load_financials(con: duckdb.DuckDBPyConnection, *, only_years: set[int] | None = None) -> None:
    """DFP e ITR → ``warehouse/cvm/fin/{doc}_{ano}.parquet`` (formato longo, R$ mil)."""
    target = OUT / "fin"
    target.mkdir(parents=True, exist_ok=True)
    for doc, first in (("dfp", config.FIRST_DFP_YEAR), ("itr", config.FIRST_ITR_YEAR)):
        for year in config.years(first):
            if only_years and year not in only_years:
                continue
            zip_path = RAW / f"{doc}_cia_aberta_{year}.zip"
            if not zip_path.exists():
                continue
            dest = target / f"{doc}_{year}.parquet"
            if dest.exists() and dest.stat().st_mtime >= zip_path.stat().st_mtime:
                continue
            wanted = {f"{doc}_cia_aberta_{s}_{c}_{year}.csv" for s in STATEMENTS for c in ("con", "ind")}
            folder = _extract(zip_path.name, lambda n: n in wanted or n == f"{doc}_cia_aberta_{year}.csv"
                              or n == f"{doc}_cia_aberta_composicao_capital_{year}.csv")
            selects = []
            for stmt in STATEMENTS:
                for consol in ("con", "ind"):
                    path = folder / f"{doc}_cia_aberta_{stmt}_{consol}_{year}.csv"
                    if not path.exists() or path.stat().st_size < 200:
                        continue
                    header = path.open(encoding="utf-8").readline()
                    dt_ini = "TRY_CAST(DT_INI_EXERC AS DATE)" if "DT_INI_EXERC" in header else "CAST(NULL AS DATE)"
                    selects.append(f"""
                        SELECT CAST(CD_CVM AS INTEGER) AS cd_cvm,
                               '{doc.upper()}' AS doc,
                               '{consol}' AS consol,
                               '{stmt[:3]}' AS stmt,
                               '{stmt[4:]}' AS metodo,
                               CAST(DT_REFER AS DATE) AS dt_refer,
                               CAST(VERSAO AS INTEGER) AS versao,
                               {dt_ini} AS dt_ini,
                               TRY_CAST(DT_FIM_EXERC AS DATE) AS dt_fim,
                               CD_CONTA AS cd_conta,
                               trim(DS_CONTA) AS ds_conta,
                               TRY_CAST(VL_CONTA AS DOUBLE)
                                 * CASE WHEN upper(ESCALA_MOEDA) LIKE 'UNI%' THEN 0.001 ELSE 1 END AS vl,
                               ST_CONTA_FIXA = 'S' AS fixed,
                               MOEDA AS moeda
                        FROM {csv(path)}
                        WHERE ORDEM_EXERC LIKE '_LTIMO' AND length(CD_CONTA) <= {MAX_ACCOUNT_LEN}
                    """)
            if not selects:
                continue
            union = " UNION ALL ".join(selects)
            # Reapresentações: fica só a versão mais recente de cada documento. Fluxo de caixa: a entrega usa um
            # método só; as poucas que aparecem nos dois arquivos (direto e indireto) ficam com o indireto, que é o
            # de quase todas as companhias e o que a padronização lê. Os códigos são os mesmos nos dois métodos e
            # querem dizer coisas diferentes: juntos, viram contas repetidas com valores que não se somam.
            con.execute(f"""
                COPY (
                    WITH raw AS ({union}),
                    latest AS (
                        SELECT cd_cvm, dt_refer, max(versao) AS versao FROM raw GROUP BY ALL
                    ),
                    indireto AS (
                        SELECT DISTINCT cd_cvm, dt_refer, versao, consol, true AS tem FROM raw WHERE metodo = 'MI'
                    )
                    SELECT raw.* EXCLUDE (metodo)
                    FROM raw JOIN latest USING (cd_cvm, dt_refer, versao)
                    LEFT JOIN indireto USING (cd_cvm, dt_refer, versao, consol)
                    WHERE vl IS NOT NULL AND NOT (metodo = 'MD' AND coalesce(tem, false))
                    -- ordem completa: a mesma base bruta grava sempre o mesmo arquivo
                    ORDER BY cd_cvm, dt_refer, stmt, consol, cd_conta, dt_ini, dt_fim, ds_conta, vl
                ) TO '{dest}' (FORMAT parquet, COMPRESSION zstd)
            """)
            rows = con.execute(f"SELECT count(*) FROM '{dest}'").fetchone()[0]
            log(f"cvm: {dest.name} — {rows:,} linhas")

            # Índice de documentos (link para o original) e composição do capital (nº de ações).
            idx = folder / f"{doc}_cia_aberta_{year}.csv"
            con.execute(f"""
                COPY (
                    SELECT CAST(CD_CVM AS INTEGER) AS cd_cvm, '{doc.upper()}' AS doc,
                           CAST(DT_REFER AS DATE) AS dt_refer, CAST(VERSAO AS INTEGER) AS versao,
                           TRY_CAST(DT_RECEB AS DATE) AS dt_receb, CAST(ID_DOC AS BIGINT) AS id_doc,
                           LINK_DOC AS link, CNPJ_CIA AS cnpj
                    FROM {csv(idx)}
                ) TO '{target / f"idx_{doc}_{year}.parquet"}' (FORMAT parquet)
            """)
            cap = folder / f"{doc}_cia_aberta_composicao_capital_{year}.csv"
            if cap.exists():
                con.execute(f"""
                    COPY (
                        SELECT CNPJ_CIA AS cnpj, CAST(DT_REFER AS DATE) AS dt_refer,
                               CAST(VERSAO AS INTEGER) AS versao,
                               TRY_CAST(QT_ACAO_ORDIN_CAP_INTEGR AS DOUBLE) AS on_total,
                               TRY_CAST(QT_ACAO_PREF_CAP_INTEGR AS DOUBLE) AS pn_total,
                               TRY_CAST(QT_ACAO_TOTAL_CAP_INTEGR AS DOUBLE) AS total,
                               TRY_CAST(QT_ACAO_ORDIN_TESOURO AS DOUBLE) AS on_treasury,
                               TRY_CAST(QT_ACAO_PREF_TESOURO AS DOUBLE) AS pn_treasury,
                               TRY_CAST(QT_ACAO_TOTAL_TESOURO AS DOUBLE) AS treasury
                        FROM {csv(cap)}
                    ) TO '{target / f"cap_{doc}_{year}.parquet"}' (FORMAT parquet)
                """)


def load_scales(con: duckdb.DuckDBPyConnection, *, only_years: set[int] | None = None) -> None:
    """Escala declarada e ativo total de cada entrega → ``warehouse/cvm/fin/esc_{doc}_{ano}.parquet``.

    A companhia declara se os valores vão em reais ou em milhares, e às vezes declara errado. O balanço traz também
    o comparativo do exercício anterior, na mesma escala; ele tem de bater com o que a própria companhia entregou
    um ano antes, e é isso que ``pipeline/escala.py`` confere. Valores aqui ficam como vieram, sem aplicar a escala.
    """
    target = OUT / "fin"
    target.mkdir(parents=True, exist_ok=True)
    for doc, first in (("dfp", config.FIRST_DFP_YEAR), ("itr", config.FIRST_ITR_YEAR)):
        for year in config.years(first):
            if only_years and year not in only_years:
                continue
            zip_path = RAW / f"{doc}_cia_aberta_{year}.zip"
            if not zip_path.exists():
                continue
            dest = target / f"esc_{doc}_{year}.parquet"
            if dest.exists() and dest.stat().st_mtime >= zip_path.stat().st_mtime:
                continue
            wanted = {f"{doc}_cia_aberta_BPA_{c}_{year}.csv" for c in ("con", "ind")}
            folder = _extract(zip_path.name, lambda n: n in wanted)
            selects = []
            for consol in ("con", "ind"):
                path = folder / f"{doc}_cia_aberta_BPA_{consol}_{year}.csv"
                if not path.exists() or path.stat().st_size < 200:
                    continue
                selects.append(f"""
                    SELECT CAST(CD_CVM AS INTEGER) AS cd_cvm, '{doc.upper()}' AS doc, '{consol}' AS consol,
                           CAST(DT_REFER AS DATE) AS dt_refer, CAST(VERSAO AS INTEGER) AS versao,
                           upper(trim(ESCALA_MOEDA)) AS escala, ORDEM_EXERC LIKE '_LTIMO' AS corrente,
                           TRY_CAST(DT_FIM_EXERC AS DATE) AS dt_fim, TRY_CAST(VL_CONTA AS DOUBLE) AS ativo
                    FROM {csv(path)} WHERE CD_CONTA = '1'
                """)
            if not selects:
                continue
            con.execute(f"""
                COPY (
                    WITH raw AS ({" UNION ALL ".join(selects)}),
                    latest AS (SELECT cd_cvm, dt_refer, max(versao) AS versao FROM raw GROUP BY ALL)
                    -- entrega que veio em cópias com valores diferentes: fica o maior, e não o que a leitura trouxer
                    SELECT cd_cvm, doc, consol, dt_refer, versao, min(escala) AS escala,
                           max(ativo) FILTER (corrente) AS ativo,
                           arg_max(ativo, (dt_fim, ativo)) FILTER (NOT corrente) AS ativo_ant,
                           max(dt_fim) FILTER (NOT corrente) AS dt_ant
                    FROM raw JOIN latest USING (cd_cvm, dt_refer, versao)
                    GROUP BY cd_cvm, doc, consol, dt_refer, versao
                    ORDER BY cd_cvm, dt_refer, consol
                ) TO '{dest}' (FORMAT parquet)
            """)
    log("cvm: escala declarada das entregas conferida em " + str(len(list(target.glob("esc_*.parquet")))) + " arquivos")


def load_comparatives(con: duckdb.DuckDBPyConnection) -> None:
    """Comparativos das entregas das companhias com entrega em cópias → ``warehouse/cvm/fin/comparativo.parquet``.

    Toda entrega repete o período anterior ao lado do corrente (``ORDEM_EXERC = 'PENÚLTIMO'``). Quando a base traz
    uma entrega em cópias que divergem, o que a entrega seguinte da própria companhia repete para aquele período é
    a evidência independente de qual valor vale (``pipeline/copias.py``). Só as companhias com alguma demonstração
    em cópias entram; valores na escala declarada (R$ mil), sem a correção de ``pipeline/escala.py``.
    """
    target = OUT / "fin"
    dest = target / "comparativo.parquet"
    lidas = sorted(target.glob("dfp_*.parquet")) + sorted(target.glob("itr_*.parquet"))
    if not lidas or (dest.exists() and dest.stat().st_mtime >= max(f.stat().st_mtime for f in lidas)):
        return
    raiz = ", ".join(f"'{c}'" for c in copias.RAIZ)
    cds = [r[0] for r in con.execute(f"""
        SELECT DISTINCT cd_cvm FROM (
            SELECT cd_cvm FROM read_parquet([{", ".join(f"'{f}'" for f in lidas)}]) WHERE cd_conta IN ({raiz})
            GROUP BY cd_cvm, doc, consol, stmt, dt_refer, dt_ini, dt_fim HAVING count(*) > 1)
        ORDER BY 1
    """).fetchall()]
    con.execute("""
        CREATE OR REPLACE TEMP TABLE cmp_raw (cd_cvm INTEGER, doc VARCHAR, consol VARCHAR, stmt VARCHAR, metodo VARCHAR,
            dt_refer DATE, versao INTEGER, dt_ini DATE, dt_fim DATE, cd_conta VARCHAR, ds_conta VARCHAR, vl DOUBLE)
    """)
    for doc, first in (("dfp", config.FIRST_DFP_YEAR), ("itr", config.FIRST_ITR_YEAR)):
        for year in config.years(first) if cds else []:
            zip_path = RAW / f"{doc}_cia_aberta_{year}.zip"
            if not zip_path.exists():
                continue
            wanted = {f"{doc}_cia_aberta_{s}_{c}_{year}.csv" for s in STATEMENTS for c in ("con", "ind")}
            folder = _extract(zip_path.name, lambda n: n in wanted)
            for stmt in STATEMENTS:
                for consol in ("con", "ind"):
                    path = folder / f"{doc}_cia_aberta_{stmt}_{consol}_{year}.csv"
                    if not path.exists() or path.stat().st_size < 200:
                        continue
                    header = path.open(encoding="utf-8").readline()
                    dt_ini = "TRY_CAST(DT_INI_EXERC AS DATE)" if "DT_INI_EXERC" in header else "CAST(NULL AS DATE)"
                    con.execute(f"""
                        INSERT INTO cmp_raw
                        SELECT CAST(CD_CVM AS INTEGER), '{doc.upper()}', '{consol}', '{stmt[:3]}', '{stmt[4:]}',
                               CAST(DT_REFER AS DATE), CAST(VERSAO AS INTEGER), {dt_ini}, TRY_CAST(DT_FIM_EXERC AS DATE),
                               CD_CONTA, trim(DS_CONTA),
                               TRY_CAST(VL_CONTA AS DOUBLE) * CASE WHEN upper(ESCALA_MOEDA) LIKE 'UNI%' THEN 0.001 ELSE 1 END
                        FROM {csv(path)}
                        WHERE ORDEM_EXERC NOT LIKE '_LTIMO' AND length(CD_CONTA) <= {MAX_ACCOUNT_LEN}
                          AND TRY_CAST(CD_CVM AS INTEGER) IN ({", ".join(map(str, cds))})
                    """)
    # As mesmas regras da carga das demonstrações: a última versão de cada entrega, e o método indireto quando a
    # entrega traz o fluxo de caixa nos dois.
    con.execute(f"""
        COPY (
            WITH latest AS (SELECT cd_cvm, doc, dt_refer, max(versao) AS versao FROM cmp_raw GROUP BY ALL),
            indireto AS (SELECT DISTINCT cd_cvm, doc, dt_refer, versao, consol, true AS tem FROM cmp_raw WHERE metodo = 'MI')
            SELECT c.* EXCLUDE (metodo)
            FROM cmp_raw c JOIN latest USING (cd_cvm, doc, dt_refer, versao)
            LEFT JOIN indireto USING (cd_cvm, doc, dt_refer, versao, consol)
            WHERE vl IS NOT NULL AND dt_fim IS NOT NULL AND NOT (metodo = 'MD' AND coalesce(tem, false))
            ORDER BY cd_cvm, dt_refer, doc, stmt, consol, cd_conta, dt_ini, dt_fim, ds_conta, vl
        ) TO '{dest}' (FORMAT parquet, COMPRESSION zstd)
    """)
    rows = con.execute(f"SELECT count(*) FROM '{dest}'").fetchone()[0]
    con.execute("DROP TABLE cmp_raw")
    log(f"cvm: comparativos de {len(cds)} companhias com entrega em cópias — {rows:,} linhas")


def load_registry(con: duckdb.DuckDBPyConnection) -> None:
    """Cadastro de companhias → ``warehouse/cvm/cad.parquet``."""
    OUT.mkdir(parents=True, exist_ok=True)
    cad = to_utf8(RAW / "cad_cia_aberta.csv", RAW / "x" / "cad_cia_aberta.csv")
    con.execute(f"""
        COPY (
            SELECT CAST(CD_CVM AS INTEGER) AS cd_cvm,
                   CNPJ_CIA AS cnpj,
                   trim(DENOM_SOCIAL) AS razao_social,
                   nullif(trim(DENOM_COMERC), '') AS nome_comercial,
                   TRY_CAST(DT_REG AS DATE) AS dt_registro,
                   TRY_CAST(DT_CONST AS DATE) AS dt_constituicao,
                   TRY_CAST(DT_CANCEL AS DATE) AS dt_cancelamento,
                   nullif(trim(MOTIVO_CANCEL), '') AS motivo_cancelamento,
                   trim(SIT) AS situacao,
                   nullif(trim(SETOR_ATIV), '') AS setor_cvm,
                   nullif(trim(TP_MERC), '') AS mercado,
                   nullif(trim(CATEG_REG), '') AS categoria,
                   nullif(trim(SIT_EMISSOR), '') AS situacao_emissor,
                   nullif(trim(CONTROLE_ACIONARIO), '') AS controle,
                   nullif(trim(MUN), '') AS municipio,
                   nullif(trim(UF), '') AS uf,
                   nullif(trim(PAIS), '') AS pais,
                   nullif(trim(EMAIL), '') AS email,
                   nullif(trim(RESP), '') AS dri,
                   nullif(trim(AUDITOR), '') AS auditor
            FROM {csv(cad)}
            -- o cadastro repete a companhia a cada mudança de situação: fica o registro vigente
            QUALIFY row_number() OVER (
                PARTITION BY CD_CVM ORDER BY TRY_CAST(DT_INI_SIT AS DATE) DESC NULLS LAST
            ) = 1
        ) TO '{OUT / "cad.parquet"}' (FORMAT parquet)
    """)
    n = con.execute(f"SELECT count(*) FROM '{OUT / 'cad.parquet'}'").fetchone()[0]
    log(f"cvm: cadastro — {n:,} companhias")


# Arquivos do FRE/FCA que o terminal usa: (sufixo do CSV, tabela no warehouse).
FRE_TABLES = {
    "": "fre_idx",
    "posicao_acionaria": "fre_acionistas",
    "distribuicao_capital": "fre_free_float",
    "capital_social": "fre_capital",
    "administrador_membro_conselho_fiscal": "fre_administradores",
    "participacao_sociedade": "fre_participacoes",
    "auditor": "fre_auditor",
    "empregado_posicao_local": "fre_empregados",
    "remuneracao_total_orgao": "fre_remuneracao",
}
FCA_TABLES = {
    "geral": "fca_geral",
    "valor_mobiliario": "fca_valores",
    "dri": "fca_dri",
    "endereco": "fca_endereco",
}


def _numbered(path: Path) -> Path:
    """Cópia do CSV com o número de cada linha de dados na primeira coluna (``linha``, a partir de 1).

    A ordem das linhas no arquivo é informação: no formulário de referência é ela que diz qual gravação de uma
    seção veio por último (``pipeline/fre.py``), e a leitura em paralelo não a preserva. Gravada como coluna, ela
    deixa de depender de como o arquivo é lido.
    """
    dest = path.with_name(path.stem + ".linhas.csv")
    if dest.exists() and dest.stat().st_mtime >= path.stat().st_mtime:
        return dest
    tmp = dest.with_name(dest.name + ".part")
    with open(path, "rb") as src, open(tmp, "wb") as out:
        out.write(b"linha;" + src.readline())
        n = 0
        for line in src:
            if line.strip():
                n += 1
                out.write(b"%d;" % n + line)
    os.replace(tmp, dest)
    return dest


def _load_forms(con: duckdb.DuckDBPyConnection, doc: str, tables: dict[str, str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # Os últimos exercícios com arquivo baixado. A janela segue os dados e não o calendário: na virada do ano o
    # arquivo novo ainda não existe, e o mais antigo não pode sair da conta antes de ele chegar.
    years = [y for y in config.years(config.FIRST_DFP_YEAR)
             if (RAW / f"{doc}_cia_aberta_{y}.zip").exists()][-config.FRE_LOOKBACK_YEARS:]
    for suffix, table in tables.items():
        parts = []
        for year in years:
            zip_path = RAW / f"{doc}_cia_aberta_{year}.zip"
            if not zip_path.exists():
                continue
            name = f"{doc}_cia_aberta_{suffix}_{year}.csv" if suffix else f"{doc}_cia_aberta_{year}.csv"
            folder = _extract(zip_path.name, lambda n, name=name: n == name)
            path = folder / name
            if path.exists() and path.stat().st_size > 100:
                parts.append(f"SELECT * REPLACE (CAST(linha AS BIGINT) AS linha), {year} AS ano_arquivo "
                             f"FROM {csv(_numbered(path))}")
        if not parts:
            continue
        dest = OUT / f"{table}.parquet"
        con.execute(f"COPY ({' UNION ALL BY NAME '.join(parts)}) TO '{dest}' (FORMAT parquet, COMPRESSION zstd)")
        n = con.execute(f"SELECT count(*) FROM '{dest}'").fetchone()[0]
        log(f"cvm: {table} — {n:,} linhas")


def load_forms(con: duckdb.DuckDBPyConnection) -> None:
    _load_forms(con, "fre", FRE_TABLES)
    _load_forms(con, "fca", FCA_TABLES)


def load_filings(con: duckdb.DuckDBPyConnection) -> None:
    """IPE (fatos relevantes, comunicados, laudos…) → ``warehouse/cvm/ipe.parquet``."""
    parts = []
    for year in config.years(config.FIRST_IPE_YEAR):
        zip_path = RAW / f"ipe_cia_aberta_{year}.zip"
        if not zip_path.exists():
            continue
        folder = _extract(zip_path.name, lambda n: n.endswith(".csv"))
        path = folder / f"ipe_cia_aberta_{year}.csv"
        if path.exists():
            parts.append(f"SELECT * FROM {csv(path)}")
    if not parts:
        return
    dest = OUT / "ipe.parquet"
    con.execute(f"""
        COPY (
            SELECT TRY_CAST(Codigo_CVM AS INTEGER) AS cd_cvm,
                   trim(Nome_Companhia) AS companhia,
                   TRY_CAST(Data_Referencia AS DATE) AS dt_referencia,
                   TRY_CAST(Data_Entrega AS DATE) AS dt_entrega,
                   trim(Categoria) AS categoria,
                   nullif(trim(Tipo), '') AS tipo,
                   nullif(trim(Especie), '') AS especie,
                   nullif(trim(Assunto), '') AS assunto,
                   Protocolo_Entrega AS protocolo,
                   TRY_CAST(Versao AS INTEGER) AS versao,
                   Link_Download AS link
            FROM ({' UNION ALL BY NAME '.join(parts)})
            WHERE TRY_CAST(Codigo_CVM AS INTEGER) IS NOT NULL
        ) TO '{dest}' (FORMAT parquet, COMPRESSION zstd)
    """)
    n = con.execute(f"SELECT count(*) FROM '{dest}'").fetchone()[0]
    log(f"cvm: ipe — {n:,} documentos")


def load(con: duckdb.DuckDBPyConnection) -> None:
    load_registry(con)
    load_financials(con)
    load_scales(con)
    load_comparatives(con)
    load_forms(con)
    load_filings(con)
