"""Linha de comando do pipeline: ``python -m pipeline <etapa> [...]``.

Etapas, na ordem em que ``all`` as executa:

    fetch      baixa o que mudou nas fontes públicas
    load       converte os arquivos brutos em Parquet (warehouse)
    build      padroniza demonstrações, calcula métricas e cruza entidades
    export     grava os arquivos estáticos lidos pelo terminal (app/data)
"""
from __future__ import annotations

import argparse
import importlib
import os
import sys
import time

import duckdb

from . import config
from .util import log

# Cada fonte é um módulo com download()/load(); as opcionais só rodam se existirem
# e podem ser escolhidas com --only.
SOURCES = ("cvm", "cvm_fundos", "cvm_cda", "cade", "bndes", "macro", "b3", "rfb")


def connect() -> duckdb.DuckDBPyConnection:
    config.WAREHOUSE.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(config.DB))
    con.execute("SET memory_limit='10GB'")
    con.execute(f"SET temp_directory='{config.WAREHOUSE / 'tmp'}'")
    con.execute("SET preserve_insertion_order=false")
    # RVZ_THREADS limita as linhas de execução (máquina com pouca memória). O resultado não pode depender disso:
    # todo desempate tem critério escrito, e gerar a base com números diferentes de linhas é como se confere.
    threads = os.environ.get("RVZ_THREADS", "")
    if threads.isdigit() and int(threads) > 0:
        con.execute(f"SET threads = {int(threads)}")
    return con


def _modules(only: list[str] | None):
    for name in SOURCES:
        if only and name not in only:
            continue
        try:
            yield name, importlib.import_module(f".{name}", __package__)
        except ModuleNotFoundError as err:
            if err.name != f"{__package__}.{name}":
                raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pipeline", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("steps", nargs="+", choices=["fetch", "load", "build", "export", "all"])
    parser.add_argument("--only", nargs="*",
                        help=f"restringe fetch/load a estas fontes ({', '.join(SOURCES)}), build a estes estágios "
                             "ou export a estas seções")
    parser.add_argument("--force", action="store_true", help="baixa de novo mesmo sem mudança na fonte")
    args = parser.parse_args(argv)

    steps = ["fetch", "load", "build", "export"] if "all" in args.steps else args.steps
    started = time.time()
    con = None  # o download não abre o banco: dá para baixar uma fonte enquanto outra etapa roda
    for step in steps:
        t0 = time.time()
        log(f"== {step}")
        if step == "fetch":
            for name, mod in _modules(args.only):
                mod.download(force=args.force)
            continue
        con = con or connect()
        if step == "load":
            for name, mod in _modules(args.only):
                mod.load(con)
        elif step == "build":
            from . import build
            build.run(con, args.only)
        elif step == "export":
            from . import export
            export.run(con, args.only)
        log(f"== {step} concluído em {time.time() - t0:.0f}s")
    log(f"pipeline concluído em {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
