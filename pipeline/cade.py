"""CADE — atos de concentração: download e carga.

Duas fontes públicas, que se completam:

- **Dados abertos** (cdn.cade.gov.br): CSVs com os casos encerrados (trânsito em
  julgado) desde 2016 — partes, grupo econômico, CNAE, mercados relevantes, resumo
  da operação e decisão. Saem em edições (o período vai no nome do arquivo, ver
  ``EDICAO``) e ficam meses atrás do dia a dia.
- **Publicações eletrônicas do SEI** (sei.cade.gov.br): o edital que dá publicidade
  a cada notificação, desde 2015, e os despachos da Superintendência-Geral que as
  decidem, no dia em que saem. É de onde vêm os casos em análise, os decididos
  depois da última edição do CSV e o endereço dos documentos.

Saída em ``warehouse/cade``: ``caso.parquet`` (um processo por linha) e
``parte.parquet``. Quando o caso está no CSV, partes, CNAE e decisão vêm dele; o
edital completa o que falta (natureza da operação de 2025 em diante, setor, datas,
endereço e as requerentes que o CSV omite) e sustenta sozinho os casos que o CSV
ainda não traz.

O SEI é consultado como um leitor paciente faria: uma requisição por vez, com
intervalo entre elas, recuo quando o servidor falha e parada quando ele recusa.
A pesquisa processual do SEI e a busca avançada exigem captcha e ficam de fora.
"""
from __future__ import annotations

import contextlib
import csv
import datetime as dt
import html
import json
import os
import re
import time
from pathlib import Path

import duckdb
import requests

from . import cade_texto as T
from . import config
from .util import log, norm_name, session

try:  # só existe em sistemas POSIX; sem ele o download roda sem trava
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None

RAW = config.RAW / "cade"
OUT = config.WAREHOUSE / "cade"

# Edição dos CSVs: o período coberto faz parte do nome ("2016-092026" = de 2016 a setembro de 2026).
# Quando o CADE publica outra, os nomes mudam e os antigos somem: atualize aqui ou em RVZ_CADE_EDICAO.
EDICAO = os.environ.get("RVZ_CADE_EDICAO", "2016-092026")
CDN = "https://cdn.cade.gov.br/dados_abertos/Dados_ato_concentracao"
CONJUNTO = "https://dados.gov.br/dados/conjuntos-dados/dados-de-ato-de-concentracao"
ARQUIVOS = {
    "casos": "DadosAbertosAC-{}.csv",                        # uma linha por (caso, parte)
    "cnae": "DadosAbertosAC-CNAE-{}.csv",                    # uma linha por (caso, CNAE)
    "mercado": "DadosAbertosAC-MercadoRelevante-{}.csv",     # uma linha por (caso, mercado relevante)
    "analise": "DadosAbertosAC-AnaliseSG-Tribunal-{}.csv",   # análises feitas pela SG; baixado, ainda não carregado
}

SEI = "https://sei.cade.gov.br/sei/publicacoes/controlador_publicacoes.php"
FORMULARIO = f"{SEI}?acao=publicacao_pesquisar&id_orgao_publicacao=0"
DOCUMENTO = SEI + "?acao=publicacao_visualizar&id_documento={}&id_orgao_publicacao=0"
SERIE_EDITAL, SERIE_DESPACHO = 68, 255
# A série de despachos da SG cobre todo tipo de processo; a busca por inteiro teor fica só com os de
# atos de concentração (o trecho mostrado no índice é curto demais para filtrar depois).
TEOR_DESPACHO = '"Ato de Concentração"'
EDITAIS = RAW / "sei" / "editais.jsonl"
DESPACHOS = RAW / "sei" / "despachos.jsonl"
PRIMEIRO_EDITAL = dt.date(2015, 1, 1)        # as publicações eletrônicas do CADE começam em janeiro de 2015
INTERVALO = 0.65                             # segundos entre requisições
PAGINA = 20                                  # linhas por página de resultado, fixo no servidor
MARGEM = dt.timedelta(days=15)               # quanto reler a cada execução: publicações entram com atraso
TENTATIVAS = 6


def docs_desde() -> dt.date:
    """Data de publicação a partir da qual os textos são baixados (os anteriores ficam só no índice).

    Padrão: 1º de janeiro do ano anterior, onde estão os casos que o CSV ainda não traz.
    ``RVZ_CADE_DOCS_DESDE=2015-01-01`` baixa todo o acervo (cerca de 4,6 mil editais, perto de uma hora).
    """
    padrao = dt.date(config.THIS_YEAR - 1, 1, 1)
    try:
        return dt.date.fromisoformat(os.environ.get("RVZ_CADE_DOCS_DESDE", padrao.isoformat()))
    except ValueError:
        log(f"cade: RVZ_CADE_DOCS_DESDE inválida (use AAAA-MM-DD); valendo {padrao}")
        return padrao


