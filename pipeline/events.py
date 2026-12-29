"""Feed de eventos societários a partir do IPE (documentos periódicos e eventuais) da CVM.

Cada documento relevante vira um registro compacto:

    d   data de entrega à CVM (ISO)
    cd  código CVM da companhia
    k   tipo do documento (FR, CM, P12, AV, OPA, RJ, AA, PJ, LA, AGE, PP, DS, BC, RPT)
    c   categorias da taxonomia (a primeira é a principal) - ver classify.CATS
    f   marcadores (opcional)
    s   assunto, limpo
    r   data de referência quando difere de d (para AGE é a data da assembleia)
    u   "protocolo.sequencia.versao" do documento no sistema ENET da CVM
    i   importância 1-3
    n   nome da companhia, só quando ela não está no cadastro
"""
from __future__ import annotations

import re
from collections import defaultdict

from . import classify as C
from .common import cvm_file, fix_text, iter_zip_csv, log, norm, to_int, today

KINDS = {
    "FR": "Fato relevante",
    "CM": "Comunicado ao mercado",
    "P12": "Participação relevante (art. 12)",
    "AV": "Aviso aos acionistas",
    "OPA": "Edital de OPA",
    "RJ": "Documento de recuperação/falência",
    "AA": "Acordo de acionistas",
    "PJ": "Protocolo e justificação",
    "LA": "Laudo de avaliação",
    "AGE": "Edital de assembleia",
    "PP": "Pedido público de procuração",
    "DS": "Demanda societária",
    "BC": "Ato homologatório do Banco Central",
    "RPT": "Transação com parte relacionada",
}

_LINK = re.compile(r"numProtocolo=(\d+)&numSequencia=(\d+)&numVersao=(\d+)")
_PREFIX = re.compile(
    r"^\s*(fato relevante|comunicado ao mercado|aviso aos acionistas|comunicado|material fact|notice to (the )?market)\b\s*[-–—:|]*\s*", re.I
)
_AGE_KEEP = {"OPA", "DELIST", "REORG", "MNA", "CTRL", "CAPITAL", "SPLIT", "DISTRESS", "ACTIV"}
MAX_SUBJECT = 230


def kind_of(categoria: str, tipo: str, especie: str) -> str | None:
    """Decide se o documento entra no feed e com que tipo."""
    c, t, e = norm(categoria), norm(tipo), norm(especie)
    if c == "fato relevante":
        return "FR"
    if c == "comunicado ao mercado":
        if "participacao acionaria" in t:
            return "P12"
        if t.startswith("apresentacoes") or "comite de auditoria" in t:
            return None
        return "CM"
    if c == "aviso aos acionistas":
        return "AV"
    if c.startswith("opa"):
        return "OPA"
    if "recuperacao judicial ou extrajudicial" in c or "falencia" in c or "em liquidacao" in c:
        return None if "contas demonstrativas" in t else "RJ"
    if c == "acordo de acionistas":
        return "AA"
    if c == "assembleia":
        if "protocolo e justificacao" in e:
            return "PJ"
        if "pedidos publicos de procuracao" in e:
            return "PP"
        if t in ("age", "agesp", "ago/e") and e == "edital de convocacao":
            return "AGE"
        return None
    if t == "laudo de avaliacao":
        return "LA"
    if "demandas societarias" in c:
        return "DS"
    if "ato homologatorio" in c:
        return "BC"
    if c.startswith("comunicacao sobre transacao entre partes relacionadas"):
        return "RPT"
    return None


def _keep(kind: str, cats: list[str], flags: list[str], a: str) -> bool:
    main = cats[0]
    if kind in ("FR", "P12", "OPA", "AA", "PJ", "LA", "DS", "RPT"):
        return True
    if kind == "CM":
        return main != "OTHER"
    if kind == "AV":
        return main in C.SPECIAL or "extraordinario" in flags
    if kind == "RJ":
        return not re.search(r"relatorio mensal|\brma\b|contas demonstrativas", a)
    if kind == "PP":
        return "modelo de procuracao" not in a
    if kind == "AGE":
        return main in _AGE_KEEP or "extraordinario" in flags
    if kind == "BC":
        return main in ("CAPITAL", "CTRL")
    return False


_SIGLAS = re.compile(
    r"\b(cvm|b3|opa|age|ago|agoe|rj|cade|upi|upis|fidc|cri|cra|fip|ltda|s\.a\.|s/a|sa|bndes|ipo|adr|adrs|bdr|bdrs|sec|nyse|ebitda|rca|cnpj|"
    r"itr|dfp|jcp|pmp|rma|agc|usd|brl|esg|ceo|cfo|ri|ii|iii|iv|vi|vii|viii|ix|xi|xii|1t|2t|3t|4t)\b",
    re.I,
)


def decaps(s: str) -> str:
    """Assunto todo em maiúsculas vira frase normal, preservando siglas conhecidas."""
    letters = [ch for ch in s if ch.isalpha()]
    if len(letters) < 12 or sum(ch.isupper() for ch in letters) / len(letters) < 0.8:
        return s
    low = s.lower()
    low = re.sub(r"(^|[.!?·] +)([a-zà-ú])", lambda m: m.group(1) + m.group(2).upper(), low)
    low = re.sub(r"\bs\.a\.?(?=\W|$)", "S.A.", low)
    return _SIGLAS.sub(lambda m: m.group(0).upper(), low)


