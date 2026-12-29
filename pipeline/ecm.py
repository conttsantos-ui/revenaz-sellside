"""Ofertas públicas registradas na CVM (Resolução CVM 160): ações e OPAs de rito automático."""
from __future__ import annotations

from .common import cvm_file, digits, iter_zip_csv, log, norm, rnd, title_pt, to_float, today

ZIP = "OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip"
EQUITY = {"acoes", "units", "certificados de deposito de acoes", "bonus de subscricao"}
STATUS = {
    "oferta encerrada": "ENC",
    "registro concedido": "REG",
    "aguardando bookbuilding": "BOOK",
    "registro caducado": "CAD",
    "oferta revogada": "REV",
    "requerimento expirado": "EXP",
    "oferta suspensa": "SUSP",
}


def _short_bank(name: str) -> str:
    n = title_pt(name.strip())
    for cut in (" Corretora", " Assessoria", " Investment Banking", " Distribuidora", " S/A", " S.A.", " S.A", " Ltda", " CTVM", " DTVM"):
        i = n.find(cut)
        if i > 3:
            n = n[:i]
    n = n.replace("Banco ", "").strip()[:28]
    for wrong, right in (("Itau Bba", "Itaú BBA"), ("Itaú Bba", "Itaú BBA"), ("Btg Pactual", "BTG Pactual"), ("Xp ", "XP "), ("Ubs Bb", "UBS BB"), ("Bofa", "BofA")):
        n = n.replace(wrong, right)
    return n


def build(by_cnpj: dict[str, int], since_year: int | None = None) -> dict:
    since = f"{since_year or today().year - 2}-01-01"
    offers, opas = [], []
    for r in iter_zip_csv(cvm_file(ZIP), r"oferta_resolucao_160\.csv$"):
        if norm(r["Valor_Mobiliario"]) not in EQUITY or (r["Data_requerimento"] or "") < since:
            continue
        tipo = r["Tipo_requerimento"].strip()
        qty, val = to_float(r["Qtde_Total_Registrada"]) or 0, to_float(r["Valor_Total_Registrado"]) or 0
        rec = {
            "d": r["Data_requerimento"],
            "reg": r["Data_Registro"] or None,
            "enc": r["Data_Encerramento"] or None,
            "st": STATUS.get(norm(r["Status_Requerimento"]), "?"),
            "cd": by_cnpj.get(digits(r["CNPJ_Emissor"])),
            "n": title_pt(r["Nome_Emissor"].strip()),
            "q": int(qty) or None,
            "v": round(val) or None,
            "px": rnd(val / qty, 4) if qty and val else None,
            "lead": _short_bank(r["Nome_Lider"]) or None,
        }
        if norm(tipo).startswith("opa"):
            rec["ctl"] = 1 if "controlador" in norm(tipo) else 0
            rec["cash"] = 1 if "dinheiro" in norm(tipo) else 0
            opas.append({k: v for k, v in rec.items() if v is not None})
        else:
            rec["tp"] = "P" if norm(r["Tipo_Oferta"]).startswith("prim") else "S" if norm(r["Tipo_Oferta"]).startswith("sec") else "M"
            rec["ipo"] = 1 if norm(r["Oferta_inicial"]) == "s" else None
            rec["pub"] = r["Publico_alvo"].strip() or None
            if r["Destinacao_recursos"].strip() and norm(r["Destinacao_recursos"]) != "nao aplicavel":
                rec["uso"] = r["Destinacao_recursos"].strip()[:140]
            offers.append({k: v for k, v in rec.items() if v is not None})
    offers.sort(key=lambda x: x["d"], reverse=True)
    opas.sort(key=lambda x: x["d"], reverse=True)
    log(f"ofertas: {len(offers)} de ações, {len(opas)} OPAs de rito automático")
    return {"offers": offers, "opas": opas}
