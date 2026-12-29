"""Orquestra o pipeline e grava os JSON que o terminal lê (terminal/data/).

    python -m pipeline.build                 # tudo
    python -m pipeline.build --skip cade     # sem o crawler do Diário Oficial
    python -m pipeline.build --no-docs       # sem baixar editais de OPA
    python -m pipeline.build --cade-since 2025-01-01
"""
from __future__ import annotations

import argparse
import re
import datetime as dt
import json
import time
from collections import Counter, defaultdict

from . import buybacks, cade, companies, ecm, events, fundamentals, insiders, macro, opa, ownership, prices, situations
from .classify import CATS, FLAGS, SPECIAL
from .common import OUT, digits, log, today, write_json
from .match import Matcher
from .sectors import cnae_label, cnae_macro


def _cade(cos: list[dict], since: dt.date, big: set[int]) -> tuple[list[dict], dict[int, list[dict]]]:
    rows = cade.build(since)
    m = Matcher([c for c in cos if c.get("r") == "A"], big)
    hits: dict[int, list[dict]] = defaultdict(list)
    closed = {"APROVADO", "RESTRICOES", "REPROVADO", "ARQUIVADO", "NAO_CONHECIDO"}
    for r in rows:
        cn = r.pop("cnae", None)
        if cn:
            r["sn"], r["sm"] = cnae_label(cn), cnae_macro(cn)
        r.pop("ed", None)  # número do edital: a página não usa
        if r.get("sec"):   # o texto do edital às vezes emenda a data do despacho no setor
            r["sec"] = re.sub(r"\s*\.\s*Em \d.*$", "", r["sec"]).strip(" .,;") or None
        cds = []
        for p in r.get("p", []):
            c = m.find(p)
            if c and c["cd"] not in cds:
                cds.append(c["cd"])
        if cds:
            r["cds"] = cds
            partes = " / ".join(r["p"][:3]) + ("…" if len(r["p"]) > 3 else "")
            for cd in cds:
                hits[cd].append({"d": r.get("d") or r.get("dd"), "x": f"AC no CADE: {partes}"[:150], "open": r.get("st") not in closed})
    for v in hits.values():
        v.sort(key=lambda h: h["d"] or "", reverse=True)
    log(f"CADE: {sum(1 for r in rows if r.get('cds'))} atos ligados a {len(hits)} companhias abertas")
    return rows, hits


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip", default="", help="etapas a pular, separadas por vírgula: cade, prices, macro")
    ap.add_argument("--no-docs", action="store_true", help="não baixar editais de OPA")
    ap.add_argument("--cade-since", default=None, help="data inicial do CADE (AAAA-MM-DD)")
    ap.add_argument("--years", type=int, default=3, help="anos de eventos societários")
    a = ap.parse_args(argv)
    skip = {s.strip() for s in a.skip.split(",") if s.strip()}
    t0 = time.time()
    hoje = today()
    OUT.mkdir(parents=True, exist_ok=True)

    cos = companies.build()
    by_cnpj = {digits(c["cnpj"]): c["cd"] for c in cos if c.get("cnpj")}
    known = {c["cd"] for c in cos}

    years = list(range(hoje.year - a.years + 1, hoje.year + 1))
    ev_by_year = events.build(years, known)
    recent = [e for y in years[-2:] for e in ev_by_year.get(y, [])]

    own = ownership.build(by_cnpj)
    fund = fundamentals.build(by_cnpj, fre_shares=own["shares"])
    ins = insiders.build(by_cnpj)
    bb = buybacks.build(by_cnpj)
    ofertas = ecm.build(by_cnpj)
    opas = opa.build(recent, ofertas["opas"], read_docs=not a.no_docs, trades=ins["trades"])

    cade_rows, cade_hits = [], {}
    if "cade" not in skip:
        since = dt.date.fromisoformat(a.cade_since) if a.cade_since else dt.date(hoje.year - 2, 1, 1)
        try:
            big = {f["cd"] for f in fund if (f.get("ta") or 0) >= 3000}  # ativo total acima de R$ 3 bi
            cade_rows, cade_hits = _cade(cos, since, big)
        except Exception as e:  # o portal do DOU fora do ar não derruba o resto
            log(f"CADE indisponível: {e}")

    mac = {}
    if "macro" not in skip:
        try:
            mac = macro.build()
        except Exception as e:
            log(f"macro indisponível: {e}")

    quotes = None
    if "prices" not in skip:
        try:
            quotes = prices.build({t for c in cos for t in c.get("t", [])})
        except Exception as e:
            log(f"cotações indisponíveis: {e}")
    if quotes:  # um ticker manual que não negocia é descartado
        traded = {q["t"] for q in quotes["quotes"]}
        for c in cos:
            if c.get("t"):
                c["t"] = [t for t in c["t"] if t in traded] or c["t"]

    sit = situations.build(cos, recent, opas, ins, bb, fund, own["holders"], cade_hits, ofertas["offers"])

    # ---- gravação
    sizes = {}

    def put(name: str, rows, **kw) -> None:
        p = write_json(name, rows, **kw)
        sizes[name] = p.stat().st_size

    for c in cos:  # o CNPJ da companhia é público, mas não é usado pela interface
        c.pop("cnpj", None)
    put("companies.json", cos)
    for y, evs in ev_by_year.items():
        put(f"events_{y}.json", evs)
    put("opas.json", opas)
    put("situations.json", sit)
    put("insiders.json", ins["monthly"])
    put("trades.json", ins["trades"])
    put("buybacks.json", bb)
    put("fundamentals.json", fund)
    put("ownership.json", own["holders"])
    put("offerings.json", ofertas["offers"])
    put("cade.json", cade_rows)
    put("lastpx.json", ins["lastpx"])
    if quotes:
        put("quotes.json", quotes["quotes"])

    ev_all = [e for evs in ev_by_year.values() for e in evs]
    manifest = {
        "built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "today": hoje.isoformat(),
        "asof": {
            "events": max((e["d"] for e in ev_all), default=None),
            "insiders": ins.get("asof"),
            "fundamentals": max((f["bd"] for f in fund if f.get("bd")), default=None),
            "ownership": own.get("year"),
            "cade": max((r.get("d") or "" for r in cade_rows), default=None) or None,
            "quotes": quotes["asof"] if quotes else None,
            "ptax": (mac.get("cambio", {}).get("USD") or {}).get("d"),
        },
        "counts": {
            "companies": len(cos),
            "listed": sum(1 for c in cos if c.get("t")),
            "events": {str(y): len(v) for y, v in ev_by_year.items()},
            "opas": len(opas),
            "opas_open": sum(1 for o in opas if o["st"] in ("EDIT", "ANUN", "DATA", "POS", "DISC")),
            "situations": len(sit),
            "cade": len(cade_rows),
            "buybacks_active": sum(1 for b in bb if b.get("st") == "A"),
            "fundamentals": len(fund),
            "ownership": len(own["holders"]),
            "offerings": len(ofertas["offers"]),
            "trades": len(ins["trades"]),
        },
        "years": years,
        "cats": CATS,
        "special": sorted(SPECIAL),
        "flags": sorted(FLAGS) + ["compra", "venda"],
        "kinds": events.KINDS,
        "theses": situations.THESES,
        "opa_status": opa.STATUS,
        "cade_status": cade.DECISION_LABEL,
        "cade_types": cade.TYPE_LABEL,
        "groups": insiders.GROUP_LABEL,
        "macro": mac,
        "files": sizes,
        "ev_stats": dict(Counter(e["c"][0] for e in ev_by_year.get(hoje.year, []))),
    }
    put("manifest.json", manifest, per_line=False)
    total = sum(sizes.values())
    log(f"pronto em {time.time() - t0:.0f}s: {len(sizes)} arquivos, {total / 1e6:.2f} MB em {OUT}")


if __name__ == "__main__":
    main()
