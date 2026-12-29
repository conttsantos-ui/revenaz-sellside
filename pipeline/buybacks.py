"""Programas de recompra de ações (dataset de eventos da CVM)."""
from __future__ import annotations

from collections import defaultdict

from .common import cvm_file, digits, iter_zip_csv, log, norm, rnd, to_float, today

ZIP = "CIA_ABERTA/EVENTOS/RECOMPRA_ACOES/DADOS/cia_aberta_recompra_acoes.zip"


def build(by_cnpj: dict[str, int], since_year: int | None = None) -> list[dict]:
    path = cvm_file(ZIP)
    since = f"{since_year or today().year - 2}-01-01"
    qty: dict[str, list[dict]] = defaultdict(list)
    for r in iter_zip_csv(path, r"recompra_acoes_quantidades\.csv$"):
        qty[r["ID_Programa"]].append(r)
    brokers: dict[str, list[str]] = defaultdict(list)
    for r in iter_zip_csv(path, r"recompra_acoes_intermediarios\.csv$"):
        if r["Intermediario"].strip():
            brokers[r["ID_Programa"]].append(r["Intermediario"].strip())

    out = []
    hoje = today().isoformat()
    for r in iter_zip_csv(path, r"recompra_acoes\.csv$"):
        cd = by_cnpj.get(digits(r["CNPJ_Companhia"]))
        ini, fim = r["Data_Deliberacao"], r["Data_Final_Prazo"]
        sit = norm(r["Situacao"])
        ativo = sit == "em andamento" and (not fim or fim >= hoje)
        if not cd or not ini or (ini < since and not ativo):
            continue
        circ = oper = 0.0
        classes = []
        for q in qty.get(r["ID_Programa"], []):
            c, o = to_float(q["Quantidade_Circulacao"]) or 0, to_float(q["Quantidade_Operacao"]) or 0
            circ += c
            oper += o
            if o:
                classes.append({"t": "ON" if norm(q["Tipo_Acao"]).startswith("ord") else "PN", "q": int(o), "ff": int(c)})
        if not oper:
            oper = (to_float(r["Quantidade_Acoes_Ordinarias"]) or 0) + (to_float(r["Quantidade_Acoes_Preferenciais"]) or 0)
        rec = {
            "id": int(r["ID_Programa"]),
            "cd": cd,
            "ini": ini,
            "fim": fim or None,
            "st": "A" if ativo else "E",
            "q": int(oper) or None,
            "ff": int(circ) or None,
            "pct": rnd(100 * oper / circ, 2) if circ and oper and oper <= circ else None,
        }
        if classes:
            rec["cl"] = classes
        if r["Finalidade_Compra"].strip():
            rec["fin"] = r["Finalidade_Compra"].strip()[:160]
        if brokers.get(r["ID_Programa"]):
            rec["nb"] = len(brokers[r["ID_Programa"]])
        out.append({k: v for k, v in rec.items() if v is not None})
    out.sort(key=lambda x: (x["st"], x["ini"]), reverse=False)
    out.sort(key=lambda x: x["ini"], reverse=True)
    out.sort(key=lambda x: x["st"])
    log(f"recompras: {len(out)} programas ({sum(1 for x in out if x['st'] == 'A')} em andamento)")
    return out
