"""Cotações oficiais da B3: a série histórica diária do mercado à vista (arquivo COTAHIST).

A B3 publica um arquivo por ano, atualizado a cada pregão, com um registro de 245 posições por papel e
dia. Daqui saem o fechamento oficial, a cotação média ponderada, o volume e a faixa de preços que o
terminal usa no lugar do fechamento de fim de mês inferido das carteiras de fundos.

Entram só as ações, units e BDRs de companhias do mercado à vista (TPMERC 010) negociados em lote-padrão:
CODBDI 02, os códigos que a B3 usa para a mesma ação quando a companhia está em situação especial (05
sancionada, 06 concordatária, 07 recuperação extrajudicial, 08 recuperação judicial, 09 administração
especial, 11 intervenção) e 35, onde ficam os BDRs com especificação DR1, DR2 e DR3. Opções, termo,
fracionário, fundos, direitos, bônus de subscrição, BDRs de empresas e de ETFs do exterior (34 e 36) e
leilões ficam de fora. Os preços vêm como foram negociados, sem ajuste por proventos nem por grupamento
ou desdobramento; quem usa uma janela de datas precisa tratar a quebra (``resumo``).

Conferido contra o arquivo de 2026 baixado em 30/12/2026: registros de 245 posições, rodapé com o total de
registros de cotação, preços e volume com duas casas implícitas, e a marca de evento na especificação
("ON  EG  NM" no dia do grupamento). Um nome com letra acentuada vem em UTF-8 e ocupa um byte a mais: a
linha é decodificada antes de ser cortada.

Leiaute do registro de cotação (posições do documento da B3, a contar de 1):

    01-02 TIPREG "01"      03-10 data do pregão      11-12 CODBDI        13-24 CODNEG
    25-27 TPMERC           28-39 NOMRES              40-49 ESPECI        57-69 PREABE
    70-82 PREMAX           83-95 PREMIN              96-108 PREMED       109-121 PREULT
    148-152 TOTNEG         153-170 QUATOT            171-188 VOLTOT      211-217 FATCOT
    231-242 CODISI

Preços e volume têm duas casas decimais implícitas; o preço é por lote de FATCOT ações (1 hoje em dia).

Saída: ``data/warehouse/b3/cotahist_AAAA.parquet``.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import os
import time
import zipfile
from pathlib import Path

import duckdb
import requests

from . import config
from .util import log, session

RAW = config.RAW / "b3"
OUT = config.WAREHOUSE / "b3"
URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{ano}.ZIP"
MAX_AGE_HOURS = 12
LINE = 245
# CODBDI do lote-padrão de ações: o normal, os de companhias em situação especial (a ação é a mesma) e o dos BDRs
# de companhias (especificação DR1, DR2, DR3). O texto completa a frase "companhia ...", quando há o que dizer.
BDI = {"02": "lote-padrão", "05": "sancionada", "06": "concordatária", "07": "em recuperação extrajudicial",
       "08": "em recuperação judicial", "09": "em regime de administração especial temporária", "11": "sob intervenção",
       "35": "BDR"}
BDI_NORMAL = frozenset({"02", "35"})      # categorias sem nada de especial a dizer sobre a companhia
BDI_BYTES = frozenset(k.encode() for k in BDI)
MERCADO_A_VISTA = "010"
MIN_DIAS_DO_ANO_ANTERIOR = 15     # o arquivo do ano anterior só é baixado se cobrir mais que isso da janela de um ano

COLS = ["dt", "ticker", "nome", "especi", "abertura", "maxima", "minima", "media", "fechamento",
        "negocios", "quantidade", "volume", "isin", "bdi"]

# Janelas do resumo
DIAS_MEDIA = 90                   # dias corridos da cotação média (Lei 6.404, art. 256, II, a)
PREGOES_GIRO = (21, 63)           # pregões do giro médio: cerca de um e de três meses
DIAS_FAIXA = 365                  # faixa de preços de 52 semanas
SALTO = math.log(1.6)             # variação entre dois fechamentos seguidos (+60% ou -37,5%) que merece aviso
# Eventos que mudam a quantidade de ações e deixam os preços de antes fora de base: G grupamento, B bonificação
# (é também como a B3 marca o desdobramento). Dividendo (D), juros (J), rendimento ou restituição (R), subscrição (S)
# e cisão (C) mexem no preço sem mudar a base: não reiniciam a janela.
EVENTOS_DE_BASE = frozenset("GB")
EVENTO_NOME = {"G": "grupamento", "B": "bonificação ou desdobramento", "BG": "bonificação e grupamento"}


class Recusado(RuntimeError):
    """A B3 recusou o pedido (4xx): não se insiste."""


def anos(hoje: dt.date | None = None) -> list[int]:
    """Arquivos anuais que cobrem os últimos doze meses; o do ano anterior só se cobrir um trecho relevante."""
    hoje = hoje or dt.date.today()
    inicio = hoje - dt.timedelta(days=DIAS_FAIXA)
    out = [hoje.year]
    if inicio.year < hoje.year and (dt.date(hoje.year, 1, 1) - inicio).days > MIN_DIAS_DO_ANO_ANTERIOR:
        out.insert(0, inicio.year)
    return out


def _baixar(url: str, dest: Path, *, force: bool) -> bool:
    """Um pedido por arquivo; resposta 4xx encerra sem nova tentativa, falha de rede tenta mais duas vezes."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force and time.time() - dest.stat().st_mtime < MAX_AGE_HOURS * 3600:
        return False
    last: Exception | None = None
    for attempt in range(3):
        try:
            tmp = dest.with_suffix(dest.suffix + ".part")
            with session().get(url, stream=True, timeout=180) as r:
                if 400 <= r.status_code < 500:
                    raise Recusado(f"a B3 respondeu {r.status_code} a {url}")
                r.raise_for_status()
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
            os.replace(tmp, dest)
            return True
        except Recusado:
            raise
        except (requests.RequestException, OSError) as err:
            last = err
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"falha ao baixar {url}: {last}")


