"""CVM — fundos de participações (FIP), cadastro de fundos e ofertas públicas.

- ``FIP/DOC/INF_TRIMESTRAL`` (2010–2023) e ``INF_QUADRIMESTRAL`` (2024+): patrimônio,
  capital comprometido/subscrito/integralizado e perfil dos cotistas de cada FIP.
- ``FI/CAD``: cadastro de fundos, com gestor e administrador.
- ``OFERTA/DISTRIB``: ofertas públicas de distribuição (ações, debêntures, CRI, CRA…),
  com emissor, coordenador líder e volume.
"""
from __future__ import annotations

import duckdb

from . import config
from .cvm import csv
from .util import fetch, log, to_utf8, unzip


def registro(path, *, com_gestor: bool = False) -> str:
    """
    Subconsulta que lê o registro de fundos com uma linha por fundo.

    O registro da CVM traz uma linha por gestor quando há cogestão, e o registro antigo ao lado do novo quando o
    mesmo CNPJ foi registrado de novo. Vale o registro em funcionamento, de data mais recente, com gestor pessoa
    jurídica; na cogestão, a gestora de mais fundos no registro. O fim da ordem só desempata: a escolha não pode
    depender da ordem em que as linhas são lidas. ``com_gestor`` descarta antes as linhas sem gestor.
    """
    filtro = "WHERE gestor IS NOT NULL" if com_gestor else ""
    return f"""(
        SELECT * EXCLUDE (porte_gestor) FROM (
            SELECT *, count(*) OVER (PARTITION BY coalesce(cnpj_gestor, gestor)) AS porte_gestor
            FROM '{path}' {filtro})
        QUALIFY row_number() OVER (PARTITION BY cnpj ORDER BY
            (coalesce(situacao, '') NOT ILIKE '%cancel%') DESC, dt_registro DESC NULLS LAST,
            (gestor IS NOT NULL) DESC, (coalesce(tipo_gestor, '') <> 'PF') DESC, porte_gestor DESC,
            gestor, cnpj_gestor NULLS LAST, nome NULLS LAST, admin NULLS LAST, cnpj_admin NULLS LAST,
            dt_pl DESC NULLS LAST, pl DESC NULLS LAST) = 1
    )"""

RAW = config.RAW / "cvm_fundos"
OUT = config.WAREHOUSE / "cvm"

FIRST_FIP_YEAR = 2010
FIRST_QUADRI_YEAR = 2024  # a Resolução CVM 175 trocou o informe trimestral pelo quadrimestral


def sources() -> list[tuple[str, str]]:
    base = config.CVM_BASE
    items = []
    for y in config.years(FIRST_FIP_YEAR):
        if y < FIRST_QUADRI_YEAR:
            items.append((f"{base}/FIP/DOC/INF_TRIMESTRAL/DADOS/inf_trimestral_fip_{y}.csv", f"inf_trimestral_fip_{y}.csv"))
        else:
            items.append((f"{base}/FIP/DOC/INF_QUADRIMESTRAL/DADOS/inf_quadrimestral_fip_{y}.csv", f"inf_quadrimestral_fip_{y}.csv"))
    items += [
        (f"{base}/FI/CAD/DADOS/cad_fi.csv", "cad_fi.csv"),
        (f"{base}/FI/CAD/DADOS/registro_fundo_classe.zip", "registro_fundo_classe.zip"),
        (f"{base}/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip", "oferta_distribuicao.zip"),
    ]
    return items


def download(force: bool = False) -> None:
    got = 0
    for url, name in sources():
        try:
            got += fetch(url, RAW / name, force=force)
        except RuntimeError as err:
            log(f"cvm_fundos: {err}")
    log(f"cvm_fundos: {got} arquivo(s) novo(s) ou atualizado(s)")


