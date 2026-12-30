"""Confere que a geração é reprodutível: os mesmos arquivos de entrada têm de dar sempre os mesmos arquivos de saída.

Gera duas vezes em pastas de trabalho, uma com 1 e outra com 3 linhas de execução, e compara byte a byte tudo o que
iria para ``app/data`` (de ``meta.json`` fica de fora só a hora da geração). Com várias linhas de execução o DuckDB
entrega as linhas em ordem diferente a cada vez: toda escolha sem critério de desempate, e toda ordenação com empate,
aparece aqui como arquivo diferente.

    python -m pipeline.reproduz            # build + export sobre os Parquet que já estão em data/warehouse
    python -m pipeline.reproduz --carga    # refaz também a carga (load) a partir de data/raw: demora e pede disco

Nada toca a base nem os arquivos reais. Sai com código 1 e a lista do que diferiu quando as duas gerações não são
iguais; ``--manter`` deixa as pastas de trabalho para investigar.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config
from .util import log

LINHAS = (1, 3)


def resumo(pasta: Path) -> dict[str, str]:
    """Caminho → hash de cada arquivo gerado. Em ``meta.json`` a hora da geração não conta."""
    out: dict[str, str] = {}
    for arq in sorted(p for p in pasta.rglob("*") if p.is_file()):
        dados = arq.read_bytes()
        if arq.parent == pasta and arq.name == "meta.json":
            meta = json.loads(dados)
            meta.pop("gerado_em", None)
            dados = json.dumps(meta, sort_keys=True, ensure_ascii=False).encode()
        out[arq.relative_to(pasta).as_posix()] = hashlib.sha256(dados).hexdigest()
    return out


def diferencas(a: dict[str, str], b: dict[str, str]) -> list[str]:
    """Arquivos que diferem entre duas gerações, ou que só existem numa delas."""
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))


def gera(pasta: Path, linhas: int, carga: bool) -> Path:
    """Uma geração completa em ``pasta``; devolve a pasta com os arquivos que iriam para ``app/data``."""
    saida = pasta / "data"
    saida.mkdir(parents=True)
    env = {**os.environ, "RVZ_APP_DATA": str(saida), "RVZ_THREADS": str(linhas)}
    if carga:
        env |= {"RVZ_WAREHOUSE": str(pasta / "warehouse"), "RVZ_DB": str(pasta / "warehouse" / "terminal.duckdb")}
    else:
        shutil.copy2(config.DB, pasta / "terminal.duckdb")
        env |= {"RVZ_DB": str(pasta / "terminal.duckdb")}
    for etapa in (("load",) if carga else ()) + ("build", "export"):
        subprocess.run([sys.executable, "-m", "pipeline", etapa], check=True, env=env, cwd=config.ROOT)
    return saida


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pipeline.reproduz", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--carga", action="store_true", help="refaz também a carga a partir de data/raw")
    parser.add_argument("--manter", action="store_true", help="não apaga as pastas de trabalho")
    args = parser.parse_args(argv)
    if not args.carga and not config.DB.exists():
        log("reproduz: não há base gerada; rode `python -m pipeline load build` antes, ou use --carga")
        return 2
    config.WAREHOUSE.mkdir(parents=True, exist_ok=True)
    trabalho = Path(tempfile.mkdtemp(prefix="reproduz-", dir=config.WAREHOUSE))
    try:
        resumos = []
        for linhas in LINHAS:
            log(f"reproduz: gerando com {linhas} linha(s) de execução")
            resumos.append(resumo(gera(trabalho / f"linhas{linhas}", linhas, args.carga)))
        dif = diferencas(*resumos)
        etapas = "load, build e export" if args.carga else "build e export"
        if not dif:
            log(f"reproduz: {len(resumos[0])} arquivos iguais nas duas gerações ({etapas})")
            return 0
        log(f"reproduz: {len(dif)} de {len(resumos[0])} arquivos diferem entre as duas gerações ({etapas}):")
        for nome in dif[:40]:
            log(f"  {nome}")
        if len(dif) > 40:
            log(f"  e mais {len(dif) - 40}")
        return 1
    finally:
        if args.manter:
            log(f"reproduz: pastas de trabalho em {trabalho}")
        else:
            shutil.rmtree(trabalho, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
