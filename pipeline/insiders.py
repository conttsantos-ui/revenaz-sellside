"""Negociações de insiders (formulário do art. 11 da RCVM 44, dataset VLMO da CVM).

A CVM publica a posição consolidada por órgão (controlador, conselho, diretoria...),
sem identificar a pessoa. Daqui saem três coisas:

  monthly  compras e vendas à vista por companhia, mês e grupo
  trades   negociações individuais recentes de maior porte
  lastpx   último preço observado por classe de ação (útil quando não há cotação)
"""
from __future__ import annotations

from collections import defaultdict

from .common import cvm_file, digits, iter_zip_csv, log, rnd, to_float, today

GROUPS = {
    "controlador ou vinculado": "CTRL",
    "conselho de administracao ou vinculado": "CA",
    "diretor ou vinculado": "DIR",
    "conselho fiscal ou vinculado": "CF",
    "orgao estatutario ou vinculado": "OE",
    "": "TES",  # a própria companhia (tesouraria)
}
GROUP_LABEL = {
    "CTRL": "Controlador",
    "CA": "Conselho de administração",
    "DIR": "Diretoria",
    "CF": "Conselho fiscal",
    "OE": "Órgão estatutário",
    "TES": "Tesouraria",
}
BUY = {"compra a vista", "compra"}
SELL = {"venda a vista", "venda"}
EQUITY = {"acoes", "units", "bdr patrocinados"}


def _rows(year: int):
    path = cvm_file(f"CIA_ABERTA/DOC/VLMO/DADOS/vlmo_cia_aberta_{year}.zip")
    rows = list(iter_zip_csv(path, rf"vlmo_cia_aberta_con_{year}\.csv$"))
    # só a última versão de cada formulário (companhia + mês de referência)
    last: dict[tuple, int] = {}
    for r in rows:
        k = (r["CNPJ_Companhia"], r["Data_Referencia"])
        v = int(r["Versao"] or 1)
        if v > last.get(k, 0):
            last[k] = v
    for r in rows:
        if int(r["Versao"] or 1) == last[(r["CNPJ_Companhia"], r["Data_Referencia"])]:
            yield r


def _cls(tipo_ativo: str, carac: str) -> str:
    """Classe da ação a partir da característica informada (ON, PN, PNA, UNT...)."""
    from .common import norm

    t, c = norm(tipo_ativo), norm(carac).upper().replace(" ", "")
    if t == "units":
        return "UNT"
    if t.startswith("bdr"):
        return "BDR"
    for k in ("PNA", "PNB", "PNC", "PND", "ON", "PN"):
        if c.startswith(k):
            return k
    return "ON" if "ORDIN" in c else "PN" if "PREF" in c else "OUT"


def build(by_cnpj: dict[str, int], years: list[int] | None = None, trade_days: int = 200, min_volume: float = 100_000) -> dict:
    from .common import norm
    import datetime as dt

    y = today().year
    years = years or [y - 1, y]
    cutoff = (today() - dt.timedelta(days=trade_days)).isoformat()
    monthly: dict[tuple, list] = defaultdict(lambda: [0, 0.0, 0, 0.0, 0, 0])  # bq, bv, sq, sv, n compras, n vendas
    trades: list[dict] = []
    lastpx: dict[tuple, tuple] = {}
    max_ref = ""
    missing = 0
    for yr in years:
        for r in _rows(yr):
            if r["Tipo_Empresa"] != "Companhia":
                continue
            mov = norm(r["Tipo_Movimentacao"])
            side = "C" if mov in BUY else "V" if mov in SELL else None
            if not side or norm(r["Tipo_Ativo"]) not in EQUITY:
                continue
            cd = by_cnpj.get(digits(r["CNPJ_Companhia"]))
            if not cd:
                missing += 1
                continue
            d = r["Data_Movimentacao"] or r["Data_Referencia"]
            # datas fora do mês de referência costumam ser erro de digitação
            if not d or abs(int(d[:4]) - yr) > 1:
                d = r["Data_Referencia"]
            qty = int(to_float(r["Quantidade"]) or 0)
            px = to_float(r["Preco_Unitario"]) or 0.0
            vol = to_float(r["Volume"]) or 0.0
            if qty <= 0:
                continue
            g = GROUPS.get(norm(r["Tipo_Cargo"]), "OE")
            cls = _cls(r["Tipo_Ativo"], r["Caracteristica_Valor_Mobiliario"])
            m = monthly[(cd, d[:7], g)]
            if side == "C":
                m[0] += qty; m[1] += vol; m[4] += 1
            else:
                m[2] += qty; m[3] += vol; m[5] += 1
            max_ref = max(max_ref, r["Data_Referencia"])
            if px > 0:
                k = (cd, cls)
                if k not in lastpx or d > lastpx[k][0]:
                    lastpx[k] = (d, px)
            if d >= cutoff and (vol >= min_volume or (px == 0 and qty >= 20_000)):
                t = {"d": d, "cd": cd, "g": g, "o": side, "a": cls, "q": qty}
                if px > 0:
                    t["p"] = rnd(px, 4)
                    t["v"] = round(vol)
                trades.append(t)

    mon = []
    for (cd, mth, g), (bq, bv, sq, sv, nb, ns) in sorted(monthly.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2]), reverse=True):
        rec = {"cd": cd, "m": mth, "g": g}
        if bq:
            rec.update(bq=bq, bv=round(bv), bn=nb)
        if sq:
            rec.update(sq=sq, sv=round(sv), sn=ns)
        mon.append(rec)
    trades.sort(key=lambda t: (t["d"], t.get("v", 0)), reverse=True)
    px = [{"cd": cd, "a": cls, "d": d, "p": rnd(p, 4)} for (cd, cls), (d, p) in sorted(lastpx.items())]
    log(f"insiders: {len(mon)} companhia-mês-grupo, {len(trades)} negociações recentes, {len(px)} últimos preços (ref. {max_ref[:7]}, {missing} linhas sem cadastro)")
    return {"monthly": mon, "trades": trades, "lastpx": px, "asof": max_ref[:7]}