def clean_subject(assunto: str) -> str:
    s = decaps(fix_text(assunto)).replace("||", "; ")
    for _ in range(2):
        s = _PREFIX.sub("", s)
    s = s.strip(" -–—:|·")
    if len(s) > MAX_SUBJECT:
        s = s[: MAX_SUBJECT - 1].rsplit(" ", 1)[0] + "…"
    return s


def _rows(year: int):
    path = cvm_file(f"CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_{year}.zip")
    yield from iter_zip_csv(path, rf"ipe_cia_aberta_{year}\.csv$")


def build_year(year: int, known: set[int] | None = None) -> list[dict]:
    # 1) última versão de cada protocolo
    latest: dict[str, dict] = {}
    for r in _rows(year):
        kind = kind_of(r["Categoria"], r["Tipo"], r["Especie"])
        if not kind:
            continue
        key = r["Protocolo_Entrega"] or r["Link_Download"]
        prev = latest.get(key)
        if prev is None or (to_int(r["Versao"]) or 0) >= (to_int(prev["Versao"]) or 0):
            r["_k"] = kind
            latest[key] = r

    out: list[dict] = []
    for r in latest.values():
        kind = r["_k"]
        raw = fix_text(r["Assunto"])
        cats, flags = C.classify(r["Categoria"], r["Tipo"], r["Especie"], raw)
        a = norm(raw)
        if not _keep(kind, cats, flags, a):
            continue
        cd = to_int(r["Codigo_CVM"])
        d = r["Data_Entrega"] or r["Data_Referencia"]
        if not cd or not d:
            continue
        ev = {"d": d, "cd": cd, "k": kind, "c": cats}
        if flags:
            ev["f"] = flags
        s = clean_subject(raw)
        if s:
            ev["s"] = s
        ref = r["Data_Referencia"]
        if ref and ref != d and kind in ("AGE", "PJ", "PP"):
            ev["r"] = ref
        m = _LINK.search(r["Link_Download"] or "")
        if m:
            ev["u"] = ".".join(m.groups())
        ev["i"] = C.importance(kind, cats, flags)
        if known is not None and cd not in known:
            ev["n"] = r["Nome_Companhia"].strip()
        ev["_a"] = a
        ev["_en"] = C.is_english(raw)
        out.append(ev)

    out = _drop_duplicates(out)
    _opa_context(out)
    for ev in out:
        ev.pop("_a", None)
        ev.pop("_en", None)
    out.sort(key=lambda e: (e["d"], e["i"], e.get("u", "")), reverse=True)
    return out


def _drop_duplicates(evs: list[dict]) -> list[dict]:
    """Remove repetição do mesmo assunto no mesmo dia e a versão em inglês quando existe a em português."""
    by: dict[tuple, list[dict]] = defaultdict(list)
    for e in evs:
        by[(e["cd"], e["d"], e["k"])].append(e)
    keep: list[dict] = []
    for group in by.values():
        seen: set[str] = set()
        has_pt = any(not e["_en"] for e in group)
        for e in sorted(group, key=lambda e: e.get("u", ""), reverse=True):
            if e["_en"] and has_pt and e["k"] in ("FR", "CM", "AV"):
                continue
            key = e["_a"]
            if key and key in seen:
                continue
            seen.add(key)
            keep.append(e)
    return keep


def _opa_context(evs: list[dict]) -> None:
    """"Oferta pública de ações" é ambíguo. Se a companhia tem OPA em curso (edital ou evento
    de OPA a até 150 dias), o comunicado ambíguo passa a ser tratado como OPA."""
    import datetime as dt

    opa_dates: dict[int, list[dt.date]] = defaultdict(list)
    for e in evs:
        if e["c"][0] == "OPA":
            opa_dates[e["cd"]].append(dt.date.fromisoformat(e["d"]))
    for e in evs:
        if "OPA" in e["c"] or e["cd"] not in opa_dates or not C.P_OFERTA_AMBIGUA.search(e["_a"]):
            continue
        d = dt.date.fromisoformat(e["d"])
        if any(abs((d - x).days) <= 150 for x in opa_dates[e["cd"]]):
            e["c"] = ["OPA"] + [c for c in e["c"] if c not in ("CAPITAL", "OTHER")]
            e["i"] = max(e["i"], C.importance(e["k"], e["c"], e.get("f", [])))


def build(years: list[int] | None = None, known: set[int] | None = None) -> dict[int, list[dict]]:
    y = today().year
    years = years or [y - 2, y - 1, y]
    res = {}
    for yr in years:
        res[yr] = build_year(yr, known)
        log(f"eventos {yr}: {len(res[yr])}")
    return res


if __name__ == "__main__":
    import collections
    import sys

    yr = int(sys.argv[1]) if len(sys.argv) > 1 else today().year
    evs = build_year(yr)
    print(len(evs), "eventos")
    print(collections.Counter(e["k"] for e in evs).most_common())
    print(collections.Counter(e["c"][0] for e in evs).most_common())
    print(collections.Counter(e["i"] for e in evs).most_common())
    for e in evs[:12]:
        print(e)
