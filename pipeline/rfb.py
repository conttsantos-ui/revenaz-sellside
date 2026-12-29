"""Receita Federal — Cadastro Nacional da Pessoa Jurídica (dados abertos).

A Receita publica todo mês o cadastro completo de CNPJs num compartilhamento
público (WebDAV anônimo). São três grupos de dez arquivos cada:

- ``Empresas``           razão social, natureza jurídica, capital social, porte;
- ``Estabelecimentos``   matriz e filiais: situação, CNAE, endereço, início de atividade;
- ``Socios``             quadro de sócios e administradores.

O terminal usa o cadastro para o universo de empresas fechadas (o que a CVM não
cobre), para dar nome e setor a qualquer CNPJ citado em outras bases e para
ligar fundos e companhias às sociedades em que aparecem como sócios.

Particularidades do arquivo: sem cabeçalho, ``;`` como separador, todos os campos
entre aspas, ISO-8859-1, datas ``AAAAMMDD``, capital com vírgula decimal. O CPF
de sócios pessoa física já vem mascarado pela Receita e não é carregado aqui.
Desde 2026-08 o documento de sócio pessoa jurídica traz só os 8 dígitos da raiz.
"""
from __future__ import annotations

import os
import re
import shutil
import time
import urllib.parse as up
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import requests

from . import config
from .util import log, unzip

TOKEN = "gn672Ad4CF8N6TK"
HOST = "https://arquivos.receitafederal.gov.br"
DAV = f"/public.php/dav/files/{TOKEN}"
CNPJ_DIR = "Dados/Cadastros/CNPJ"
LUCRO_REAL = "Dados/Obrigacoes_Acessorias/ECF/entidades-lucro-real.zip"

RAW = config.RAW / "rfb"
OUT = config.WAREHOUSE / "rfb"
GROUPS = ("Empresas", "Estabelecimentos", "Socios")
LOOKUPS = ("Cnaes", "Municipios", "Naturezas", "Qualificacoes", "Motivos", "Paises")
EXPECTED = [f"{g}{i}.zip" for g in GROUPS for i in range(10)] + [f"{name}.zip" for name in LOOKUPS]

_NS = {"d": "DAV:"}
_BODY = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:getcontentlength/>'
         "<d:resourcetype/></d:prop></d:propfind>")


def _http() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = config.USER_AGENT
    return s


def propfind(rel: str) -> list[tuple[str, bool, int]]:
    """Lista uma pasta do compartilhamento: (nome, é pasta, tamanho em bytes)."""
    url = HOST + DAV + "/" + up.quote(rel.strip("/")) + "/"
    last = ""
    for attempt in range(4):
        try:
            r = _http().request("PROPFIND", url, data=_BODY, timeout=120,
                                headers={"Depth": "1", "Content-Type": "application/xml"})
            if r.status_code == 207:
                break
            last = f"HTTP {r.status_code}"
            if r.status_code in (401, 403, 404, 407):
                raise RuntimeError(f"rfb: {rel}: {last}")
        except requests.exceptions.RequestException as err:
            last = repr(err)[:160]
        time.sleep(3 * (attempt + 1))
    else:
        raise RuntimeError(f"rfb: não foi possível listar {rel}: {last}")
    base = (DAV + "/" + rel.strip("/")).rstrip("/")
    out = []
    for resp in ET.fromstring(r.content).findall("d:response", _NS):
        href = up.unquote(resp.find("d:href", _NS).text).rstrip("/")
        if href == base:
            continue
        prop = resp.find("d:propstat/d:prop", _NS)
        is_dir = prop.find("d:resourcetype/d:collection", _NS) is not None
        size = prop.findtext("d:getcontentlength", default="0", namespaces=_NS)
        out.append((href.rsplit("/", 1)[-1], is_dir, int(size or 0)))
    return out


def snapshot() -> tuple[str, dict[str, int]]:
    """Mês mais recente que já tem todos os arquivos (a Receita sobe o mês aos poucos)."""
    months = sorted(name for name, is_dir, _ in propfind(CNPJ_DIR) if is_dir and re.fullmatch(r"\d{4}-\d{2}", name))
    for month in reversed(months[-4:]):
        files = {name: size for name, is_dir, size in propfind(f"{CNPJ_DIR}/{month}") if not is_dir}
        if all(files.get(name, 0) > 0 for name in EXPECTED):
            return month, {name: files[name] for name in EXPECTED}
    raise RuntimeError("rfb: nenhum mês recente está completo no compartilhamento da Receita")


