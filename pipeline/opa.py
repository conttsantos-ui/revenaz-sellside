"""Rastreador de OPAs (ofertas públicas de aquisição de ações).

Junta três fontes:
  1. os eventos de OPA do feed da CVM (edital, lançamento, laudo, leilão, resultado...),
  2. o texto do edital mais recente (tipo de oferta, ofertante, intermediária, data do leilão),
  3. o registro de OPAs de rito automático da CVM (quantidade e valor -> preço por ação).

O preço só é dado como certo quando vem do registro da CVM ou de conferência manual
(pipeline/manual/opa.json). O que é lido do edital por expressão regular sai marcado como
candidato, para ser conferido no documento.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import docs
from .common import log, norm, title_pt, today

MANUAL = Path(__file__).parent / "manual" / "opa.json"
MES = {m: i + 1 for i, m in enumerate("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split())}
GAP = 270  # dias sem eventos que separam duas OPAs da mesma companhia

STATUS = {
    "ANUN": "Anunciada / em registro",
    "EDIT": "Edital publicado",
    "LEIL": "Leilão realizado",
    "POS": "Pós-leilão (aquisições supervenientes)",
    "CANC": "Não realizada / cancelada",
    "DISC": "Obrigação de OPA em discussão (dispensa, CVM, arbitragem)",
    "DATA": "Data do leilão passou, sem resultado identificado",
    "ENC": "Encerrada",
}
TIPOS = {
    "controle": r"alienacao d[eo] controle|aquisicao d[eo] controle|tag[- ]along",
    "cancel": r"cancelamento d[eo] registro|fechamento de capital",
    "conversao": r"conversao d[eo] registro",
    "saida_nm": r"saida do novo mercado|saida d[eo] segmento",
    "voluntaria": r"voluntari",
    "parcial": r"\bparcial\b",
    "aumento": r"aumento de participacao",
    "permuta": r"permuta|troca de acoes|valores mobiliarios dados em pagamento",
    "unificada": r"unificad",
    "concorrente": r"concorrente",
}
_PUT = re.compile(r"superveniente|periodo d[ae] put|opcao de venda|acoes remanescentes|\bput\b")
_PUT_FIM = re.compile(r"(resultado|encerramento|termino|fim) d[aoe]s? (opcao de venda|put|periodo|aquisicoes supervenientes)")
# Janela em que quem não vendeu no leilão ainda pode vender ao ofertante.
# Resolução CVM 215, art. 29: 30 dias (ofertas pedidas a partir de 1/10/2025); a regra anterior dava três meses.
PUT_DIAS, PUT_DIAS_ANTIGO, RCVM215 = 30, 92, "2025-10-01"
_CANCEL = re.compile(r"cancelamento d[oe] registro da opa|nao realizacao|revogacao d[ao] (opa|oferta)|desistencia d[ao] (opa|oferta)|indeferimento")
_DISC = re.compile(r"dispensa|arbitra|decisao (d[ao] )?(cvm|colegiado)|recurso ao colegiado")
_RESULT = re.compile(r"resultado d[oa] (leilao|opa|oferta)|leilao (realizado|concluido)|liquidacao (financeira )?d[oa] (leilao|oferta|opa)|encerramento d[ao] (opa|oferta)")


def _iso(day: str, mes: str, ano: str) -> str | None:
    m = MES.get(norm(mes))
    try:
        return dt.date(int(ano), m, int(re.sub(r"\D", "", day))).isoformat() if m else None
    except ValueError:
        return None


def read_edital(u: str) -> dict:
    """Campos lidos do texto do edital. Tudo aqui é automático e deve ser tratado como indício."""
    text = docs.text_of(u)
    if not text:
        return {}
    flat = re.sub(r"\s+", " ", text)
    out: dict = {}
    m = re.search(r"EDITAL D[EA] (?:[A-Z0-9ÇÃÕÁÉÍÓÚÂÊÔÀ,\-–]+ ){3,60}", flat)
    if m:
        out["title"] = m.group(0).strip()[:260]
    m = re.search(r"POR CONTA E ORDEM D[EAO]S? (.{3,110}?) (?:CNPJ|Companhia|INTERMEDIAD|\d)", flat, flags=re.I)
    if m:
        out["of"] = title_pt(m.group(1).strip(" ,–-"))[:90]
    m = re.search(r"INTERMEDIAD[AO] (?:E (?:COM )?GARANTI[A-Z]* (?:DE LIQUIDAÇÃO FINANCEIRA )?)?P(?:OR|EL[AO]) (.{3,120}?) (?:CNPJ|Filial|\d|ÍNDICE|SUMÁRIO)", flat, flags=re.I)
    if m:
        out["im"] = title_pt(m.group(1).strip(" ,–-"))[:80]
    tk = sorted(set(re.findall(r"(?:Código de Negociação[^:]{0,70}|Ticker B3): ?[“\"]?([A-Z]{4}\d{1,2})\b", flat)))
    if tk:
        out["tk"] = tk
    months = "|".join(["janeiro", "fevereiro", "mar[cç]o", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"])
    dates = Counter()
    for m in re.finditer(rf"(?:Leilão será realizado|Data do Leilão)[^.;]{{0,90}}?(\d{{1,2}})º? de ({months}) de (\d{{4}})", flat, flags=re.I):
        iso = _iso(m.group(1), m.group(2), m.group(3))
        if iso:
            dates[iso] += 2 if "será realizado" in m.group(0).lower() else 1
    if dates:
        out["dl"] = dates.most_common(1)[0][0]
    cand = Counter()
    for m in re.finditer(r"R\$ ?([\d.]+,\d{2,10}) ?\(([^)]{4,160})\)[^.;]{0,70}?(?:por|para cada|a cada) (?:a[cç][aã]o|unit)", flat, flags=re.I):
        v = float(m.group(1).replace(".", "").replace(",", "."))
        if 0.05 <= v <= 5000:
            cand[round(v, 6)] += 1
    if cand:
        out["pc"] = [v for v, _ in cand.most_common(4)]
        top = cand.most_common(2)
        if top[0][1] >= 2 and (len(top) == 1 or top[0][1] > top[1][1]):
            out["px_guess"] = top[0][0]
    out["txt"] = norm(flat[:6000])
    return out


def _load_manual() -> dict:
    if MANUAL.exists():
        return json.loads(MANUAL.read_text(encoding="utf-8"))
    return {}


def _ctrl_ref(trades: list[dict], cd: int, ini: str, ult: str) -> dict | None:
    """Maior compra do grupo controlador perto do caso: referência do preço pago pelo controle."""
    lo = (dt.date.fromisoformat(ini) - dt.timedelta(days=120)).isoformat()
    best = None
    for t in trades:
        if t["cd"] == cd and t["g"] == "CTRL" and t["o"] == "C" and lo <= t["d"] <= ult and t.get("p") and t["v"] >= 20e6:
            if best is None or t["v"] > best["v"]:
                best = t
    return {"d": best["d"], "p": best["p"], "q": best["q"], "a": best["a"]} if best else None


def build(events: list[dict], ecm_opas: list[dict] | None = None, read_docs: bool = True, trades: list[dict] | None = None) -> list[dict]:
    manual = _load_manual()
    merge = {int(k): int(v) for k, v in (manual.get("merge") or {}).items()}
    hoje = today()
    by: dict[int, list[dict]] = defaultdict(list)
    for e in events:
        if e["c"][0] == "OPA":
            by[merge.get(e["cd"], e["cd"])].append(e)

    cases: list[dict] = []
    for cd, evs in by.items():
        evs.sort(key=lambda e: e["d"])
        groups: list[list[dict]] = [[evs[0]]]
        for e in evs[1:]:
            gap = (dt.date.fromisoformat(e["d"]) - dt.date.fromisoformat(groups[-1][-1]["d"])).days
            if gap > GAP:
                groups.append([])
            groups[-1].append(e)
        for g in groups:
            editais = [e for e in g if e["k"] == "OPA"]
            subjects = " | ".join(norm(e.get("s", "")) for e in g)
            # um comunicado isolado que só cita "tag along" ou dispensa de OPA não é uma oferta
            strong = editais or re.search(r"\bopa\b|oferta publica", subjects)
            if not strong or (len(g) == 1 and not editais and re.search(r"dispensa|estatuto", subjects)):
                continue
            c: dict = {"cd": cd, "ini": g[0]["d"], "ult": g[-1]["d"], "n_ev": len(g)}
            info: dict = {}
            if editais:
                last = editais[-1]
                c["ed"], c["eu"], c["ne"] = last["d"], last.get("u"), len(editais)
                if read_docs:
                    # se o edital mais recente não pôde ser lido, usa o anterior e avisa
                    for i, ed in enumerate(reversed(editais)):
                        info = read_edital(ed["u"]) if ed.get("u") else {}
                        if info:
                            if i:
                                c["lido"] = ed["d"]
                            break
            blob = subjects + " | " + norm(info.get("title", "")) + " | " + info.get("txt", "")[:1500]
            c["tipo"] = [k for k, rx in TIPOS.items() if re.search(rx, blob)]
            for k in ("of", "im", "tk", "dl", "pc"):
                if info.get(k):
                    c[k] = info[k]
            # preço: registro da CVM > palpite do edital
            for o in ecm_opas or []:
                if o.get("cd") == cd and abs((dt.date.fromisoformat(o["d"]) - dt.date.fromisoformat(c["ult"])).days) <= GAP and o.get("px"):
                    c.update(px=o["px"], pxs="cvm", q=o.get("q"), v=o.get("v"))
                    if o.get("lead") and "im" not in c:
                        c["im"] = o["lead"]
                    break
            if "px" not in c and info.get("px_guess"):
                c.update(px=info["px_guess"], pxs="edital")

            # situação
            after_ed = [e for e in g if not editais or e["d"] >= editais[-1]["d"]]
            st = "EDIT" if editais else "ANUN"
            if any(_RESULT.search(norm(e.get("s", ""))) for e in after_ed):
                st = "LEIL"
            put = [e for e in after_ed if "superveniente" in e.get("f", []) or _PUT.search(norm(e.get("s", "")))]
            if put and (editais or st == "LEIL"):
                st = "POS"
                # a janela conta do último documento sobre ela (início, prorrogação, liquidação parcial); depois disso o caso está encerrado
                prazo = PUT_DIAS if c["ini"] >= RCVM215 else PUT_DIAS_ANTIGO
                c["pf"] = (dt.date.fromisoformat(put[-1]["d"]) + dt.timedelta(days=prazo)).isoformat()
                if c["pf"] < hoje.isoformat() or any(_PUT_FIM.search(norm(e.get("s", ""))) for e in put):
                    st = "ENC"
            if not editais and _DISC.search(subjects) and not re.search(r"protocolo|pedido de registro|lancamento|edital", subjects):
                st = "DISC"
            canc = [e for e in g if "rescisao" in e.get("f", []) or _CANCEL.search(norm(e.get("s", "")))]
            if canc and canc[-1]["d"] >= (editais[-1]["d"] if editais else g[0]["d"]):
                st = "CANC"
            if st == "EDIT" and c.get("dl") and c["dl"] < hoje.isoformat():
                st = "DATA"
            if st == "EDIT" and not c.get("dl") and (hoje - dt.date.fromisoformat(c["ed"])).days > 100:
                st = "ENC"  # edital antigo sem data lida: quase certamente já ocorreu
            if st in ("LEIL", "POS", "CANC", "DATA", "ANUN", "DISC") and (hoje - dt.date.fromisoformat(c["ult"])).days > 200:
                st = "ENC"
            c["st"] = st
            ref = _ctrl_ref(trades or [], cd, c["ini"], c["ult"])
            if ref:
                c["ctl"] = ref
            c["ev"] = [{k: e[k] for k in ("d", "k", "s", "u") if k in e} for e in reversed(g)][:14]
            key = f"{cd}:{c['ini'][:4]}"
            over = (manual.get("cases") or {}).get(key) or (manual.get("cases") or {}).get(str(cd))
            if over:
                c.update(over)
                if c.get("dl") and c["dl"] >= hoje.isoformat() and c["st"] in ("DATA", "ENC"):
                    c["st"] = "EDIT"
            cases.append(c)

    order = {"EDIT": 0, "ANUN": 1, "DISC": 2, "DATA": 3, "POS": 4, "LEIL": 5, "CANC": 6, "ENC": 7}
    cases.sort(key=lambda c: c["ult"], reverse=True)
    cases.sort(key=lambda c: order.get(c["st"], 9))
    log(f"OPAs: {len(cases)} casos " + str(dict(Counter(c['st'] for c in cases))))
    return cases
