"""Atos de concentração do CADE a partir do Diário Oficial da União.

O CADE publica no DOU (a) um edital por ato de concentração notificado
(art. 53, §2º, Lei 12.529/2011) com partes, advogados, tipo de operação e
setor; (b) os despachos da Superintendência-Geral com a decisão; e (c) as atas
do Tribunal. A busca do portal in.gov.br devolve as matérias; aqui elas são
baixadas, lidas e viram um registro estruturado por ato de concentração.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
import time
import urllib.parse

from .common import CACHE, clean, http_get, log, norm, today

SEARCH = "https://www.in.gov.br/consulta/-/buscar/dou"
ARTICLE = "https://www.in.gov.br/web/dou/-/"
QUERY = '"Ato de Concentração"'
PAGE = 20  # o portal devolve no máximo 20 por página
PAUSE = 0.7  # s entre requisições (só em cache miss)

AC_RE = re.compile(r"(\d{5}\.\d{6}/\d{4}-\d{2})")
_PARAMS = re.compile(
    r'<script id="_br_com_seatecnologia_in_buscadou_BuscaDouPortlet_params" type="application/json">(.*?)</script>',
    re.S,
)


# --------------------------------------------------------------------------- busca


def _search_raw(d0: dt.date, d1: dt.date, art_type: str) -> list[dict]:
    p = {
        "q": QUERY,
        "s": "todos",
        "sortType": "0",
        "exactDate": "personalizado",
        "publishFrom": d0.strftime("%d-%m-%Y"),
        "publishTo": d1.strftime("%d-%m-%Y"),
        "artType": art_type,
    }
    t = http_get(SEARCH + "?" + urllib.parse.urlencode(p), timeout=90).decode("utf-8", "replace")
    m = _PARAMS.search(t)
    if not m:
        raise RuntimeError("resposta da busca do DOU sem o bloco de resultados")
    return json.loads(m.group(1)).get("jsonArray") or []


def search(d0: dt.date, d1: dt.date, art_type: str) -> list[dict]:
    """Matérias do tipo `art_type` publicadas em [d0, d1]. Divide a janela ao
    meio quando a página vem cheia (a busca não pagina de forma estável)."""
    d = CACHE / "dou" / "search"
    d.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{QUERY}|{d0}|{d1}|{art_type}".encode()).hexdigest()[:16]
    f = d / f"{key}.json"
    fresh_h = None if (today() - d1).days > 10 else 6
    if f.exists() and (fresh_h is None or time.time() - f.stat().st_mtime < fresh_h * 3600):
        hits = json.loads(f.read_text())
    else:
        hits = _search_raw(d0, d1, art_type)
        time.sleep(PAUSE)
        f.write_text(json.dumps(hits, ensure_ascii=False))
    if len(hits) >= PAGE and d1 > d0:
        mid = d0 + (d1 - d0) // 2
        return search(d0, mid, art_type) + search(mid + dt.timedelta(days=1), d1, art_type)
    if len(hits) >= PAGE:
        log(f"  aviso: {d0} tem {len(hits)}+ matérias do tipo {art_type}; pode haver corte")
    return hits


def windows(start: dt.date, end: dt.date, days: int = 14):
    d = start
    while d <= end:
        e = min(d + dt.timedelta(days=days - 1), end)
        yield d, e
        d = e + dt.timedelta(days=1)


# --------------------------------------------------------------------------- matéria


def article_text(url_title: str) -> str:
    """Texto da matéria (cache permanente: publicação do DOU é imutável)."""
    d = CACHE / "dou" / "art"
    d.mkdir(parents=True, exist_ok=True)
    f = d / (re.sub(r"[^A-Za-z0-9._-]", "_", url_title)[-150:] + ".txt")
    if f.exists():
        return f.read_text(encoding="utf-8")
    t = http_get(ARTICLE + urllib.parse.quote(url_title), timeout=90).decode("utf-8", "replace")
    time.sleep(PAUSE)
    m = re.search(r'<div class="texto-dou">(.*?)<p class="informacao-conteudo-dou">', t, re.S) or re.search(
        r'<div class="texto-dou">(.*?)</article>', t, re.S
    )
    body = m.group(1) if m else ""
    body = re.sub(r"<(p|br|div|h\d|tr|li)[^>]*>", "\n", body)
    txt = html.unescape(re.sub(r"<[^>]+>", "", body))
    txt = re.sub(r"[ \t\xa0]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt).strip()
    f.write_text(txt, encoding="utf-8")
    return txt


# --------------------------------------------------------------------------- parsing

_LABELS = [
    ("parties", r"(?:Partes|Requerentes?|Representantes?|Interessad[oa]s?)\s*:"),
    ("law", r"Advogad[oa]s?\s*(?:\(\s*a?s?\s*\)\s*s?)?\s*:"),
    ("type", r"(?:Tipo|Natureza)\s+d[aeo]\s+opera[cç][aã]o\s*:|(?<![a-zà-ú] )Opera[cç][aã]o\s*:"),
    ("sector", r"Setor(?:es)?\s+econ[oô]micos?(?:\s+envolvidos?)?\s*:|Setor(?:es)?(?:\s+envolvidos?)?\s*:|Mercados?(?:\s+envolvidos?)?\s*:"),
    # rótulos que só servem para encerrar o campo anterior
    ("stop", r"Relator[a]?\s*:|Voto[- ]Vista\s*:|Impedid[oa]s?\s*:|Decis[aã]o\s*:|Terceir[oa]s? interessad[oa]s?\s*:"),
]
_LABEL_RE = re.compile("|".join(f"(?P<{k}>{p})" for k, p in _LABELS), re.I)

# palavra que, logo depois de vírgula ou " e ", indica continuação do mesmo nome
_CONT = set("""
comercio industria industrias participacao participacoes servico servicos transporte transportes
exportacao importacao distribuicao distribuidora representacao representacoes empreendimento
empreendimentos investimento investimentos administracao administradora construcao construcoes
construtora engenharia consultoria gestao logistica montagem montagens mineracao siderurgia
metalurgia geracao transmissao comercializacao comercializadora energia gas oleo petroleo tecnologia
agricultura pecuaria agropecuaria agroindustria agronegocio agronegocios incorporacao incorporacoes
incorporadora locacao locacoes solucoes produto produtos equipamento equipamentos manutencao
desenvolvimento armazenagem armazens saneamento terminal terminais corretora corretagem seguro seguros
resseguros previdencia capitalizacao filho filhos associados pesquisa inovacao derivados
biocombustiveis bebidas alimento alimentos navegacao agenciamento turismo eventos comunicacao
comunicacoes publicidade educacao ensino saude diagnostico diagnosticos medicina tratamento
reciclagem embalagem embalagens fertilizantes defensivos sementes insumos cereais pagamento
pagamentos credito financiamento financiamentos arrendamento cobranca fomento negocios
operacoes projetos obras instalacoes materiais maquinas pecas acessorios veiculos implementos
quimica quimicos farmaceutica farmaceuticos cosmeticos higiene limpeza papel celulose florestal
reflorestamento plasticos borracha textil confeccoes calcados moveis varejo atacado atacadista
supermercados hospitalar hospitalares laboratorio laboratorios odontologia clinica clinicas
informatica sistemas software telecomunicacoes midia entretenimento hotelaria hoteis lazer
restaurantes refeicoes fundicao usinagem caldeiraria automacao eletrica eletronica eletronicos
ambiental residuos agua esgoto infraestrutura concessoes rodovias portos aeroportos ferrovias
outros outras outro inc inc. llc ltd ltd. ltda ltda. s.a. s/a sa l.p. lp plc gmbh b.v. n.v. corp
corp. co. limited eireli me epp cia cia. suas seus afiliadas controladas subsidiarias
""".split())
_ABBR_END = re.compile(
    r"(S\.A|S\.A\.S|S/A|Ltda|Ltd|Inc|Corp|Co|B\.V|N\.V|S\.p\.A|L\.P|L\.L\.C|S\.[aà] ?r\.l|S\.A\.U|Cia|Jr|Sr|A\.G|S\.E|Pte|Cie|Bros|LTD|LTDA|INC)\.$",
    re.I,
)
_SUFFIX_ONLY = {"inc", "inc.", "llc", "ltd", "ltd.", "ltda", "ltda.", "s.a.", "s/a", "sa", "l.p.", "lp", "plc",
                "gmbh", "b.v.", "n.v.", "corp", "corp.", "co.", "limited", "eireli", "me", "epp"}
_LEGAL_END = re.compile(
    r"(?:\bS\.?A\.?|\bS/A|\bLtda\.?|\bLtd\.?|\bInc\.?|\bLLC|\bCorp\.?|\bCorporation|\bB\.V\.?|\bN\.V\.?|\bGmbH|\bAG|\bSE"
    r"|\bPLC|r\.l\.?|\bSARL|\bLimited|\bPJSC|\bEIRELI|\bEPP|\bL\.?P\.?|\bS\.p\.A\.?|\bS\.?A\.?S\.?|\bCompany|\bCo\.)$",
    re.I,
)
_SIGN = re.compile(r"^(superintendente|substitut|presidente|conselheir|este conteudo|secretari|diretor|coordenador)", re.I)
_SPLIT = re.compile(r"(\s*;\s*|,\s+e\s+|,\s+|\s+e\s+(?=[A-Z0-9À-Ú\"“(]))")


def split_parties(s: str) -> list[str]:
    """'A Ltda., B S.A. e C Indústria e Comércio Ltda.' -> [A Ltda., B S.A., C Indústria e Comércio Ltda.]

    Vírgula e " e " separam as partes, exceto quando o que vem depois começa
    com um substantivo de razão social (Comércio, Participações, Serviços...) ou
    sufixo societário — aí é continuação do mesmo nome."""
    s = clean(s).strip(" ;,")
    s = re.sub(r"\s*Representantes?\s+lega(l|is)\s*:.*$", "", s, flags=re.I)  # advogados não são partes
    s = re.sub(r"(S\.A\.?|S/A|Ltda\.?)e\s+", r"\1 e ", s)                      # "S.A.e Veste" (faltou o espaço)
    s = re.sub(r"\s+e\s+[ao]s?\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])", " e ", s)               # "e a Maracanã" -> "e Maracanã"
    if not s:
        return []
    toks = _SPLIT.split(s)  # [parte, sep, parte, sep, ...]
    out: list[str] = []
    for i in range(0, len(toks), 2):
        p = toks[i].strip(" ;,")
        if not p:
            continue
        sep = toks[i - 1] if i else ""
        first = norm(p.split(" ")[0]).strip("()")
        cont = first in _CONT or first.rstrip(".") in _CONT
        if cont and out and first not in _SUFFIX_ONLY and _LEGAL_END.search(out[-1]):
            cont = False  # a parte anterior já fechou com sufixo societário
        if out and cont:
            out[-1] = out[-1] + (" e " if " e" in sep and "," not in sep else ", ") + p
        else:
            out.append(p)
    res = []
    for x in out:
        x = re.sub(r"\s+e outr[oa]s?\.?$", "", x).strip()
        x = re.sub(r"^e\s+", "", x)
        if x.endswith(".") and not _ABBR_END.search(x):
            x = x[:-1].rstrip()
        if len(x) > 1 and norm(x) not in ("outros", "outras", "outro"):
            res.append(x)
    return res[:24]


_TYPE_MAP = [
    ("JV", r"joint.?venture|consorcio|contrato associativo|parceria|associacao"),
    ("FUS", r"fusao|incorporacao(?! imobiliaria)|combinacao de negocios|reorganizacao"),
    ("CTRL", r"controle|totalidade|100%|integralidade"),
    ("ATV", r"ativos?|estabelecimento|imove|carteira|marca|unidade|planta|usina|lojas?|direitos"),
    ("PART", r"participa|minorit|quotas?|acoes|societari|subscricao|investimento|capital"),
]
TYPE_LABEL = {
    "CTRL": "Aquisição de controle",
    "PART": "Aquisição de participação",
    "ATV": "Aquisição de ativos",
    "JV": "Joint venture / associação",
    "FUS": "Fusão / incorporação",
    "OUT": "Outras",
}


def type_code(t: str) -> str:
    n = norm(t)
    for code, pat in _TYPE_MAP:
        if re.search(pat, n):
            return code
    return "OUT"


_CNAE = re.compile(r"(\d{2})[.\s]?(\d{2})\s?-\s?(\d)(?:\s?/\s?(\d{2}))?")


def parse_fields(block: str) -> dict:
    """Extrai os campos rotulados de um bloco de texto corrido."""
    out: dict = {}
    ms = list(_LABEL_RE.finditer(block))
    for i, m in enumerate(ms):
        key = m.lastgroup
        end = ms[i + 1].start() if i + 1 < len(ms) else len(block)
        val = clean(block[m.end():end]).strip(" .;")
        if key and key not in out and val:
            out[key] = val
    return out


def _paragraphs(text: str) -> list[str]:
    return [ln.strip() for ln in text.split("\n") if ln.strip()]


# início do item seguinte numa ata corrida ("2. Processo Administrativo nº ...")
_NEXT_ITEM = re.compile(
    r"\s\d{1,3}\.\s+(?:Processo|Ato|Requerimento|Embargos|Consulta|Inqu[eé]rito|Recurso|Procedimento|Auto|Pedido|Medida|Termo)\b"
    r"|\sREFERENDOS?\b|\sDESPACHOS?\b|\s[ÀA]s \d{1,2}h",
)


def _blocks(text: str) -> list[tuple[str, str]]:
    """[(nº do AC, bloco de texto)] — o bloco vai do número até o próximo
    número, cabeçalho de edital ou assinatura."""
    lines = _paragraphs(text)
    out: list[tuple[str, str]] = []
    cur_ac, buf = None, []

    def flush():
        nonlocal cur_ac, buf
        if cur_ac:
            blk = " ".join(buf)
            cut = _NEXT_ITEM.search(blk)
            out.append((cur_ac, blk[: cut.start()] if cut else blk))
        cur_ac, buf = None, []

    for i, ln in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        acs = [m for m in AC_RE.finditer(ln) if re.search(r"concentra", ln[max(0, m.start() - 60):m.start()], re.I)]
        if acs:
            # uma linha pode trazer vários atos (despachos em lista corrida)
            pos = [m.start() for m in acs] + [len(ln)]
            for j, m in enumerate(acs):
                flush()
                cur_ac = m.group(1)
                buf = [ln[m.end():pos[j + 1]]]
            continue
        if cur_ac is None:
            continue
        n = norm(ln)
        if re.match(r"^(edital|despacho|ata|n[ºo°]\s*\d|processo|requerimento|consulta|inquerito)", n) or _SIGN.match(n):
            flush()
            continue
        if _SIGN.match(norm(nxt)) and len(ln) < 60 and ":" not in ln:  # nome de quem assina
            flush()
            continue
        buf.append(ln)
    flush()
    return out


def parse_editais(text: str) -> list[dict]:
    out = []
    lines = _paragraphs(text)
    joined = "\n".join(lines)
    # nº do edital que antecede cada ato
    ed_pos = [(m.start(), int(m.group(1).replace(".", ""))) for m in re.finditer(r"EDITAL\s+N[ºo°]\s*([\d.]+)", joined, re.I)]
    for ac, block in _blocks(text):
        f = parse_fields(block)
        if "parties" not in f:
            continue
        pos = joined.find(ac)
        ed = None
        for p, n in ed_pos:
            if p <= pos:
                ed = n
        sector = f.get("sector", "")
        cnaes = ["%s%s-%s%s" % (a, b, c, ("/" + d) if d else "") for a, b, c, d in _CNAE.findall(sector)]
        sector_txt = re.sub(r"\(?\s*(?:CNAEs?|c[oó]digos?)[^)]*\)?", "", sector, flags=re.I)
        sector_txt = clean(re.sub(r"\(\s*[\d\s./;,e-]+\)", "", sector_txt)).strip(" .;,:-")
        out.append(
            {
                "ac": ac,
                "ed": ed,
                "p": split_parties(f["parties"]),
                "praw": f["parties"],
                "law": split_parties(f.get("law", "")),
                "tt": f.get("type", ""),
                "tc": type_code(f.get("type", "")),
                "sec": sector_txt[:220],
                "cnae": cnaes[:6],
            }
        )
    return out


_SG = [  # despachos da Superintendência-Geral
    ("IMPUGNADO", r"impugna|recomend\w* a (rejeicao|reprovacao)|encaminhamento ao tribunal"),
    ("COMPLEXO", r"declar\w+ .{0,40}complex|complexidade"),
    ("APROVADO", r"aprovacao sem restricoes|aprov\w+ .{0,30}sem restricoes"),
    ("NAO_CONHECIDO", r"nao conhec"),
    ("ARQUIVADO", r"arquiv|perda de objeto|desistencia"),
]
_TRIB = [  # atas do Tribunal
    ("TRIBUNAL", r"retirad[oa] de pauta|pedido de vista|pediu vista|adiad[oa]|suspens|converteu .{0,40}diligencia"),
    ("REPROVADO", r"reprov|vedou|vedacao da operacao|rejeit\w+ (a operacao|o ato)"),
    ("RESTRICOES", r"condicionad|acordo em controle de concentrac|com restricoes|remedios"),
    ("APROVADO", r"aprov.{0,60}sem restricoes"),
    ("NAO_CONHECIDO", r"nao conhec"),
    ("ARQUIVADO", r"arquiv|perda de objeto|desistencia"),
]
DECISION_LABEL = {
    "NOTIFICADO": "Em análise",
    "APROVADO": "Aprovado sem restrições",
    "RESTRICOES": "Aprovado com restrições / ACC",
    "REPROVADO": "Reprovado",
    "COMPLEXO": "Declarado complexo",
    "IMPUGNADO": "Impugnado ao Tribunal",
    "TRIBUNAL": "No Tribunal",
    "NAO_CONHECIDO": "Não conhecido",
    "ARQUIVADO": "Arquivado",
    "AVOCADO": "Avocado pelo Tribunal",
}
# quanto maior, mais "final"/informativo — usado para escolher o status vigente
_RANK = {"NOTIFICADO": 0, "COMPLEXO": 2, "IMPUGNADO": 3, "AVOCADO": 3, "TRIBUNAL": 3,
         "ARQUIVADO": 5, "NAO_CONHECIDO": 5, "APROVADO": 6, "RESTRICOES": 7, "REPROVADO": 7}


def decision_code(block: str, kind: str = "Despacho") -> str | None:
    n = norm(block)
    for code, pat in (_TRIB if kind == "Ata" else _SG):
        if re.search(pat, n):
            return code
    return None


def parse_decisions(text: str, kind: str) -> list[dict]:
    """Decisões (despachos da SG / atas do Tribunal) por ato de concentração."""
    out = []
    title = norm(text[:160])
    distrib = "distribuicao" in title
    for ac, block in _blocks(text):
        code = decision_code(block, kind)
        if code is None and kind == "Ata":
            code = "TRIBUNAL"  # distribuído / em pauta no Tribunal
        if distrib:
            code = "TRIBUNAL"
        if code is None:
            continue
        f = parse_fields(block)
        out.append({"ac": ac, "st": code, "p": split_parties(f.get("parties", "")), "praw": f.get("parties", "")})
    return out


# --------------------------------------------------------------------------- build


def _iso(pubdate: str) -> str:
    d, m, y = pubdate.split("/")
    return f"{y}-{m}-{d}"


def build(start: dt.date | None = None, end: dt.date | None = None) -> list[dict]:
    end = end or today()
    start = start or dt.date(end.year - 2, 1, 1)
    acs: dict[str, dict] = {}
    n_art = 0
    for art_type in ("Edital", "Despacho", "Ata"):
        for d0, d1 in windows(start, end):
            for h in search(d0, d1, art_type):
                hier = norm(h.get("hierarchyStr", ""))
                if "defesa economica" not in hier:
                    continue
                url, pub = h["urlTitle"], _iso(h["pubDate"])
                try:
                    txt = article_text(url)
                except Exception as e:
                    log(f"  falha ao ler {url}: {e}")
                    continue
                n_art += 1
                if art_type == "Edital":
                    for r in parse_editais(txt):
                        a = acs.setdefault(r["ac"], {"ac": r["ac"]})
                        if "d" not in a or pub < a["d"]:
                            a.update(r)
                            a["d"], a["u"] = pub, url
                else:
                    for r in parse_decisions(txt, art_type):
                        a = acs.setdefault(r["ac"], {"ac": r["ac"]})
                        if not a.get("p") and r["p"]:
                            a["p"], a["praw"] = r["p"], r["praw"]
                        hist = a.setdefault("h", [])
                        ev = [pub, r["st"], url]
                        if ev not in hist:
                            hist.append(ev)
    rows = []
    for a in acs.values():
        hist = sorted(a.get("h", []))
        st, dd, du = "NOTIFICADO", None, None
        for pub, code, url in hist:
            if _RANK.get(code, 1) >= _RANK.get(st, 0):
                st, dd, du = code, pub, url
        if "d" not in a:  # só conhecemos pela decisão (edital anterior à janela)
            if not a.get("p"):
                continue
            a["d"] = None
        rec = {
            "ac": a["ac"],
            "d": a.get("d"),
            "ed": a.get("ed"),
            "p": a.get("p") or [],
            "law": a.get("law") or None,
            "tt": a.get("tt") or None,
            "tc": a.get("tc") or None,
            "sec": a.get("sec") or None,
            "cnae": a.get("cnae") or None,
            "u": a.get("u"),
            "st": st,
            "dd": dd,
            "du": du,
            "h": [[p, c] for p, c, _ in hist] if len(hist) > 1 else None,
        }
        rows.append({k: v for k, v in rec.items() if v not in (None, "", [])})
    rows.sort(key=lambda r: (r.get("d") or r.get("dd") or "", r["ac"]), reverse=True)
    log(f"CADE: {len(rows)} atos de concentração a partir de {n_art} matérias do DOU ({start} a {end})")
    return rows


if __name__ == "__main__":
    import sys

    rows = build(dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else None)
    for r in rows[:15]:
        print(json.dumps(r, ensure_ascii=False))
