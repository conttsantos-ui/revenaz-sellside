"""Quadro de situações especiais: junta os sinais de cada companhia.

Cada sinal tem uma tese (código), uma data, um peso e um texto curto. A soma dos pesos,
com desconto pelo tempo decorrido, dá a "intensidade de sinais" (0-100). É um índice de
quanto está acontecendo na companhia, não uma recomendação de compra ou venda.
"""
from __future__ import annotations

import datetime as dt
import math
import re
import statistics
from collections import defaultdict

from .common import log, norm, today
from .companies import DISTRESS_CODES

THESES = {
    "OPA": "OPA em andamento",
    "PUT": "Pós-leilão: período de put",
    "TAG": "Troca de controle / tag along",
    "DELIST": "Fechamento de capital",
    "MNA": "M&A em andamento",
    "RUMOR": "Rumor e questionamento",
    "DISTRESS": "Reestruturação / distressed",
    "STAKE": "Acúmulo de participação",
    "SELLDOWN": "Redução de participação",
    "INSIDER": "Insiders comprando",
    "INSIDER_V": "Insiders vendendo",
    "BUYBACK": "Recompra relevante",
    "ACTIV": "Ativismo societário",
    "RIGHTS": "Evento de capital / direitos",
    "RECESSO": "Reorganização com recesso",
    "EXTRA": "Distribuição extraordinária",
    "PILL": "Poison pill em jogo",
    "ACCT": "Alerta contábil",
    "SPLIT": "Grupamento / cotação mínima",
    "CADE": "Ato de concentração no CADE",
    "LEVER": "Alavancagem elevada",
    "PX_UP": "Alta forte no mês",
    "PX_DOWN": "Queda forte no mês",
}
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
HALF_LIFE = 45.0  # dias: um evento perde metade do peso a cada 45 dias
_CTRL_CHANGE = re.compile(r"(alienacao|aquisicao|transferencia|mudanca|troca|venda|compra) (d[eo] |do bloco de )?controle|novo controlador|controle acionario")
_ROTINA = re.compile(r"relatorio|mensal|\brma\b|monitoramento|\bpmp\b|prestacao de contas|ata d[ae]")
SITUACAO = {"RJ": "em recuperação judicial", "RE": "em recuperação extrajudicial", "FAL": "falida", "LIQJ": "em liquidação judicial", "LIQE": "em liquidação extrajudicial"}


def _decay(d: str, hoje: dt.date, half: float = HALF_LIFE) -> float:
    days = max(0, (hoje - dt.date.fromisoformat(d)).days)
    return math.exp(-math.log(2) * days / half)


def _mi(v: float) -> str:
    a = abs(v)
    if a >= 1e9:
        return f"R$ {v / 1e9:.1f} bi".replace(".", ",")
    if a >= 1e6:
        return f"R$ {v / 1e6:.1f} mi".replace(".", ",")
    return f"R$ {v / 1e3:.0f} mil"


