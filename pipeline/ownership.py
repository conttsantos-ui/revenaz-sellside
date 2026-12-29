"""Estrutura acionária a partir do Formulário de Referência (FRE) da CVM.

Por companhia: acionistas diretos com participação informada (nome, % ON, % PN, % total,
controlador, parte de acordo de acionistas, data da última alteração), ações em circulação
(free float) e quantidade de ações do capital integralizado. CPF/CNPJ de acionistas não é exportado.
"""
from __future__ import annotations

from collections import defaultdict

from .common import cvm_file, digits, iter_zip_csv, log, norm, rnd, title_pt, to_float, today


def _zip(year: int):
    return cvm_file(f"CIA_ABERTA/DOC/FRE/DADOS/fre_cia_aberta_{year}.zip")


def _latest(path, member_rx: str) -> dict[str, list[dict]]:
    """Linhas da última versão do FRE de cada companhia (chave: CNPJ só dígitos)."""
    ver: dict[str, int] = {}
    rows: dict[str, list[dict]] = defaultdict(list)
    for r in iter_zip_csv(path, member_rx):
        k = digits(r["CNPJ_Companhia"])
        v = int(r["Versao"] or 0)
        if v > ver.get(k, -1):
            ver[k] = v
            rows[k] = []
        if v == ver[k]:
            rows[k].append(r)
    return rows


def _pct(s: str) -> float | None:
    v = to_float(s)
    return None if v is None else rnd(v, 2)


def build(by_cnpj: dict[str, int], year: int | None = None) -> dict:
    y = year or today().year
    try:
        path = _zip(y)
    except Exception:
        y -= 1
        path = _zip(y)

    pos = _latest(path, rf"fre_cia_aberta_posicao_acionaria_{y}\.csv$")
    dist = _latest(path, rf"fre_cia_aberta_distribuicao_capital_{y}\.csv$")
    cap = _latest(path, rf"fre_cia_aberta_capital_social_{y}\.csv$")

    shares: dict[int, tuple[int, int]] = {}
    for k, rows in cap.items():
        cd = by_cnpj.get(k)
        if not cd:
            continue
        pick = None
        for tipo in ("capital integralizado", "capital subscrito", "capital emitido"):
            cand = [r for r in rows if norm(r["Tipo_Capital"]) == tipo]
            if cand:
                pick = max(cand, key=lambda r: r["Data_Autorizacao_Aprovacao"] or "")
                break
        if pick:
            on, pn = int(to_float(pick["Quantidade_Acoes_Ordinarias"]) or 0), int(to_float(pick["Quantidade_Acoes_Preferenciais"]) or 0)
            if on or pn:
                shares[cd] = (on, pn)

    out = []
    for k, rows in pos.items():
        cd = by_cnpj.get(k)
        if not cd:
            continue
        holders = []
        outros = tes = None
        for r in rows:
            if r["ID_Acionista_Relacionado"].strip():
                continue  # segundo nível (quem está por trás do acionista direto)
            name = r["Acionista"].strip()
            n = norm(name)
            tot = _pct(r["Percentual_Total_Acoes_Circulacao"])
            if n == "outros":
                outros = tot
                continue
            if n in ("acoes tesouraria", "acoes em tesouraria"):
                tes = tot
                continue
            h = {
                "n": title_pt(name)[:70],
                "on": _pct(r["Percentual_Acao_Ordinaria_Circulacao"]),
                "pn": _pct(r["Percentual_Acao_Preferencial_Circulacao"]),
                "t": tot,
            }
            if r["Acionista_Controlador"].strip().upper() == "S":
                h["c"] = 1
            if r["Participante_Acordo_Acionistas"].strip().upper() == "S":
                h["a"] = 1
            if r["Residente_Exterior"].strip().upper() == "S":
                h["x"] = 1
            if r["Data_Ultima_Alteracao"].strip():
                h["dt"] = r["Data_Ultima_Alteracao"].strip()
            if not h["pn"]:
                h.pop("pn")
            holders.append({kk: v for kk, v in h.items() if v is not None})
        holders.sort(key=lambda h: -(h.get("t") or 0))
        rec: dict = {"cd": cd, "v": int(rows[0]["Versao"] or 0), "h": holders[:14]}
        if outros is not None:
            rec["out"] = outros
        if tes:
            rec["tes"] = tes
        d = dist.get(k)
        if d:
            d0 = d[0]
            rec["ff"] = _pct(d0["Percentual_Total_Acoes_Circulacao"])
            ffq = int(to_float(d0["Quantidade_Total_Acoes_Circulacao"]) or 0)
            if ffq:
                rec["ffq"] = ffq
            ffon, ffpn = _pct(d0["Percentual_Acoes_Ordinarias_Circulacao"]), _pct(d0["Percentual_Acoes_Preferenciais_Circulacao"])
            if ffpn:
                rec["ffon"], rec["ffpn"] = ffon, ffpn
            nh = sum(int(to_float(d0[c]) or 0) for c in ("Quantidade_Acionistas_PF", "Quantidade_Acionistas_PJ", "Quantidade_Acionistas_Investidores_Institucionais"))
            if nh:
                rec["nh"] = nh
                rec["ni"] = int(to_float(d0["Quantidade_Acionistas_Investidores_Institucionais"]) or 0)
        ctrl = sum(h.get("t") or 0 for h in holders if h.get("c"))
        rec["ctl"] = rnd(ctrl, 2) if ctrl else 0
        out.append(rec)
    out.sort(key=lambda r: r["cd"])
    log(f"estrutura acionária: {len(out)} companhias, {sum(len(r['h']) for r in out)} acionistas; {sum(1 for r in out if not r['ctl'])} sem controlador declarado")
    return {"holders": out, "shares": shares, "year": y}
