"""Etapa ``build``: do warehouse bruto às tabelas analíticas do terminal."""
from __future__ import annotations

import importlib

import duckdb

from .util import log

# Cada módulo expõe build(con). A ordem importa: os cruzamentos de entidades
# dependem das tabelas de companhias e de demonstrações.
STAGES = ("fin", "mercado", "empresas", "auditoria", "documentos", "fundos", "deals", "privadas", "entidades")


def run(con: duckdb.DuckDBPyConnection, only: list[str] | None = None) -> None:
    for name in STAGES:
        if only and name not in only:
            continue
        try:
            mod = importlib.import_module(f".{name}", __package__)
        except ModuleNotFoundError as err:
            if err.name != f"{__package__}.{name}":
                raise
            continue
        log(f"build: {name}")
        mod.build(con)
