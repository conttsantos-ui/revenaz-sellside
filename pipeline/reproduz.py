"""Confere que a geração é reprodutível: os mesmos arquivos de entrada têm de dar sempre os mesmos arquivos de saída.

Gera duas vezes em pastas de trabalho e compara byte a byte tudo o que iria para ``app/data`` (de ``meta.json`` fica
de fora só a hora da geração). A segunda geração muda o que não pode mudar o resultado: roda com 3 linhas de execução
em vez de 1 e recebe a carga embaralhada, isto é, as mesmas linhas em outra ordem em cada arquivo Parquet e em cada
tabela que a carga grava no banco. Toda escolha sem critério de desempate, toda ordenação com empate e toda soma que
depende da ordem das parcelas aparece aqui como arquivo diferente.

    python -m pipeline.reproduz            # build + export sobre a carga que já está em data/warehouse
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

import duckdb

from . import config
from .util import log

LINHAS = (1, 3)
SEMENTE = 7919


def embaralha(origem: Path, destino: Path, semente: int = SEMENTE) -> int:
    """Copia a carga de ``origem`` para ``destino`` com as linhas de cada Parquet em outra ordem; devolve quantos.

    A ordem nova é uma permutação fixa, que depende só de ``semente`` e da posição da linha: o conjunto de linhas de
    cada arquivo continua o mesmo. Os demais arquivos são copiados como estão; o banco, os temporários e as pastas de
    trabalho desta conferência ficam de fora.
    """
    destino.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit='8GB'")
    con.execute(f"SET temp_directory='{destino / 'tmp'}'")
    feitos = 0
    try:
        for arq in sorted(p for p in origem.rglob("*") if p.is_file()):
            rel = arq.relative_to(origem)
            if rel.parts[0] == "tmp" or rel.parts[0].startswith("reproduz-") or arq.suffix in (".duckdb", ".wal"):
                continue
            alvo = destino / rel
            alvo.parent.mkdir(parents=True, exist_ok=True)
            if arq.suffix != ".parquet":
                shutil.copy2(arq, alvo)
                continue
            con.execute(f"COPY (SELECT * EXCLUDE (file_row_number) FROM read_parquet('{arq}', file_row_number = true) "
                        f"ORDER BY hash(file_row_number + {int(semente)})) TO '{alvo}' (FORMAT parquet)")
            feitos += 1
    finally:
        con.close()
    shutil.rmtree(destino / "tmp", ignore_errors=True)
    return feitos


def embaralha_tabelas(base: Path, semente: int = SEMENTE) -> int:
    """Regrava cada tabela do banco com as mesmas linhas em outra ordem; devolve quantas.

    Serve às tabelas que a carga grava direto no banco (BNDES e séries macroeconômicas); as do build são refeitas
    de qualquer maneira.
    """
    con = duckdb.connect(str(base))
    try:
        tabelas = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_type = 'BASE TABLE' ORDER BY 1").fetchall()]
        for nome in tabelas:
            con.execute(f'CREATE OR REPLACE TABLE "{nome}" AS '
                        f'SELECT * FROM "{nome}" ORDER BY hash(rowid + {int(semente)})')
        return len(tabelas)
    finally:
        con.close()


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


def gera(pasta: Path, linhas: int, carga: bool, semente: int | None = None) -> Path:
    """Uma geração completa em ``pasta``; devolve a pasta com os arquivos que iriam para ``app/data``.

    Com ``semente``, o build recebe a carga embaralhada: arquivos Parquet e tabelas que a carga grava no banco.
    """
    saida = pasta / "data"
    saida.mkdir(parents=True)
    env = {**os.environ, "RVZ_APP_DATA": str(saida), "RVZ_THREADS": str(linhas)}

    def roda(etapa: str, carga_em: Path, base: Path) -> None:
        subprocess.run([sys.executable, "-m", "pipeline", etapa], check=True, cwd=config.ROOT,
                       env=env | {"RVZ_WAREHOUSE": str(carga_em), "RVZ_DB": str(base)})

    origem, base = config.WAREHOUSE, config.DB
    if carga:
        origem = pasta / ("carga" if semente is not None else "warehouse")
        base = origem / "terminal.duckdb"
        roda("load", origem, base)
    if semente is not None:
        destino = pasta / "warehouse"
        arquivos = embaralha(origem, destino, semente)
        shutil.copy2(base, destino / "terminal.duckdb")
        tabelas = embaralha_tabelas(destino / "terminal.duckdb", semente)
        log(f"reproduz: carga embaralhada ({arquivos} arquivos Parquet e {tabelas} tabelas do banco)")
        origem, base = destino, destino / "terminal.duckdb"
    elif not carga:
        shutil.copy2(base, pasta / "terminal.duckdb")
        base = pasta / "terminal.duckdb"
    for etapa in ("build", "export"):
        roda(etapa, origem, base)
    return saida


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pipeline.reproduz", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--carga", action="store_true", help="refaz também a carga a partir de data/raw")
    parser.add_argument("--manter", action="store_true", help="não apaga as pastas de trabalho")
    parser.add_argument("--semente", type=int, default=SEMENTE,
                        help="muda a ordem em que a segunda geração recebe as linhas da carga")
    args = parser.parse_args(argv)
    if not args.carga and not config.DB.exists():
        log("reproduz: não há base gerada; rode `python -m pipeline load build` antes, ou use --carga")
        return 2
    config.WAREHOUSE.mkdir(parents=True, exist_ok=True)
    trabalho = Path(tempfile.mkdtemp(prefix="reproduz-", dir=config.WAREHOUSE))
    try:
        resumos = []
        for n, linhas in enumerate(LINHAS):
            semente = args.semente if n else None
            log(f"reproduz: gerando com {linhas} linha(s) de execução" + (", carga embaralhada" if n else ""))
            resumos.append(resumo(gera(trabalho / f"linhas{linhas}", linhas, args.carga, semente)))
        dif = diferencas(*resumos)
        etapas = ("load, build e export" if args.carga else "build e export") + ", com a carga embaralhada na segunda"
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