def download(force: bool = False) -> None:
    for ano in anos():
        dest = RAW / f"COTAHIST_A{ano}.ZIP"
        try:
            got = _baixar(URL.format(ano=ano), dest, force=force)
        except RuntimeError as err:
            # Fonte opcional: recusa da B3 ou rede que não a alcança não derrubam o resto do pipeline.
            log(f"b3: {err}; sem cotações diárias novas nesta rodada (valem as de fim de mês da CVM e o que já foi baixado)")
            return
        log(f"b3: COTAHIST {ano} {'baixado' if got else 'em dia'} ({dest.stat().st_size / 1e6:.0f} MB)")


# ---------------------------------------------------------------------------------------- leitura

def parse_line(line: str) -> tuple | None:
    """
    Um registro de cotação do lote-padrão à vista → (data, código, nome, especificação, abertura, máxima,
    mínima, média, fechamento, negócios, quantidade, volume em reais, ISIN, CODBDI). None para o que não
    entra: cabeçalho, rodapé, outros mercados, registro de tamanho errado ou com campo numérico ilegível.
    """
    line = line.rstrip("\r\n")
    if len(line) != LINE or line[0:2] != "01" or line[10:12] not in BDI or line[24:27] != MERCADO_A_VISTA:
        return None
    try:
        day = dt.date(int(line[2:6]), int(line[6:8]), int(line[8:10]))
        fator = int(line[210:217])
        if fator <= 0:
            return None
        px = [int(line[a:b]) / 100 / fator for a, b in ((56, 69), (69, 82), (82, 95), (95, 108), (108, 121))]
        negocios, quantidade, volume = int(line[147:152]), int(line[152:170]), int(line[170:188]) / 100
    except ValueError:
        return None
    ticker = line[12:24].strip()
    if not ticker or px[4] <= 0:
        return None
    return (day, ticker, line[27:39].strip(), line[39:49].strip(), *px, negocios, quantidade, volume,
            line[230:242].strip(), line[10:12])