def load(con: duckdb.DuckDBPyConnection) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    x = RAW / "x"

    # ------------------------------------------------------------------ informes dos FIP
    parts = []
    for path in sorted(RAW.glob("inf_*_fip_*.csv")):
        utf = to_utf8(path, x / path.name)
        header = utf.open(encoding="utf-8").readline()
        cnpj = "CNPJ_FUNDO_CLASSE" if "CNPJ_FUNDO_CLASSE" in header else "CNPJ_FUNDO"
        parts.append(f"SELECT * RENAME ({cnpj} AS cnpj_fundo) FROM {csv(utf)}")
    if parts:
        num = lambda c: f"TRY_CAST({c} AS DOUBLE)"
        cotistas = ["PF", "PJ_NAO_FINANC", "BANCO", "CORRETORA_DISTRIB", "PJ_FINANC", "INVNR", "EAPC",
                    "EFPC", "RPPS", "SEGUR", "CAPITALIZ", "FII", "FI", "DISTRIB", "OUTRO"]
        pct = ", ".join(f"max({num('PR_COTA_SUBSCR_' + c)}) AS pct_{c.lower()}" for c in cotistas)
        con.execute(f"""
            COPY (
                SELECT regexp_replace(cnpj_fundo, '\\D', '', 'g') AS cnpj,
                       min(trim(DENOM_SOCIAL)) AS nome,
                       TRY_CAST(DT_COMPTC AS DATE) AS dt,
                       max({num('VL_PATRIM_LIQ')}) AS pl,
                       max({num('VL_CAP_COMPROM')}) AS capital_comprometido,
                       max({num('VL_CAP_SUBSCR')}) AS capital_subscrito,
                       max({num('VL_CAP_INTEGR')}) AS capital_integralizado,
                       max({num('NR_TOTAL_COTST_SUBSCR')}) AS cotistas,
                       min(nullif(trim(PUBLICO_ALVO), '')) AS publico_alvo,
                       max(ENTID_INVEST) = 'S' AS entidade_investimento,
                       {pct}
                FROM ({' UNION ALL BY NAME '.join(parts)})
                WHERE TRY_CAST(DT_COMPTC AS DATE) IS NOT NULL
                GROUP BY 1, 3
            ) TO '{OUT / "fip_informe.parquet"}' (FORMAT parquet, COMPRESSION zstd)
        """)
        n, f = con.execute(f"SELECT count(*), count(DISTINCT cnpj) FROM '{OUT / 'fip_informe.parquet'}'").fetchone()
        log(f"cvm_fundos: fip_informe — {n:,} informes de {f:,} fundos")

    # ------------------------------------------------------------------ cadastro (gestor, administrador)
    if (RAW / "registro_fundo_classe.zip").exists():
        folder = RAW / "x" / "registro"
        unzip(RAW / "registro_fundo_classe.zip", folder)
        con.execute(f"""
            COPY (
                SELECT regexp_replace(CNPJ_Fundo, '\\D', '', 'g') AS cnpj,
                       trim(Denominacao_Social) AS nome, trim(Tipo_Fundo) AS tipo,
                       trim(Situacao) AS situacao,
                       TRY_CAST(Data_Registro AS DATE) AS dt_registro,
                       TRY_CAST(Data_Constituicao AS DATE) AS dt_constituicao,
                       TRY_CAST(Data_Cancelamento AS DATE) AS dt_cancelamento,
                       TRY_CAST(Patrimonio_Liquido AS DOUBLE) AS pl,
                       TRY_CAST(Data_Patrimonio_Liquido AS DATE) AS dt_pl,
                       nullif(regexp_replace(CNPJ_Administrador, '\\D', '', 'g'), '') AS cnpj_admin,
                       nullif(trim(Administrador), '') AS admin,
                       nullif(regexp_replace(CPF_CNPJ_Gestor, '\\D', '', 'g'), '') AS cnpj_gestor,
                       nullif(trim(Gestor), '') AS gestor,
                       Tipo_Pessoa_Gestor AS tipo_gestor
                FROM {csv(folder / 'registro_fundo.csv')}
            ) TO '{OUT / "fundo_registro.parquet"}' (FORMAT parquet, COMPRESSION zstd)
        """)
        con.execute(f"""
            COPY (
                SELECT regexp_replace(CNPJ_Classe, '\\D', '', 'g') AS cnpj,
                       ID_Registro_Fundo AS id_fundo, trim(Tipo_Classe) AS tipo_classe,
                       trim(Denominacao_Social) AS nome, trim(Situacao) AS situacao,
                       nullif(trim(Classificacao), '') AS classificacao,
                       nullif(trim(Publico_Alvo), '') AS publico_alvo,
                       TRY_CAST(Patrimonio_Liquido AS DOUBLE) AS pl,
                       TRY_CAST(Data_Patrimonio_Liquido AS DATE) AS dt_pl
                FROM {csv(folder / 'registro_classe.csv')}
            ) TO '{OUT / "fundo_classe.parquet"}' (FORMAT parquet, COMPRESSION zstd)
        """)
        # O id interno liga a classe ao fundo (e, por ele, ao gestor).
        con.execute(f"""
            COPY (
                SELECT ID_Registro_Fundo AS id_fundo, regexp_replace(CNPJ_Fundo, '\\D', '', 'g') AS cnpj
                FROM {csv(folder / 'registro_fundo.csv')}
            ) TO '{OUT / "fundo_ids.parquet"}' (FORMAT parquet)
        """)
    if (RAW / "cad_fi.csv").exists():
        utf = to_utf8(RAW / "cad_fi.csv", x / "cad_fi.csv")
        con.execute(f"""
            COPY (
                SELECT regexp_replace(CNPJ_FUNDO, '\\D', '', 'g') AS cnpj,
                       trim(DENOM_SOCIAL) AS nome, trim(TP_FUNDO) AS tipo, trim(SIT) AS situacao,
                       nullif(trim(CLASSE), '') AS classe,
                       TRY_CAST(DT_REG AS DATE) AS dt_registro, TRY_CAST(DT_CANCEL AS DATE) AS dt_cancelamento,
                       TRY_CAST(VL_PATRIM_LIQ AS DOUBLE) AS pl, TRY_CAST(DT_PATRIM_LIQ AS DATE) AS dt_pl,
                       nullif(regexp_replace(CNPJ_ADMIN, '\\D', '', 'g'), '') AS cnpj_admin,
                       nullif(trim(ADMIN), '') AS admin,
                       nullif(regexp_replace(CPF_CNPJ_GESTOR, '\\D', '', 'g'), '') AS cnpj_gestor,
                       nullif(trim(GESTOR), '') AS gestor
                FROM {csv(utf)}
                -- o registro mais recente; o resto da ordem só desempata, para a escolha não depender da leitura
                QUALIFY row_number() OVER (PARTITION BY CNPJ_FUNDO ORDER BY DT_REG DESC NULLS LAST,
                    DT_CANCEL DESC NULLS FIRST, DT_PATRIM_LIQ DESC NULLS LAST, VL_PATRIM_LIQ DESC NULLS LAST,
                    GESTOR, CPF_CNPJ_GESTOR, ADMIN, CNPJ_ADMIN, DENOM_SOCIAL, TP_FUNDO, SIT, CLASSE) = 1
            ) TO '{OUT / "fundo_cad_legado.parquet"}' (FORMAT parquet, COMPRESSION zstd)
        """)
    log("cvm_fundos: cadastro de fundos carregado")

    # ------------------------------------------------------------------ ofertas públicas
    if (RAW / "oferta_distribuicao.zip").exists():
        folder = RAW / "x" / "oferta"
        unzip(RAW / "oferta_distribuicao.zip", folder)
        con.execute(f"""
            COPY (
                -- regime antigo (ICVM 400/476)
                SELECT 'ICVM 400/476' AS regime,
                       Numero_Processo AS processo,
                       trim(Tipo_Ativo) AS ativo,
                       trim(Tipo_Oferta) AS tipo_oferta,
                       nullif(regexp_replace(CNPJ_Emissor, '\\D', '', 'g'), '') AS cnpj_emissor,
                       trim(Nome_Emissor) AS emissor,
                       nullif(regexp_replace(CNPJ_Lider, '\\D', '', 'g'), '') AS cnpj_lider,
                       nullif(trim(Nome_Lider), '') AS lider,
                       coalesce(TRY_CAST(Data_Registro_Oferta AS DATE), TRY_CAST(Data_Dispensa_Oferta AS DATE),
                                TRY_CAST(Data_Inicio_Oferta AS DATE), TRY_CAST(Data_Protocolo AS DATE),
                                TRY_CAST(Data_Abertura_Processo AS DATE)) AS dt,
                       TRY_CAST(Data_Encerramento_Oferta AS DATE) AS dt_encerramento,
                       TRY_CAST(Valor_Total AS DOUBLE) AS valor,
                       trim(Rito_Oferta) AS rito,
                       Oferta_Inicial = 'S' AS inicial,
                       nullif(trim(Tipo_Societario_Emissor), '') AS tipo_emissor,
                       CAST(NULL AS VARCHAR) AS status,
                       CAST(NULL AS VARCHAR) AS publico
                FROM {csv(folder / 'oferta_distribuicao.csv')}
                UNION ALL
                -- Resolução CVM 160 (2023 em diante)
                SELECT 'RCVM 160', Numero_Processo, trim(Valor_Mobiliario), trim(Tipo_Oferta),
                       nullif(regexp_replace(CNPJ_Emissor, '\\D', '', 'g'), ''), trim(Nome_Emissor),
                       nullif(regexp_replace(CNPJ_Lider, '\\D', '', 'g'), ''), nullif(trim(Nome_Lider), ''),
                       coalesce(TRY_CAST(Data_Registro AS DATE), TRY_CAST(Data_requerimento AS DATE)),
                       TRY_CAST(Data_Encerramento AS DATE),
                       TRY_CAST(Valor_Total_Registrado AS DOUBLE),
                       trim(Rito_Requerimento), Oferta_inicial = 'S',
                       nullif(trim(Tipo_societario), ''), nullif(trim(Status_Requerimento), ''),
                       nullif(trim(Publico_alvo), '')
                FROM {csv(folder / 'oferta_resolucao_160.csv')}
            ) TO '{OUT / "oferta.parquet"}' (FORMAT parquet, COMPRESSION zstd)
        """)
        n = con.execute(f"SELECT count(*) FROM '{OUT / 'oferta.parquet'}'").fetchone()[0]
        log(f"cvm_fundos: oferta — {n:,} ofertas públicas")