def build(
    companies: list[dict],
    events: list[dict],
    opas: list[dict],
    insiders: dict,
    buybacks: list[dict],
    fundamentals: list[dict],
    ownership: list[dict],
    cade_hits: dict[int, list[dict]] | None = None,
    offers: list[dict] | None = None,
    prices: list[dict] | None = None,
) -> list[dict]:
    hoje = today()
    iso = hoje.isoformat()

    def since(days: int) -> str:
        return (hoje - dt.timedelta(days=days)).isoformat()

    sig: dict[int, list[dict]] = defaultdict(list)

    def add(cd: int, t: str, d: str, w: float, x: str, decay: bool = True, u: str | None = None) -> None:
        s = {"t": t, "d": d, "w": round(w * (_decay(d, hoje) if decay else 1.0), 1), "x": x}
        if u:
            s["u"] = u
        sig[cd].append(s)

    co = {c["cd"]: c for c in companies}

    # --- OPAs
    opa_cds: set[int] = set()
    for o in opas:
        st, cd = o["st"], o["cd"]
        tipo = set(o.get("tipo") or [])
        if st in ("EDIT", "ANUN", "DATA"):
            opa_cds.add(cd)
            px = f" a R$ {o['px']:.2f}".replace(".", ",") if o.get("px") else ""
            leil = f", leilão em {o['dl'][8:]}/{o['dl'][5:7]}/{o['dl'][:4]}" if o.get("dl") and o["dl"] >= iso else ""
            fase = {"EDIT": "edital publicado", "ANUN": "anunciada, sem edital", "DATA": "edital publicado, sem resultado identificado"}[st]
            add(cd, "OPA", o["ult"], 40 if st == "EDIT" else 30, f"OPA {fase}{px}{leil}", decay=False)
            if "cancel" in tipo or "saida_nm" in tipo or "conversao" in tipo:
                add(cd, "DELIST", o["ult"], 10, "A OPA visa cancelamento de registro ou saída de segmento", decay=False)
            if "controle" in tipo:
                ref = o.get("ctl")
                extra = f"; bloco de controle negociado a R$ {ref['p']:.2f}".replace(".", ",") if ref else ""
                add(cd, "TAG", o["ult"], 12, f"OPA por alienação de controle{extra}", decay=False)
        elif st == "POS":
            opa_cds.add(cd)
            add(cd, "PUT", o["ult"], 20, "Leilão realizado: quem não vendeu ainda pode vender ao ofertante por prazo curto (em regra, 30 dias)", decay=True)
        elif st == "DISC":
            add(cd, "PILL", o["ult"], 18, "Obrigação de OPA em discussão (dispensa, CVM ou arbitragem)")
        elif st == "CANC":
            add(cd, "OPA", o["ult"], 14, "OPA não realizada ou cancelada: preço de tela pode ter ficado sem âncora")

    # --- eventos do feed
    per: dict[int, list[dict]] = defaultdict(list)
    for e in events:
        if e["d"] >= since(365):
            per[e["cd"]].append(e)
    for cd, evs in per.items():
        evs.sort(key=lambda e: e["d"], reverse=True)
        seen: dict[str, int] = defaultdict(int)

        def once(t: str, cap: int) -> bool:
            seen[t] += 1
            return seen[t] <= cap

        for e in evs:
            cats, flags, d = e["c"], set(e.get("f") or []), e["d"]
            s = e.get("s") or ""
            ns = norm(s)
            main = cats[0]
            short = (s[:117] + "…") if len(s) > 118 else s
            u = e.get("u")
            if "pilula" in flags and d >= since(240) and once("PILL", 2):
                add(cd, "PILL", d, 16, short or "Deliberação sobre a cláusula de OPA por atingimento de participação", u=u)
            if main == "MNA" and e["k"] in ("FR", "CM") and d >= since(240) and once("MNA", 4):
                w = 16 if e["i"] >= 3 else 9
                if "rescisao" in flags:
                    w, short = 10, "Operação desfeita: " + short
                elif "conclusao" in flags:
                    w = 7
                add(cd, "MNA", d, w, short, u=u)
            if (main in ("CTRL", "MNA", "OPA")) and _CTRL_CHANGE.search(ns) and d >= since(300) and cd not in opa_cds and once("TAG", 2):
                add(cd, "TAG", d, 20, short, u=u)
            if main == "DELIST" and d >= since(300) and once("DELIST", 2):
                add(cd, "DELIST", d, 22, short, u=u)
            if main == "RUMOR" and d >= since(120) and once("RUMOR", 2):
                add(cd, "RUMOR", d, 8, short or "Esclarecimento sobre notícia ou oscilação atípica", u=u)
            if main == "DISTRESS" and d >= since(240) and not _ROTINA.search(ns) and once("DISTRESS", 3):
                add(cd, "DISTRESS", d, 12, short or "Documento de recuperação judicial ou extrajudicial", u=u)
            if main == "STAKE" and e["k"] == "P12" and d >= since(180):
                if "compra" in flags and once("STAKE", 3):
                    add(cd, "STAKE", d, 9, short or "Aquisição de participação relevante (art. 12)", u=u)
                elif "venda" in flags and once("SELLDOWN", 2):
                    add(cd, "SELLDOWN", d, 5, short or "Alienação de participação relevante (art. 12)", u=u)
            if main == "ACTIV" and d >= since(240) and once("ACTIV", 3):
                add(cd, "ACTIV", d, 14, short or "Pedido de acionista (voto múltiplo, convocação ou procuração)", u=u)
            if "recesso" in flags and d >= since(180) and once("RECESSO", 2):
                add(cd, "RECESSO", d, 13, short, u=u)
            if "preferencia" in flags and main == "CAPITAL" and d >= since(120) and once("RIGHTS", 2):
                add(cd, "RIGHTS", d, 9, short, u=u)
            if "extraordinario" in flags and d >= since(150) and once("EXTRA", 2):
                add(cd, "EXTRA", d, 10, short, u=u)
            if main == "ACCT" and d >= since(240) and once("ACCT", 2):
                add(cd, "ACCT", d, 9, short or "Mudança de auditor", u=u)
            if main == "SPLIT" and d >= since(180) and once("SPLIT", 1):
                add(cd, "SPLIT", d, 5, short, u=u)

    # --- situação do emissor e balanço
    fund = {f["cd"]: f for f in fundamentals}
    for c in companies:
        if c.get("e") in DISTRESS_CODES:
            antigo = (c.get("ed") or iso) < since(540)  # processo antigo pesa menos
            add(c["cd"], "DISTRESS", c.get("ed") or iso, 8 if antigo else 16, f"Companhia {SITUACAO.get(c['e'], 'em situação especial')} no cadastro da CVM", decay=False)
    for cd, f in fund.items():
        if f.get("fin"):
            continue
        pl, dl, eb, dcp, cx = f.get("pl"), f.get("dl"), f.get("ebitda"), f.get("dcp"), f.get("cx")
        if pl is not None and pl < 0 and (f.get("ta") or 0) > 50:
            add(cd, "DISTRESS", f.get("bd") or iso, 9, f"Patrimônio líquido negativo ({_mi(pl * 1e6)})", decay=False)
        if dl and eb and eb > 0 and dl / eb >= 4.5 and dl > 200:
            add(cd, "LEVER", f.get("bd") or iso, 8, f"Dívida líquida de {dl / eb:.1f}x o EBITDA dos últimos 12 meses".replace(".", ","), decay=False)
        if dcp and cx is not None and dcp > 2 * max(cx, 1) and dcp > 300 and eb is not None and dcp > 1.5 * max(eb, 1):
            add(cd, "LEVER", f.get("bd") or iso, 8, f"Dívida de curto prazo de {_mi(dcp * 1e6)} contra caixa de {_mi(cx * 1e6)}", decay=False)

    # --- insiders (últimos 3 meses de referência)
    months = sorted({m["m"] for m in insiders.get("monthly", [])})[-3:]
    agg: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for m in insiders.get("monthly", []):
        if m["m"] in months:
            g = "adm" if m["g"] in ("DIR", "CA", "CF", "OE") else m["g"]
            agg[m["cd"]][g] += (m.get("bv") or 0) - (m.get("sv") or 0)
            agg[m["cd"]][g + "_b"] += m.get("bv") or 0
    ref = (months[-1] + "-28") if months else iso
    em_troca = opa_cds | {cd for cd, ss in sig.items() if any(s["t"] == "TAG" for s in ss)}
    for cd, a in agg.items():
        if cd in em_troca:  # compra e venda de bloco de controle não é sinal de insider
            continue
        if a["adm"] >= 1e6 and a["adm"] >= 0.6 * a["adm_b"]:
            add(cd, "INSIDER", ref, min(18, 8 + 2.5 * math.log10(a["adm"] / 1e6 + 1) * 3), f"Administradores compraram {_mi(a['adm'])} líquidos em 3 meses", decay=False)
        elif a["adm"] <= -5e6:
            add(cd, "INSIDER_V", ref, 4, f"Administradores venderam {_mi(-a['adm'])} líquidos em 3 meses", decay=False)
        if a["CTRL"] >= 10e6:
            add(cd, "INSIDER", ref, min(16, 8 + 2 * math.log10(a["CTRL"] / 1e7 + 1) * 3), f"Controlador comprou {_mi(a['CTRL'])} líquidos em 3 meses", decay=False)

    # --- recompras ativas
    ativos: dict[int, dict] = {}
    for b in buybacks:  # só o programa ativo mais recente de cada companhia
        if b.get("st") == "A" and b.get("pct") and (b["cd"] not in ativos or (b.get("ini") or "") > (ativos[b["cd"]].get("ini") or "")):
            ativos[b["cd"]] = b
    for b in ativos.values():
        if True:
            if b["pct"] >= 3:
                add(b["cd"], "BUYBACK", b.get("ini") or iso, min(14, 6 + b["pct"]), f"Programa de recompra ativo de {b['pct']:.1f}% das ações em circulação".replace(".", ","), decay=False)

    # --- ofertas de ações em andamento
    for o in offers or []:
        if o.get("cd") and o.get("st") in ("REG", "BOOK") and (o.get("d") or "") >= since(120):
            add(o["cd"], "RIGHTS", o["d"], 8, "Oferta pública de ações em andamento")

    # --- CADE
    for cd, hits in (cade_hits or {}).items():
        for h in hits[:2]:
            if h["d"] >= since(240):
                add(cd, "CADE", h["d"], 9 if h.get("open") else 5, h["x"])

    # --- preço: quem andou muito mais, ou muito menos, do que o mercado no último mês fechado
    movers = [r for r in (prices or []) if r.get("m1") is not None and r.get("n", 0) >= 3]
    if len(movers) >= 30:
        med = statistics.median(r["m1"] for r in movers)
        best: dict[int, dict] = {}
        for r in movers:  # uma classe por companhia: a que mais fundos carregam
            if r["cd"] not in best or r["n"] > best[r["cd"]]["n"]:
                best[r["cd"]] = r
        for cd, r in best.items():
            ex = r["m1"] - med
            # precisa destoar do mercado e também ser grande em termos absolutos
            if (ex >= 30 and r["m1"] >= 25) or (ex <= -25 and r["m1"] <= -15):
                sobe = ex > 0
                txt = f"{r['t']} {'subiu' if sobe else 'caiu'} {abs(r['m1']):.0f}% em {MESES[int(r['d'][5:7]) - 1]}; a mediana do mercado foi de {med:+.0f}%"
                if r.get("m3") is not None:
                    txt += f". Em 3 meses: {r['m3']:+.0f}%"
                add(cd, "PX_UP" if sobe else "PX_DOWN", r["d"], 12 if abs(ex) >= 45 else 8, txt)

    own = {o["cd"]: o for o in ownership}
    out = []
    for cd, ss in sig.items():
        if cd not in co:
            continue
        ss.sort(key=lambda s: (-s["w"], s["d"]))
        # cada tese conta no máximo 40 pontos, para que um único tema não domine
        by_t: dict[str, float] = defaultdict(float)
        for s in ss:
            by_t[s["t"]] = min(40.0, by_t[s["t"]] + s["w"])
        score = sum(by_t.values())
        if "INSIDER_V" in by_t and len(by_t) == 1:
            continue
        tags = [t for t, _ in sorted(by_t.items(), key=lambda kv: -kv[1])]
        rec = {"cd": cd, "sc": int(round(min(100.0, score))), "tg": tags, "sg": ss[:9], "ult": max(s["d"] for s in ss)}
        o = own.get(cd)
        if o and o.get("ctl") is None:
            rec["disp"] = 1  # sem controlador declarado
        out.append(rec)
    out.sort(key=lambda r: (-r["sc"], r["cd"]))
    log(f"situações: {len(out)} companhias com sinais; {sum(1 for r in out if r['sc'] >= 40)} com intensidade >= 40")
    return out