# --------------------------------------------------------------------------- requisições


class Recusa(RuntimeError):
    """Resposta 4xx: o servidor recusou o pedido e repetir não muda isso."""

    def __init__(self, status: int, url: str):
        super().__init__(f"HTTP {status} em {url}")
        self.status = status


class Cliente:
    """Uma requisição por vez, com ``INTERVALO`` de pausa depois de cada resposta e espera crescente em falha passageira."""

    def __init__(self) -> None:
        self.n = 0
        self._ultima = 0.0

    def pedir(self, metodo: str, url: str, *, valida=None, aceita=(200,), tentativas: int = TENTATIVAS, **kw) -> requests.Response:
        """Devolve a resposta aceita; ``valida(resposta)`` devolve o defeito de uma página 200 que não serve.

        429 e 5xx esperam e tentam de novo; qualquer outro código levanta ``Recusa`` na hora.
        """
        erro = ""
        for tentativa in range(tentativas):
            if tentativa:
                espera = min(120, 2 ** (tentativa + 1))
                log(f"cade: {erro}; nova tentativa em {espera}s")
                time.sleep(espera)
            time.sleep(max(0.0, self._ultima + INTERVALO - time.monotonic()))
            self.n += 1
            try:
                r = session().request(metodo, url, timeout=90, allow_redirects=False, **kw)
            except requests.RequestException as err:
                erro = type(err).__name__
                continue
            finally:
                self._ultima = time.monotonic()
            if r.status_code in aceita:
                erro = (valida(r) if valida and r.status_code == 200 else "") or ""
                if not erro:
                    return r
            elif r.status_code == 429 or r.status_code >= 500:
                erro = f"HTTP {r.status_code}"
            else:
                raise Recusa(r.status_code, url)
        raise RuntimeError(f"sem resposta válida de {url} ({erro})")


@contextlib.contextmanager
def _trava():
    """Um download por vez: dois processos somariam suas cadências sobre o mesmo servidor."""
    RAW.mkdir(parents=True, exist_ok=True)
    with open(RAW / ".download.lock", "w") as fh:
        try:
            if fcntl:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


# --------------------------------------------------------------------------- CSVs


def _baixar_csv(cliente: Cliente, nome: str, force: bool) -> bool:
    """GET condicional: só traz o arquivo se mudou desde a cópia em disco (ETag e data ficam num .meta.json)."""
    destino = RAW / "csv" / nome
    meta = destino.with_name(nome + ".meta.json")
    cabecalhos = {}
    if destino.exists() and meta.exists() and not force:
        anterior = json.loads(meta.read_text(encoding="utf-8"))
        cabecalhos = {k: v for k, v in (("If-None-Match", anterior.get("etag")),
                                        ("If-Modified-Since", anterior.get("last_modified"))) if v}
    r = cliente.pedir("GET", f"{CDN}/{nome}", aceita=(200, 304), tentativas=3, headers=cabecalhos)
    if r.status_code == 304:
        return False
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(nome + ".part")
    parcial.write_bytes(r.content)
    os.replace(parcial, destino)
    meta.write_text(json.dumps({"url": r.url, "etag": r.headers.get("ETag"), "last_modified": r.headers.get("Last-Modified"),
                                "bytes": len(r.content)}), encoding="utf-8")
    return True


def _baixar_csvs(cliente: Cliente, force: bool) -> int:
    novos = 0
    for modelo in ARQUIVOS.values():
        nome = modelo.format(EDICAO)
        try:
            novos += _baixar_csv(cliente, nome, force)
        except Recusa as err:
            if err.status == 404:
                log(f"cade: {nome} não existe mais (404): o CADE deve ter publicado nova edição dos dados abertos. "
                    f"Veja o nome atual dos arquivos em {CONJUNTO} e atualize EDICAO em pipeline/cade.py "
                    f"(ou a variável RVZ_CADE_EDICAO). A carga segue com os CSVs que já estão em disco.")
            else:
                log(f"cade: CSVs não baixados ({err})")
            break                                  # os quatro arquivos são da mesma edição: não insistir nos demais
        except (RuntimeError, OSError) as err:
            log(f"cade: CSVs não baixados ({err})")
            break
    return novos


# --------------------------------------------------------------------------- índice de publicações do SEI

_LINHA = re.compile(r'<tr id="trPublicacaoA(\d+)"[^>]*>(.*?)</tr>\s*<tr id="trPublicacaoB\1"[^>]*>(.*?)</tr>', re.S)