def _get(rel: str, dest: Path, size: int | None) -> bool:
    """Baixa com retomada (os arquivos grandes levam perto de uma hora cada)."""
    if dest.exists() and (size is None or dest.stat().st_size == size):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    url = HOST + DAV + "/" + up.quote(rel)
    last = ""
    for attempt in range(12):
        have = tmp.stat().st_size if tmp.exists() else 0
        if size is not None and have == size:
            break
        try:
            headers = {"Range": f"bytes={have}-"} if have else {}
            with _http().get(url, stream=True, timeout=180, headers=headers) as r:
                if have and r.status_code != 206:      # o servidor ignorou a retomada: recomeça
                    have = 0
                r.raise_for_status()
                if "html" in r.headers.get("Content-Type", ""):
                    raise RuntimeError("resposta em HTML no lugar do arquivo")
                with open(tmp, "ab" if have else "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
            if size is None or tmp.stat().st_size == size:
                break
            last = f"tamanho {tmp.stat().st_size} de {size}"
        except Exception as err:  # conexão cortada: retoma de onde parou
            last = repr(err)[:160]
        time.sleep(min(60, 5 * (attempt + 1)))
    else:
        raise RuntimeError(f"rfb: falha ao baixar {rel}: {last}")
    os.replace(tmp, dest)
    return True


def current() -> Path | None:
    """Pasta do mês baixado mais recente que está completo em disco."""
    for folder in sorted((p for p in RAW.glob("20??-??") if p.is_dir()), reverse=True):
        if all((folder / name).exists() for name in EXPECTED):
            return folder
    return None


def _get_range(rel: str, piece: Path, start: int, end: int) -> None:
    """Baixa os bytes ``start..end`` de um arquivo para ``piece``, retomando o que já houver."""
    want = end - start + 1
    url = HOST + DAV + "/" + up.quote(rel)
    last = ""
    for attempt in range(12):
        have = piece.stat().st_size if piece.exists() else 0
        if have > want:
            piece.unlink()
            have = 0
        if have == want:
            return
        try:
            headers = {"Range": f"bytes={start + have}-{end}"}
            with _http().get(url, stream=True, timeout=180, headers=headers) as r:
                if r.status_code != 206:
                    raise RuntimeError(f"HTTP {r.status_code} num pedido de intervalo")
                with open(piece, "ab") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
        except Exception as err:
            last = repr(err)[:160]
        time.sleep(min(60, 5 * (attempt + 1)))
    if not (piece.exists() and piece.stat().st_size == want):
        raise RuntimeError(f"rfb: falha ao baixar {rel} ({start}-{end}): {last}")


# Arquivos acima disto são baixados em pedaços: cada conexão rende pouco, e o maior arquivo
# (2,3 GB) sozinho numa conexão levaria perto de uma hora com as outras ociosas.
PIECE = 400 << 20


def download(force: bool = False) -> None:
    try:
        month, files = snapshot()
    except RuntimeError as err:
        log(str(err))
        return
    folder = RAW / month
    folder.mkdir(parents=True, exist_ok=True)
    if force:
        for name in files:
            (folder / name).unlink(missing_ok=True)
    total = sum(files.values())
    missing = [n for n, size in files.items() if not ((folder / n).exists() and (folder / n).stat().st_size == size)]
    log(f"rfb: cadastro de {month}, {total / 1e9:.1f} GB em {len(files)} arquivos; faltam {len(missing)}")

    # Tarefas: (tamanho, nome, início, fim) para pedaços; (tamanho, nome, None, None) para arquivo inteiro.
    tasks, pieces = [], {}
    for name in missing:
        size = files[name]
        whole = (folder / (name + ".part")).exists()   # começou inteiro numa rodada anterior: segue assim
        if size <= 2 * PIECE or whole:
            tasks.append((size, name, None, None))
            continue
        cuts = list(range(0, size, PIECE))
        pieces[name] = [folder / f"{name}.p{i:02d}" for i in range(len(cuts))]
        for i, start in enumerate(cuts):
            end = min(start + PIECE, size) - 1
            tasks.append((end - start + 1, name, start, end))

    def one(task) -> None:
        size, name, start, end = task
        rel = f"{CNPJ_DIR}/{month}/{name}"
        t0 = time.time()
        if start is None:
            if _get(rel, folder / name, size):
                log(f"rfb: {name} ({size / 1e6:.0f} MB) em {time.time() - t0:.0f}s")
        else:
            _get_range(rel, pieces[name][start // PIECE], start, end)

    with ThreadPoolExecutor(max_workers=config.RFB_CONNECTIONS) as pool:
        list(pool.map(one, sorted(tasks, reverse=True)))
    for name, parts in pieces.items():
        tmp = folder / (name + ".join")
        with open(tmp, "wb") as out:
            for part in parts:
                with open(part, "rb") as src:
                    shutil.copyfileobj(src, out, 1 << 22)
        if tmp.stat().st_size != files[name]:
            raise RuntimeError(f"rfb: {name} ficou com tamanho diferente do esperado")
        os.replace(tmp, folder / name)
        for part in parts:
            part.unlink()
        log(f"rfb: {name} ({files[name] / 1e6:.0f} MB) em {len(parts)} pedaços")
    try:
        _get(LUCRO_REAL, RAW / "entidades-lucro-real.zip", None)
    except RuntimeError as err:
        log(str(err))
    log(f"rfb: {len(missing)} arquivo(s) baixado(s)")


# --------------------------------------------------------------------------- carga

EMPRESA = ["cnpj_basico", "razao_social", "natureza", "qualif_responsavel", "capital", "porte", "ente"]
ESTABELECIMENTO = [
    "cnpj_basico", "cnpj_ordem", "cnpj_dv", "matriz_filial", "nome_fantasia", "situacao", "dt_situacao",
    "motivo", "cidade_exterior", "pais", "dt_inicio", "cnae", "cnae_secundarios", "tipo_logradouro",
    "logradouro", "numero", "complemento", "bairro", "cep", "uf", "municipio", "ddd1", "telefone1", "ddd2",
    "telefone2", "ddd_fax", "fax", "email", "situacao_especial", "dt_situacao_especial",
]
SOCIO = ["cnpj_basico", "tipo", "nome", "documento", "qualificacao", "dt_entrada", "pais", "cpf_representante",
         "nome_representante", "qualif_representante", "faixa_etaria"]

# Naturezas jurídicas que são inscrições de pessoas físicas (empresário individual, produtor rural,
# candidato, contribuinte individual...). Ficam fora: não são alvo de M&A e a razão social é o nome da pessoa.
NATUREZAS_PF = "natureza = 2135 OR natureza BETWEEN 4000 AND 4999"

_DATE = "CAST(try_strptime({c}, '%Y%m%d') AS DATE)"


def _csv(path: Path, cols: list[str]) -> str:
    """Expressão ``read_csv`` para um arquivo da Receita já convertido para UTF-8."""
    spec = ", ".join(f"'{c}': 'VARCHAR'" for c in cols)
    return (f"read_csv('{path}', header=false, delim=';', quote='\"', escape='\"', auto_detect=false, "
            f"nullstr='', ignore_errors=true, columns={{{spec}}})")


def _each(folder: Path, prefix: str, out: Path):
    """Extrai um zip por vez (os dez de um grupo somam até 17 GB) e apaga o CSV depois de usado."""
    out.mkdir(parents=True, exist_ok=True)
    tmp = RAW / "tmp"
    for zpath in sorted(folder.glob(f"{prefix}*.zip")):
        target = out / f"{zpath.stem}.parquet"
        if target.exists() and target.stat().st_mtime >= zpath.stat().st_mtime:
            continue
        shutil.rmtree(tmp, ignore_errors=True)
        (csv,) = unzip(zpath, tmp, encoding="latin-1")
        try:
            yield csv, target
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def _copy(con: duckdb.DuckDBPyConnection, sql: str, target: Path) -> int:
    part = target.with_suffix(".part")
    con.execute(f"COPY ({sql}) TO '{part}' (FORMAT parquet, COMPRESSION zstd)")
    os.replace(part, target)
    return con.execute(f"SELECT count(*) FROM '{target}'").fetchone()[0]


def _lookup(con, folder: Path, name: str, target: Path) -> None:
    if target.exists() and target.stat().st_mtime >= (folder / f"{name}.zip").stat().st_mtime:
        return
    tmp = RAW / "tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    (csv,) = unzip(folder / f"{name}.zip", tmp, encoding="latin-1")
    _copy(con, f"SELECT codigo, descricao FROM {_csv(csv, ['codigo', 'descricao'])}", target)
    shutil.rmtree(tmp, ignore_errors=True)


def load(con: duckdb.DuckDBPyConnection) -> None:
    folder = current()
    if folder is None:
        log("rfb: cadastro incompleto em disco; rode `fetch --only rfb` antes")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "snapshot.txt").write_text(folder.name, encoding="utf-8")
    for name in LOOKUPS:
        _lookup(con, folder, name, OUT / f"{name.lower()}.parquet")

    n = 0
    for csv, target in _each(folder, "Empresas", OUT / "empresa"):
        n += _copy(con, f"""
            SELECT cnpj_basico, razao_social, natureza, capital, porte FROM (
                SELECT cnpj_basico, trim(razao_social) AS razao_social, try_cast(natureza AS INTEGER) AS natureza,
                       try_cast(replace(capital, ',', '.') AS DOUBLE) AS capital, try_cast(porte AS TINYINT) AS porte
                FROM {_csv(csv, EMPRESA)}
            ) WHERE NOT ({NATUREZAS_PF}) AND length(cnpj_basico) = 8
        """, target)
    if n:
        log(f"rfb: {n:,} empresas (sem inscrições de pessoa física)")

    # Estabelecimentos: fica o que descreve a empresa (situação, atividade, município); contato e endereço
    # de rua não são carregados. Só estabelecimentos das empresas mantidas acima.
    n = 0
    for csv, target in _each(folder, "Estabelecimentos", OUT / "estabelecimento"):
        n += _copy(con, f"""
            SELECT e.cnpj_basico, e.cnpj_ordem, e.cnpj_dv, e.matriz_filial = '1' AS matriz,
                   trim(e.nome_fantasia) AS nome_fantasia, try_cast(e.situacao AS TINYINT) AS situacao,
                   {_DATE.format(c='e.dt_situacao')} AS dt_situacao, try_cast(e.motivo AS SMALLINT) AS motivo,
                   {_DATE.format(c='e.dt_inicio')} AS dt_inicio, try_cast(e.cnae AS INTEGER) AS cnae,
                   CASE WHEN e.matriz_filial = '1' THEN e.cnae_secundarios END AS cnae_secundarios,
                   e.uf, try_cast(e.municipio AS INTEGER) AS municipio, e.cidade_exterior, e.pais,
                   trim(e.situacao_especial) AS situacao_especial,
                   {_DATE.format(c='e.dt_situacao_especial')} AS dt_situacao_especial
            FROM {_csv(csv, ESTABELECIMENTO)} e
            WHERE e.cnpj_basico IN (SELECT cnpj_basico FROM '{OUT}/empresa/*.parquet')
        """, target)
    if n:
        log(f"rfb: {n:,} estabelecimentos")

    # Sócios: o CPF (já mascarado pela Receita), o representante legal e a faixa etária não são carregados.
    n = 0
    for csv, target in _each(folder, "Socios", OUT / "socio"):
        n += _copy(con, f"""
            SELECT s.cnpj_basico, try_cast(s.tipo AS TINYINT) AS tipo, trim(s.nome) AS nome,
                   CASE WHEN s.tipo = '1' THEN regexp_replace(s.documento, '[^0-9]', '', 'g') END AS cnpj_socio,
                   try_cast(s.qualificacao AS SMALLINT) AS qualificacao,
                   {_DATE.format(c='s.dt_entrada')} AS dt_entrada, s.pais
            FROM {_csv(csv, SOCIO)} s
            WHERE s.cnpj_basico IN (SELECT cnpj_basico FROM '{OUT}/empresa/*.parquet')
        """, target)
    if n:
        log(f"rfb: {n:,} sócios e administradores")

    lr = RAW / "entidades-lucro-real.zip"
    target = OUT / "lucro_real.parquet"
    if lr.exists() and not (target.exists() and target.stat().st_mtime >= lr.stat().st_mtime):
        tmp = RAW / "tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        (csv,) = unzip(lr, tmp, encoding=None)
        rows = _copy(con, f"""
            SELECT left(lpad(regexp_replace(CAST(cnpj AS VARCHAR), '[^0-9]', '', 'g'), 14, '0'), 8) AS cnpj_basico,
                   max(try_cast(ano AS INTEGER)) AS ano
            FROM read_csv('{csv}', header=true, all_varchar=true)
            WHERE lower(forma_de_tributacao) LIKE '%real%'
            GROUP BY 1
        """, target)
        shutil.rmtree(tmp, ignore_errors=True)
        log(f"rfb: {rows:,} empresas no lucro real (ECF)")