def marca(especi: str | None) -> str:
    """
    Letras do evento que a B3 anota na especificação do papel, nas posições 5 a 7: "ON  EG  NM" → "G",
    "PN  EDJ N2" → "DJ", "ON      NM" → "". A marca aparece no primeiro pregão "ex" e fica por alguns pregões.
    """
    m = (especi or "")[4:7].strip()
    return m[1:] if 2 <= len(m) <= 3 and m[0] == "E" and m[1:].isalpha() and m[1:].isupper() else ""


def _decode(raw: bytes) -> str:
    """O arquivo vem em UTF-8 (nome com acento ocupa dois bytes); os antigos, em Latin-1."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def read_cotahist(zip_path: Path):
    """
    Percorre os registros de cotação de um COTAHIST compactado. Devolve (linhas, total do rodapé, registros
    lidos); ``read_cotahist.descartados`` guarda quantos registros do lote-padrão à vista não puderam ser lidos.
    """
    rows: list[tuple] = []
    trailer = None
    seen = 0
    read_cotahist.descartados = 0
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.upper().endswith(".TXT")]
        if len(names) != 1:
            raise RuntimeError(f"{zip_path.name}: esperava um arquivo de texto, achei {len(names)}")
        with z.open(names[0]) as fh:
            for raw in fh:
                kind = raw[0:2]
                if kind == b"01":
                    seen += 1
                    if raw[10:12] in BDI_BYTES and raw[24:27] == b"010":   # filtro barato antes de decodificar
                        row = parse_line(_decode(raw))
                        if row:
                            rows.append(row)
                        else:
                            read_cotahist.descartados += 1
                elif kind == b"99":
                    try:
                        trailer = int(raw[31:42])
                    except ValueError:
                        trailer = None
    return rows, trailer, seen


def load(con: duckdb.DuckDBPyConnection) -> None:
    files = sorted(RAW.glob("COTAHIST_A*.ZIP"))
    if not files:
        log("b3: nada baixado (rode fetch --only b3)")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for zp in files:
        ano = zp.stem.split("_A")[-1]
        dest = OUT / f"cotahist_{ano}.parquet"
        if dest.exists() and dest.stat().st_mtime >= zp.stat().st_mtime:
            continue
        rows, trailer, seen = read_cotahist(zp)
        # O rodapé conta os registros do arquivo (com cabeçalho e rodapé): confere se a leitura foi até o fim.
        if trailer is not None and trailer not in (seen, seen + 2):
            raise RuntimeError(f"{zp.name}: o rodapé declara {trailer} registros e a leitura achou {seen} cotações")
        fora = read_cotahist.descartados
        if fora:
            # Registro sem preço de fechamento ou com campo ilegível. Poucos são normais; muitos, leiaute diferente.
            log(f"b3: {ano}: {fora:,} registros do lote-padrão à vista ficaram de fora (sem fechamento ou ilegíveis)")
            if fora > 0.02 * (len(rows) + fora):
                raise RuntimeError(f"{zp.name}: {fora:,} de {len(rows) + fora:,} registros do lote-padrão não puderam ser lidos; o leiaute mudou?")
        if not rows:
            raise RuntimeError(f"{zp.name}: nenhum registro do lote-padrão à vista; o leiaute mudou?")
        tmp = OUT / f"cotahist_{ano}.csv"
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(COLS)
            w.writerows(rows)
        con.execute(f"""
            COPY (SELECT * FROM read_csv('{tmp}', header=true, columns={{'dt': 'DATE', 'ticker': 'VARCHAR', 'nome': 'VARCHAR',
                  'especi': 'VARCHAR', 'abertura': 'DOUBLE', 'maxima': 'DOUBLE', 'minima': 'DOUBLE', 'media': 'DOUBLE',
                  'fechamento': 'DOUBLE', 'negocios': 'BIGINT', 'quantidade': 'BIGINT', 'volume': 'DOUBLE', 'isin': 'VARCHAR',
                  'bdi': 'VARCHAR'}})
                  ORDER BY ticker, dt)
            TO '{dest}' (FORMAT parquet, COMPRESSION zstd)
        """)
        tmp.unlink()
        days = {r[0] for r in rows}
        log(f"b3: {ano}: {len(rows):,} cotações de {len({r[1] for r in rows})} papéis em {len(days)} pregões, "
            f"de {min(days)} a {max(days)}" + ("" if trailer is not None else " (arquivo sem rodapé: pode estar incompleto)"))


# ---------------------------------------------------------------------------------------- resumo por papel

def resumo(serie: list[tuple], pregoes: list[dt.date]) -> dict | None:
    """
    Resumo de um papel a partir da série diária.

    ``serie``: (data, fechamento, máxima, mínima, quantidade, volume[, CODBDI, especificação]) em ordem crescente,
    só dias com negócio.
    ``pregoes``: todos os dias de pregão do mercado, em ordem crescente (o papel pode não negociar em alguns).

    Devolve fechamento e data, fechamento anterior, cotação média ponderada de 90 dias corridos (volume ÷
    quantidade), giro financeiro médio diário em 21 e 63 pregões (dias sem negócio contam como zero), dias
    com negócio nos 63 pregões, máxima e mínima de 52 semanas e desde quando essa janela tem dados.

    Preços sem ajuste. Quando a B3 marca na especificação um evento que muda a quantidade de ações (grupamento,
    bonificação ou desdobramento), os preços de antes estão em outra base: média e faixa só usam os pregões a
    partir do primeiro dia da marca (``quebra`` guarda a data e ``evento`` as letras). Variação de mais de 60%
    para cima ou 37,5% para baixo entre dois fechamentos, sem essa marca, é movimento de mercado: fica na conta
    e ``salto`` guarda a data e ``salto_var`` a variação do mais recente. ``eventos`` lista todos os eventos de
    base da série: (data, letras, fechamento do dia ÷ fechamento anterior). As janelas terminam no último pregão
    do mercado, não no último negócio do papel.
    """
    serie = [p for p in serie if p[1] and p[1] > 0]
    if not serie or not pregoes:
        return None
    fim = pregoes[-1]
    last = serie[-1]
    quebra = evento = salto = salto_var = None
    eventos: list[tuple] = []
    for a, b in zip(serie, serie[1:]):
        antes = set(marca(a[7])) if len(a) > 7 else set()
        depois = set(marca(b[7])) if len(b) > 7 else set()
        novo = (depois & EVENTOS_DE_BASE) - antes          # a marca fica por vários pregões: vale o primeiro
        if novo:
            quebra, evento = b[0], "".join(sorted(novo))
            eventos.append((b[0], evento, b[1] / a[1]))
        elif abs(math.log(b[1] / a[1])) > SALTO:
            salto, salto_var = b[0], b[1] / a[1] - 1
    if salto and quebra and salto < quebra:
        salto = salto_var = None           # anterior ao evento: está fora da janela que sobrou
    base = [p for p in serie if quebra is None or p[0] >= quebra]

    desde_media = fim - dt.timedelta(days=DIAS_MEDIA)
    janela = [p for p in base if p[0] > desde_media]
    qt, vol = sum(p[4] for p in janela), sum(p[5] for p in janela)
    media = vol / qt if qt > 0 else None

    by_day = {p[0]: p[5] for p in serie}
    giro = {}
    for n in PREGOES_GIRO:
        dias = pregoes[-n:]
        giro[n] = sum(by_day.get(d, 0.0) for d in dias) / len(dias) if len(dias) == n else None
    ultimos = pregoes[-PREGOES_GIRO[1]:]
    dias_neg = sum(1 for d in ultimos if d in by_day)

    desde_faixa = fim - dt.timedelta(days=DIAS_FAIXA)
    faixa = [p for p in base if p[0] > desde_faixa]
    return {
        "dt": last[0], "px": last[1], "px_ant": serie[-2][1] if len(serie) > 1 else None, "dt_ant": serie[-2][0] if len(serie) > 1 else None,
        "media90": media, "dias90": len(janela),
        "giro21": giro[PREGOES_GIRO[0]], "giro63": giro[PREGOES_GIRO[1]], "dias63": dias_neg, "pregoes63": len(ultimos),
        "max52": max((p[2] for p in faixa), default=None), "min52": min((p[3] for p in faixa), default=None),
        "desde": faixa[0][0] if faixa else None, "quebra": quebra, "evento": evento, "salto": salto, "salto_var": salto_var,
        "eventos": eventos,
    }