def _celula(trecho: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", trecho)).replace("\xa0", " ")).strip()


def _contagem(pagina: str, inicio: int) -> tuple[int | None, int | None]:
    """(número da primeira linha mostrada, total de resultados) lidos da barra de paginação."""
    m = re.search(r'pesquisaBarraD">\s*Exibindo\s+([\d\.]+)\s*-\s*[\d\.]+\s+de\s+([\d\.]+)', pagina)
    if m:
        return int(m.group(1).replace(".", "")), int(m.group(2).replace(".", ""))
    m = re.search(r'pesquisaBarraD">\s*([\d\.]+)\s+resultados?', pagina)        # página única
    return (inicio + 1, int(m.group(1).replace(".", ""))) if m else (None, None)


def _defeito(resposta: requests.Response, inicio: int) -> str:
    """Por que a página de resultados não serve (vazio = serve): cada página é conferida contra o que foi pedido,
    porque o servidor devolve a primeira página quando não entende a paginação."""
    pagina = resposta.content.decode("iso-8859-1")
    if "frmPublicacaoPesquisa" not in pagina:
        return "não é a página de publicações"
    primeira, total = _contagem(pagina, inicio)
    linhas = len(_LINHA.findall(pagina))
    if total is None:
        return "" if not linhas and "Nenhum resultado encontrado" in pagina else "página sem contagem de resultados"
    if primeira != inicio + 1:
        return f"pedida a linha {inicio + 1}, veio a {primeira}"
    return "" if linhas == min(PAGINA, total - inicio) else f"esperadas {min(PAGINA, total - inicio)} linhas, vieram {linhas}"


def _linhas(pagina: str, serie: int) -> list[dict]:
    """Linhas do resultado: cada publicação ocupa duas <tr>, a dos metadados e a do trecho do texto."""
    saida = []
    for _, dados, trecho in _LINHA.findall(pagina):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", dados, re.S)
        doc = re.search(r"id_documento=(\d+)", dados)
        data = T.data_br(_celula(tds[4])) if len(tds) > 7 else None
        if doc and data:
            saida.append({"id": doc.group(1), "serie": serie, "numero_sei": _celula(tds[1]), "descricao": _celula(tds[2]),
                          "publicacao": data.isoformat(), "unidade": _celula(tds[5]), "resumo": _celula(tds[7]) or None,
                          "trecho": _celula(trecho).replace(" ...", "…")})
    return saida


def _pagina(cliente: Cliente, serie: int, de: dt.date, ate: dt.date, inicio: int, teor: str) -> tuple[int, list[dict]]:
    """Uma página da pesquisa de publicações por tipo de documento e período de publicação."""
    d1, d2 = de.strftime("%d/%m/%Y"), ate.strftime("%d/%m/%Y")
    url = (f"{SEI}?acao=publicacao_pesquisar&acao_origem=publicacao_pesquisar&id_orgao_publicacao=0"
           f"&id_serie={serie}&rdo_data_publicacao=E&dta_inicio={d1}&dta_fim={d2}")
    campos = {"hdnInfraTipoPagina": "1", "selOrgao[]": "0", "txtInteiroTeor": teor, "txtResumo": "",
              "selUnidadeResponsavel": "null", "selSerie": str(serie), "txtNumero": "", "txtProtocoloPesquisa": "",
              "selVeiculoPublicacao": "null", "txtDataDocumento": "", "rdoDataPublicacao": "E", "txtDataInicio": d1,
              "txtDataFim": d2, "hdnInicio": str(inicio), "hdnInfraPrefixoCookie": "CADE_SEI_"}
    if inicio == 0:
        campos["sbmPesquisar"] = "Pesquisar"
    dados = {k: v.encode("iso-8859-1") for k, v in campos.items()}          # o formulário é ISO-8859-1
    r = cliente.pedir("POST", url, data=dados, valida=lambda resposta: _defeito(resposta, inicio))
    pagina = r.content.decode("iso-8859-1")
    return _contagem(pagina, inicio)[1] or 0, _linhas(pagina, serie)


def _periodo(cliente: Cliente, serie: int, de: dt.date, ate: dt.date, teor: str) -> list[dict]:
    """Todas as publicações do período, página a página."""
    linhas: list[dict] = []
    inicio, total = 0, None
    while total is None or inicio < total:
        total, pagina = _pagina(cliente, serie, de, ate, inicio, teor)
        linhas += pagina
        inicio += PAGINA
    return linhas


def _ler_indice(arquivo: Path) -> dict[str, dict]:
    if not arquivo.exists():
        return {}
    with open(arquivo, encoding="utf-8") as fh:
        return {linha["id"]: linha for linha in map(json.loads, fh)}


def _gravar_indice(arquivo: Path, indice: dict[str, dict]) -> None:
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    parcial = arquivo.with_name(arquivo.name + ".part")
    with open(parcial, "w", encoding="utf-8") as fh:
        for linha in sorted(indice.values(), key=lambda x: (x["publicacao"], int(x["id"]))):
            fh.write(json.dumps(linha, ensure_ascii=False) + "\n")
    os.replace(parcial, arquivo)


def _janelas(indice: dict[str, dict], desde: dt.date, hoje: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Períodos a consultar, um ano por vez: tudo desde ``desde`` na primeira vez; depois, só a margem
    antes da última publicação indexada — e o trecho anterior ao índice, se ``desde`` recuou."""
    if not indice:
        trechos = [(desde, hoje)]
    else:
        datas = [dt.date.fromisoformat(linha["publicacao"]) for linha in indice.values()]
        trechos = [(desde, min(datas))] if desde < min(datas) - MARGEM else []
        trechos.append((max(desde, max(datas) - MARGEM), hoje))
    return [(max(de, dt.date(ano, 1, 1)), min(ate, dt.date(ano, 12, 31)))
            for de, ate in trechos for ano in range(de.year, ate.year + 1)]


def _indexar(cliente: Cliente, serie: int, teor: str, arquivo: Path, desde: dt.date, force: bool) -> int:
    """Atualiza o índice de uma série, sem repetir documento (a chave é o id). Devolve quantos entraram.

    O índice só é gravado ao fim de cada período completo: um período pela metade
    faria a próxima execução acreditar que já tinha lido até ali.
    """
    indice = _ler_indice(arquivo)
    antes = len(indice)
    for de, ate in _janelas({} if force else indice, desde, dt.date.today()):
        indice.update((linha["id"], linha) for linha in _periodo(cliente, serie, de, ate, teor))
        _gravar_indice(arquivo, indice)
    return len(indice) - antes


# --------------------------------------------------------------------------- textos


def _doc(id_documento: str) -> Path:
    return RAW / "sei" / "docs" / f"{int(id_documento):08d}.html"


def _enxuto(conteudo: bytes) -> str:
    """Só o <body>, sem a folha de estilos e as imagens embutidas: de 77 KB para uns 4 KB por documento."""
    pagina = conteudo.decode("iso-8859-1")
    pagina = pagina[max(pagina.find("<body"), 0):]
    pagina = re.sub(r"<style\b.*?</style>", "", pagina, flags=re.S)
    return re.sub(r'src="data:[^"]*"', 'src=""', pagina)


def _nao_e_documento(resposta: requests.Response) -> str:
    c = resposta.content
    return "" if b"<body" in c and (b"assinado eletronicamente" in c or b"SEI n" in c) else "página sem o documento"


def _gravar_doc(destino: Path, texto: str) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    parcial.write_text(texto, encoding="utf-8")
    os.replace(parcial, destino)


def _baixar_textos(cliente: Cliente, desde: dt.date) -> int:
    """Baixa os textos indexados que ainda não estão no cache, do mais recente para o mais antigo."""
    faltam = sorted((linha for arquivo in (EDITAIS, DESPACHOS) for linha in _ler_indice(arquivo).values()
                     if linha["publicacao"] >= desde.isoformat() and not _doc(linha["id"]).exists()),
                    key=lambda linha: linha["publicacao"], reverse=True)
    baixados = seguidas = 0
    retirados: list[Path] = []
    for linha in faltam:
        try:
            r = cliente.pedir("GET", DOCUMENTO.format(linha["id"]), valida=_nao_e_documento, tentativas=3)
        except Recusa as err:
            if err.status not in (404, 410) or len(retirados) == 2:
                for marcado in retirados:            # três seguidos não são três retiradas: é o servidor recusando
                    marcado.unlink()
                raise
            _gravar_doc(_doc(linha["id"]), "")       # publicação retirada: o arquivo vazio evita pedir de novo
            retirados.append(_doc(linha["id"]))
            continue
        except RuntimeError as err:
            seguidas += 1
            log(f"cade: documento {linha['id']} não baixado ({err})")
            if seguidas == 3:                        # três seguidos não é defeito de um documento: melhor parar
                raise
            continue
        seguidas, retirados = 0, []
        _gravar_doc(_doc(linha["id"]), _enxuto(r.content))
        baixados += 1
        if baixados % 200 == 0:
            log(f"cade: {baixados} de {len(faltam)} textos baixados")
    return baixados


def download(force: bool = False) -> None:
    """Atualiza CSVs, índices e textos. ``force`` refaz CSVs e índices; textos já baixados nunca são pedidos de novo."""
    with _trava() as livre:
        if not livre:
            log("cade: outro download do CADE está em andamento — etapa pulada")
            return
        cliente = Cliente()
        csvs = _baixar_csvs(cliente, force)
        editais = despachos = textos = 0
        try:
            cliente.pedir("GET", FORMULARIO)         # abre a sessão em que as pesquisas são feitas
            editais = _indexar(cliente, SERIE_EDITAL, "", EDITAIS, PRIMEIRO_EDITAL, force)
            despachos = _indexar(cliente, SERIE_DESPACHO, TEOR_DESPACHO, DESPACHOS, dt.date(config.THIS_YEAR - 1, 1, 1), force)
            textos = _baixar_textos(cliente, docs_desde())
        except Recusa as err:
            log(f"cade: o SEI recusou a consulta ({err}) — parando sem insistir; o que já foi baixado fica valendo")
        except (RuntimeError, OSError) as err:
            log(f"cade: download do SEI interrompido ({err}); a próxima execução continua de onde parou")
        log(f"cade: {csvs} CSV(s) atualizado(s), {editais} edital(is) e {despachos} despacho(s) novos no índice, "
            f"{textos} texto(s) baixado(s), em {cliente.n} requisições")


# --------------------------------------------------------------------------- carga: CSV

_COLUNAS = {"Protocolo", "Data da notificacao", "Rito", "Razao Social", "Nome Fantasia", "Grupo Economico", "Nacionalidade",
            "Natureza da Operacao", "Abrangencia da operacao", "Resumo da Operacao", "Tipo de julgamento",
            "Data da Decisao SG", "Teor da Decisao Geral", "Data do Transito em julgado"}


def _limpo(valor: str | None) -> str | None:
    valor = re.sub(r"\s+", " ", valor or "").strip()
    return None if valor in ("", "-", "Não informado") else valor


def _frase(descricao: str) -> str:
    """Descrição de CNAE em caixa de frase: o CSV mistura "Geração de Energia Elétrica" e "Geração de energia elétrica"."""
    frase = " ".join(p if re.fullmatch(r"[^a-zà-ÿ]{2,}", p) else p.lower() for p in descricao.split(" "))   # siglas ficam
    frase = re.sub(r"\((\w{2,4})\)", lambda m: m.group(0).upper(), frase)                                     # "(Glp)"
    return frase[:1].upper() + frase[1:]


def edicao_em_disco() -> str | None:
    """Edição que a carga usa: a configurada, se já foi baixada; senão a mais recente que houver."""
    achadas = [m.group(1) for p in (RAW / "csv").glob("DadosAbertosAC-*.csv")
               if (m := re.fullmatch(r"DadosAbertosAC-(\d{4}-\d{6})\.csv", p.name))]
    if not achadas:
        return None
    return EDICAO if EDICAO in achadas else max(achadas, key=lambda e: (e[-4:], e[-6:-4]))


def _csv(tipo: str, edicao: str) -> list[dict]:
    caminho = RAW / "csv" / ARQUIVOS[tipo].format(edicao)
    if not caminho.exists():
        return []
    with open(caminho, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def _caso_csv(r: dict) -> dict:
    tribunal = _limpo(r["Tipo de julgamento"]) == "Tribunal"
    transito = T.data_br(r["Data do Transito em julgado"])
    return {
        "dt_notificacao": T.data_br(r["Data da notificacao"]),
        "rito": _limpo(r["Rito"]),
        "natureza": _limpo(r["Natureza da Operacao"]),
        "abrangencia": _limpo(r["Abrangencia da operacao"]),
        "resumo": T.sem_interrogacao(_limpo(r["Resumo da Operacao"])),
        "decisao": T.decisao(r["Teor da Decisao Geral"]),
        # O CSV não traz a data do julgamento pelo Tribunal: nesses casos vale a do trânsito em julgado.
        "dt_decisao": transito if tribunal else T.data_br(r["Data da Decisao SG"]) or transito,
        "decidido_por": "Tribunal" if tribunal else "SG",
        "partes": {}, "cnaes": {}, "mercados": [],
    }


def _casos_csv(edicao: str) -> dict[str, dict] | None:
    """Casos do CSV por processo, com partes (nome → fantasia, grupo, nacionalidade), CNAEs (código → descrição)
    e mercados. None se o arquivo não tem mais as colunas esperadas."""
    linhas = _csv("casos", edicao)
    if linhas and not _COLUNAS <= linhas[0].keys():
        log(f"cade: o CSV da edição {edicao} mudou de colunas (faltam {sorted(_COLUNAS - linhas[0].keys())})")
        return None
    casos: dict[str, dict] = {}
    for r in linhas:
        caso = casos.get(r["Protocolo"].strip()) or casos.setdefault(r["Protocolo"].strip(), _caso_csv(r))
        nome = T.sem_interrogacao(_limpo(r["Razao Social"]))
        if nome:
            caso["partes"].setdefault(nome, (_limpo(r["Nome Fantasia"]), _limpo(r["Grupo Economico"]), _limpo(r["Nacionalidade"])))
    for r in _csv("cnae", edicao):
        caso, codigo = casos.get(r["Protocolo"].strip()), _limpo(r.get("Codigo CNAE"))
        if caso and codigo:
            caso["cnaes"].setdefault(codigo, _frase(_limpo(r.get("Descricao do CNAE")) or "") or None)
    for r in _csv("mercado", edicao):
        caso, mercado = casos.get(r["Protocolo"].strip()), _limpo(r.get("Mercado Relevante"))
        if caso and mercado and mercado not in caso["mercados"]:
            caso["mercados"].append(mercado)
    return casos


def _descricoes(casos: dict[str, dict]) -> dict[str, str]:
    """Código CNAE → descrição, pelo que o próprio CSV traz; a classe (sem a subclasse) entra quando só tem uma leitura."""
    por_codigo: dict[str, str] = {}
    por_classe: dict[str, set[str]] = {}
    for caso in casos.values():
        for codigo, descricao in caso["cnaes"].items():
            if descricao:
                por_codigo.setdefault(codigo, descricao)
                por_classe.setdefault(codigo[:6], set()).add(descricao)
    por_codigo.update((classe, next(iter(d))) for classe, d in por_classe.items() if len(d) == 1 and classe not in por_codigo)
    return por_codigo


# --------------------------------------------------------------------------- carga: publicações do SEI


def _texto(linha: dict) -> str | None:
    doc = _doc(linha["id"])
    return doc.read_text(encoding="utf-8") if doc.exists() and doc.stat().st_size > 200 else None


def _por_processo(registros) -> dict[str, list[dict]]:
    grupos: dict[str, list[dict]] = {}
    for registro in registros:
        if registro and registro["processo"]:
            grupos.setdefault(registro["processo"], []).append(registro)
    for grupo in grupos.values():
        grupo.sort(key=lambda x: (x.get("dt_decisao") or x["dt_publicacao"], x["dt_publicacao"]))
    return grupos


def _editais() -> dict[str, list[dict]]:
    """Editais por processo: do texto, quando está no cache; senão, do resumo do índice."""
    def registro(linha: dict) -> dict | None:
        texto = _texto(linha)
        if texto is None:
            return T.edital_do_indice(linha)
        lido = T.edital(T.ler_documento(texto), linha)
        if lido and not lido["processo"]:            # número digitado errado no texto: tenta o do resumo
            lido["processo"] = (T.edital_do_indice(linha) or {}).get("processo")
        return lido
    return _por_processo(map(registro, _ler_indice(EDITAIS).values()))


def _despachos() -> dict[str, list[dict]]:
    """Despachos da SG em atos de concentração, por processo (os de apuração — APAC — ficam de fora)."""
    lidos = (T.despacho(T.ler_documento(texto), linha) for linha in _ler_indice(DESPACHOS).values()
             if (texto := _texto(linha)) is not None)
    return _por_processo(d for d in lidos if d and not d["apac"])


def _edital_base(editais: list[dict]) -> dict | None:
    """De qual edital sai o conteúdo quando há mais de um: o último que lista as partes, de preferência
    não sendo retificação (republicações corrigem a anterior)."""
    com_partes = [e for e in editais if e["partes"]]
    return next((e for e in reversed(com_partes) if not e["retificacao"]), None) or (com_partes or editais or [None])[-1]


def _despacho_final(despachos: list[dict]) -> dict | None:
    """O despacho que encerra o caso na SG: o último de mérito.

    A retificação só toma o lugar do original quando muda a decisão ("onde se lê aprovação, leia-se não
    conhecimento"); a que corrige nomes repete a decisão, e a data que vale continua sendo a do original.
    """
    terminais = [d for d in despachos if d["decisao"]]
    if not terminais:
        return None
    original = next((d for d in reversed(terminais) if not d["retificacao"]), None)
    return original if original and original["decisao"] == terminais[-1]["decisao"] else terminais[-1]


# --------------------------------------------------------------------------- carga: um caso


def _url(registro: dict | None) -> str | None:
    return DOCUMENTO.format(registro["id"]) if registro else None


def _desfecho(csv_: dict | None, final: dict | None, publicado: dt.date | None, cobertura: dt.date | None) -> tuple:
    """(decisão, data, quem decidiu, situação) no vocabulário único.

    Sem decisão conhecida, o caso só é dado como "em análise" se foi publicado dentro do período
    coberto pelo índice de despachos; antes disso a decisão existe e apenas não está nas fontes.
    """
    if csv_:
        return csv_["decisao"], csv_["dt_decisao"], csv_["decidido_por"], "transitado"
    if final and final["decisao"] != "impugnacao_tribunal":
        return final["decisao"], final["dt_decisao"] or final["dt_publicacao"], "SG", "decidido_sg"
    if final:                                        # impugnado: a palavra final é do Tribunal e ainda não veio
        return final["decisao"], final["dt_decisao"] or final["dt_publicacao"], "SG", "em_analise"
    if publicado and cobertura and publicado >= cobertura:
        return "em_analise", None, None, "em_analise"
    return None, None, None, None


def _cnaes(csv_: dict | None, edital: dict | None) -> list[str]:
    """Códigos do CSV e, depois, os do edital que acrescentam algo (a classe de uma subclasse já listada não acrescenta)."""
    codigos = list(csv_["cnaes"]) if csv_ else []
    for codigo in (edital or {}).get("cnaes", []):
        if not any(c.startswith(codigo) for c in codigos):
            codigos.append(codigo)
    return codigos


def _adquirente_pela_ordem(nomes: list[str], edital: dict | None, papeis: dict[int, str], tipos: list[str]) -> int | None:
    """Índice da parte que o edital lista primeiro, quando a operação é uma aquisição e o resumo não apontou adquirente.

    Nos casos em que o resumo aponta o adquirente, ele é a primeira parte do edital em nove de cada dez.
    """
    if "adquirente" in papeis.values() or not set(tipos) & T.TIPOS_DE_AQUISICAO or len(nomes) < 2:
        return None
    if not edital or not edital["partes"]:
        return None
    chave = norm_name(edital["partes"][0])
    achado = next((i for i, nome in enumerate(nomes) if chave and norm_name(nome) == chave), None)
    return achado if achado is not None and achado not in papeis else None


def _so_no_edital(nomes: list[str], edital: dict | None) -> list[str]:
    """Partes que o edital lista e o CSV não. O CSV às vezes omite requerentes (até a adquirente).

    Só se completa quando todas as partes do CSV estão no edital com o mesmo nome: se alguma não está,
    a diferença é de grafia ("Super CDMD" e "CDMD") e completar repetiria partes.
    """
    do_edital = {norm_name(nome): nome for nome in (edital or {}).get("partes", [])}
    do_csv = {norm_name(nome) for nome in nomes}
    if not do_csv or "" in do_csv or "" in do_edital or not do_csv <= do_edital.keys():
        return []
    return [nome for chave, nome in do_edital.items() if chave not in do_csv]


def _partes(processo: str, csv_: dict | None, edital: dict | None, tipos: list[str]) -> list[tuple]:
    """Linhas de ``parte``: (processo, ordem, nome, grupo, nacionalidade, papel, base do papel)."""
    if csv_:
        nomes = list(csv_["partes"])
        dados = [csv_["partes"][nome] for nome in nomes]
        papeis = T.papeis([(nome, fantasia) for nome, (fantasia, _, _) in csv_["partes"].items()], csv_["resumo"])
        extras = _so_no_edital(nomes, edital)
        nomes, dados = nomes + extras, dados + [(None, None, None)] * len(extras)
    else:
        nomes = list(dict.fromkeys((edital or {}).get("partes", [])))
        dados = [(None, None, None)] * len(nomes)
        papeis = {}
    base = {i: "resumo_csv" for i, papel in papeis.items() if papel != "vendedor"}
    pela_ordem = _adquirente_pela_ordem(nomes, edital, papeis, tipos)
    if pela_ordem is not None:
        papeis[pela_ordem], base[pela_ordem] = "adquirente", "ordem_edital"
    return [(processo, i + 1, nome, grupo, nacionalidade, papeis.get(i) if i in base else None, base.get(i))
            for i, (nome, (_, grupo, nacionalidade)) in enumerate(zip(nomes, dados))]


def _fonte_partes(csv_: dict | None, edital: dict | None, partes: list[tuple]) -> str | None:
    """De onde veio a lista de partes: "csv", "csv+edital" (CSV completado pelo edital), "edital" ou "indice"."""
    if not partes:
        return None
    if not csv_:
        return edital["fonte"]
    return "csv" if len(partes) == len(csv_["partes"]) else "csv+edital"


def _caso(processo: str, csv_: dict | None, editais: list[dict], despachos: list[dict], descricoes: dict[str, str],
          cobertura: dt.date | None) -> tuple[tuple, list[tuple]]:
    """Junta as fontes de um processo: (linha de ``caso``, linhas de ``parte``)."""
    edital, final = _edital_base(editais), _despacho_final(despachos)
    primeiro = editais[0] if editais else {}
    tipos = T.tipo_operacao(csv_["natureza"]) if csv_ and csv_["natureza"] else (edital or {}).get("tipo_operacao", [])
    partes = _partes(processo, csv_, edital, tipos)
    codigos = _cnaes(csv_, edital)
    publicado = primeiro.get("dt_publicacao") or (csv_ or {}).get("dt_notificacao")
    ordinario = any(d["ordinario"] or {"complexidade", "rito_ordinario"} & set(d["categorias"]) for d in despachos)
    caso = (
        processo,
        (csv_ or {}).get("dt_notificacao"),
        primeiro.get("dt_edital"),
        primeiro.get("dt_publicacao"),
        (csv_ or {}).get("rito") or ("Ordinário" if ordinario else None),
        tipos,
        (edital or {}).get("operacao_txt") or (csv_ or {}).get("natureza"),
        (edital or {}).get("setor_txt"),
        codigos,
        next((d for d in (((csv_ or {}).get("cnaes") or {}).get(c) or descricoes.get(c) for c in codigos) if d), None),
        (csv_ or {}).get("mercados", []),
        (csv_ or {}).get("resumo"),
        (csv_ or {}).get("abrangencia"),
        *_desfecho(csv_, final, publicado, cobertura),
        _url(edital),
        _url(final),
        _fonte_partes(csv_, edital, partes),
    )
    return caso, partes


# --------------------------------------------------------------------------- carga: Parquet

CASO = {"processo": "VARCHAR", "dt_notificacao": "DATE", "dt_edital": "DATE", "dt_publicacao": "DATE", "rito": "VARCHAR",
        "tipo_operacao": "VARCHAR[]", "operacao_txt": "VARCHAR", "setor_txt": "VARCHAR", "cnaes": "VARCHAR[]",
        "cnae_desc": "VARCHAR", "mercados": "VARCHAR[]", "resumo": "VARCHAR", "abrangencia": "VARCHAR", "decisao": "VARCHAR",
        "dt_decisao": "DATE", "decidido_por": "VARCHAR", "situacao": "VARCHAR", "url_edital": "VARCHAR",
        "url_despacho": "VARCHAR", "fonte_partes": "VARCHAR"}
PARTE = {"processo": "VARCHAR", "ordem": "INTEGER", "nome": "VARCHAR", "grupo": "VARCHAR", "nacionalidade": "VARCHAR",
         "papel": "VARCHAR", "base_papel": "VARCHAR"}


def _gravar(con: duckdb.DuckDBPyConnection, nome: str, colunas: dict[str, str], linhas: list[tuple]) -> None:
    """Grava ``linhas`` em ``OUT/nome.parquet``.

    Passa por um arquivo JSON de linhas, que o DuckDB lê de uma vez (inserir linha a linha leva
    dezenas de segundos), e troca o Parquet no fim: quem estiver lendo nunca vê um arquivo pela metade.
    """
    ponte, parcial = OUT / f"{nome}.jsonl", OUT / f"{nome}.parquet.part"
    with open(ponte, "w", encoding="utf-8") as fh:
        for linha in linhas:
            fh.write(json.dumps(dict(zip(colunas, linha)), ensure_ascii=False, default=str) + "\n")
    tipos = ", ".join(f"'{coluna}': '{tipo}'" for coluna, tipo in colunas.items())
    try:
        con.execute(f"""
            COPY (SELECT * FROM read_json('{ponte}', format='newline_delimited', columns={{{tipos}}}) ORDER BY ALL)
            TO '{parcial}' (FORMAT parquet, COMPRESSION zstd)
        """)
    finally:
        ponte.unlink()
    os.replace(parcial, OUT / f"{nome}.parquet")


def load(con: duckdb.DuckDBPyConnection) -> None:
    edicao = edicao_em_disco()
    casos_csv = _casos_csv(edicao) if edicao else {}
    if casos_csv is None:                            # melhor manter a carga anterior do que gravar uma sem os casos do CSV
        return
    editais, despachos = _editais(), _despachos()
    if not casos_csv and not editais:
        log("cade: nada baixado ainda — rode a etapa fetch")
        return
    descricoes = _descricoes(casos_csv)
    cobertura = min((dt.date.fromisoformat(linha["publicacao"]) for linha in _ler_indice(DESPACHOS).values()), default=None)
    casos, partes = [], []
    for processo in sorted(casos_csv.keys() | editais.keys()):
        caso, suas_partes = _caso(processo, casos_csv.get(processo), editais.get(processo, []), despachos.get(processo, []),
                                  descricoes, cobertura)
        casos.append(caso)
        partes += suas_partes
    OUT.mkdir(parents=True, exist_ok=True)
    _gravar(con, "caso", CASO, casos)
    _gravar(con, "parte", PARTE, partes)
    so_sei = len(editais.keys() - casos_csv.keys())
    log(f"cade: {len(casos):,} casos ({len(casos_csv):,} do CSV edição {edicao}, {so_sei:,} só de editais) e {len(partes):,} partes; "
        f"despachos de {len(despachos):,} processos" + (f" desde {cobertura}" if cobertura else ""))


def atualizar_lexico() -> int:
    """Reaprende ``ref/cade_lexico.json`` das razões sociais do CSV em disco. Rodar à mão depois de trocar a edição."""
    edicao = edicao_em_disco()
    nomes = [r["Razao Social"] for r in _csv("casos", edicao)] if edicao else []
    atual = json.loads(T.LEXICO.read_text(encoding="utf-8"))
    atual["palavras"] = T.aprender_lexico(nomes)
    atual["fonte"] = re.sub(r"edição \S+ \(\d+ nomes\)", f"edição {edicao} ({len(nomes)} nomes)", atual["fonte"])
    T.LEXICO.write_text(json.dumps(atual, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return len(atual["palavras"])
