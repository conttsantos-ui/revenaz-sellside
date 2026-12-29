"""CVM — composição das carteiras dos fundos (CDA), bloco de ações.

Todo mês cada fundo informa à CVM a quantidade e o valor de mercado de cada papel
que carrega. Para o terminal isso rende duas coisas que nenhuma outra base pública
entrega de forma estruturada:

- cotações de fechamento de fim de mês (valor ÷ quantidade, igual entre os fundos);
- os fundos detentores de cada ação.

A norma permite manter posições sob sigilo por até 90 dias, então os dois ou três
meses mais recentes cobrem menos fundos do que os anteriores.
"""
from __future__ import annotations

import re

import duckdb

from . import config
from .cvm import csv
from .util import fetch, log, session, unzip

RAW = config.RAW / "cvm_cda"
OUT = config.WAREHOUSE / "cvm" / "cda"
BASE = f"{config.CVM_BASE}/FI/DOC/CDA/DADOS"

# Aplicações que representam ações em carteira (as demais linhas do bloco são debêntures, opções etc.).
APLIC = (
    "Ações",
    "Ações e outros TVM cedidos em empréstimo",
    "Certificado ou recibo de depósito de valores mobiliários",
    "Brazilian Depository Receipt - BDR",
)


def months_available() -> list[str]:
    html = session().get(f"{BASE}/", timeout=60).text
    return sorted(set(re.findall(r"cda_fi_(\d{6})\.zip", html)))


def download(force: bool = False) -> None:
    try:
        months = months_available()[-config.CDA_MONTHS:]
    except Exception as err:  # sem a listagem não há como saber o que existe
        log(f"cvm_cda: não foi possível listar os arquivos ({err})")
        return
    got = 0
    for ym in months:
        try:
            got += fetch(f"{BASE}/cda_fi_{ym}.zip", RAW / f"cda_fi_{ym}.zip", force=force)
        except RuntimeError as err:
            log(f"cvm_cda: {err}")
    log(f"cvm_cda: {got} arquivo(s) novo(s) ou atualizado(s) de {len(months)} meses")


def load(con: duckdb.DuckDBPyConnection) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    aplic = ", ".join("'" + a.replace("'", "''") + "'" for a in APLIC)
    done = 0
    for zip_path in sorted(RAW.glob("cda_fi_*.zip")):
        ym = zip_path.stem[-6:]
        target = OUT / f"{ym}.parquet"
        if target.exists() and target.stat().st_mtime >= zip_path.stat().st_mtime:
            continue
        files = unzip(zip_path, RAW / "x", keep=lambda n: "BLC_4" in n)
        if not files:
            log(f"cvm_cda: {zip_path.name} sem o bloco de ações")
            continue
        src = files[0]
        header = src.open(encoding="utf-8").readline()
        cnpj = "CNPJ_FUNDO_CLASSE" if "CNPJ_FUNDO_CLASSE" in header else "CNPJ_FUNDO"
        con.execute(f"""
            COPY (
                SELECT TRY_CAST(DT_COMPTC AS DATE) AS dt,
                       regexp_replace({cnpj}, '\\D', '', 'g') AS cnpj,
                       trim(DENOM_SOCIAL) AS fundo,
                       TP_APLIC AS aplic, TP_ATIVO AS tipo,
                       upper(trim(CD_ATIVO)) AS ticker,
                       trim(regexp_replace(DS_ATIVO, '\\s+', ' ', 'g')) AS ds,
                       nullif(trim(CD_ISIN), '') AS isin,
                       TRY_CAST(QT_POS_FINAL AS DOUBLE) AS qt,
                       TRY_CAST(VL_MERC_POS_FINAL AS DOUBLE) AS vl
                FROM {csv(src)}
                WHERE TP_APLIC IN ({aplic})
                  AND TRY_CAST(QT_POS_FINAL AS DOUBLE) > 0 AND TRY_CAST(VL_MERC_POS_FINAL AS DOUBLE) > 0
                  AND coalesce(trim(CD_ATIVO), '') <> ''
            ) TO '{target}' (FORMAT parquet, COMPRESSION zstd)
        """)
        src.unlink()  # o CSV extraído passa de 100 MB por mês e não é mais necessário
        done += 1
    n = len(list(OUT.glob("*.parquet")))
    if n:
        rows, last = con.execute(f"SELECT count(*), max(dt) FROM '{OUT}/*.parquet'").fetchone()
        log(f"cvm_cda: {done} mês(es) convertido(s); {n} meses, {rows:,} posições em ações, até {last}")
