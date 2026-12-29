"""Caminhos e parâmetros do pipeline."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = Path(os.environ.get("RVZ_RAW", ROOT / "data" / "raw"))
WAREHOUSE = Path(os.environ.get("RVZ_WAREHOUSE", ROOT / "data" / "warehouse"))
APP_DATA = Path(os.environ.get("RVZ_APP_DATA", ROOT / "app" / "data"))
# Banco DuckDB do warehouse (um processo por vez grava nele).
DB = Path(os.environ.get("RVZ_DB", WAREHOUSE / "terminal.duckdb"))

CVM_BASE = "https://dados.cvm.gov.br/dados"

# Demonstrações padronizadas no formato atual (IFRS/CPC) existem desde 2010.
FIRST_DFP_YEAR = 2010
FIRST_ITR_YEAR = 2011
FIRST_IPE_YEAR = 2010
THIS_YEAR = dt.date.today().year

# Quantos exercícios de FRE/FCA olhar para achar o documento mais recente de
# cada companhia (a maioria entrega todo ano; companhias atrasadas ficam no anterior).
FRE_LOOKBACK_YEARS = 3

# Meses de carteiras de fundos (CDA) a manter: dá a série de cotações de fim de mês.
CDA_MONTHS = 48

# Conexões simultâneas no compartilhamento da Receita (cada uma rende perto de 0,8 MB/s).
RFB_CONNECTIONS = int(os.environ.get("RVZ_RFB_CONNECTIONS", "3"))

# Identificação nas requisições às fontes públicas: genérica de propósito (não leva nome de pessoa ou empresa).
USER_AGENT = os.environ.get("RVZ_USER_AGENT", "pipeline-dados-publicos/0.1")


def years(first: int, last: int | None = None) -> list[int]:
    return list(range(first, (last or THIS_YEAR) + 1))
