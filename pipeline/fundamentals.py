"""Fundamentos a partir das demonstrações padronizadas da CVM (DFP anual e ITR trimestral).

Para cada companhia sai um retrato em R$ milhões:

  fluxos em 12 meses (LTM = último exercício + acumulado do ano - acumulado do ano anterior)
      rec receita · ebit · da depreciação/amortização · ebitda · df despesa financeira · ll lucro · fco caixa operacional
  balanço mais recente
      cx caixa + aplicações · db dívida bruta · dcp dívida de curto prazo · dl dívida líquida
      pl patrimônio líquido · ta ativo total · ac/pc ativo e passivo circulantes
  ações (composição do capital): on, pn, tes (tesouraria)

Bancos e seguradoras usam outro plano de contas: para eles só ativo total, patrimônio e lucro.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict

from .common import cvm_file, digits, iter_zip_csv, log, norm, rnd, to_float, today, zip_members

# contas do plano padrão (companhias não financeiras)
CODES = {
    "BPA": {"1": "ta", "1.01": "ac", "1.01.01": "cx1", "1.01.02": "cx2"},
    "BPP": {"2.01": "pc", "2.01.04": "dcp", "2.02.01": "dlp"},
    "DRE": {"3.01": "rec", "3.05": "ebit", "3.06.02": "df"},
    "DVA": {"7.04.01": "da"},
    "DFC_MI": {"6.01": "fco"},
    "DFC_MD": {"6.01": "fco"},
}
FLOW = ("rec", "ebit", "df", "ll", "da", "fco")


def _scale(s: str) -> float:
    return 1e3 if norm(s).startswith("mil") else 1.0


def _load(kind: str, year: int, cds: set[int] | None):
    """Lê um zip (dfp|itr) e devolve {(cd, base, dt_refer): {versao: {(ordem, ini, fim): {campo: valor}}}}."""
    path = cvm_file(f"CIA_ABERTA/DOC/{kind.upper()}/DADOS/{kind}_cia_aberta_{year}.zip")
    members = zip_members(path)
    data: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    std: dict = {}
    for stmt, codes in CODES.items():
        for base in ("con", "ind"):
            name = f"{kind}_cia_aberta_{stmt}_{base}_{year}.csv"
            if name not in members:
                continue
            for r in iter_zip_csv(path, name.replace(".", r"\.") + "$"):
                code = r["CD_CONTA"]
                depth2 = code.count(".") == 1
                if code not in codes and not (depth2 and stmt in ("BPP", "DRE")):
                    continue
                cd = int(r["CD_CVM"])
                if cds is not None and cd not in cds:
                    continue
                val = to_float(r["VL_CONTA"])
                if val is None:
                    continue
                val *= _scale(r["ESCALA_MOEDA"])
                key = (cd, base, r["DT_REFER"])
                per = ("U" if r["ORDEM_EXERC"].upper().startswith("Ú") else "P", r.get("DT_INI_EXERC") or "", r["DT_FIM_EXERC"])
                slot = data[key][int(r["VERSAO"])][per]
                field = codes.get(code)
                ds = norm(r["DS_CONTA"])
                if stmt == "DRE" and code == "3.05":
                    std[key] = ds.startswith("resultado antes do resultado financeiro")
                    if not std[key]:
                        field = None
                if stmt == "DRE" and code == "3.01" and "intermediacao" in ds:
                    field = None  # receita de banco não é comparável
                if field:
                    slot[field] = val
                if depth2:
                    if stmt == "BPP" and ds.startswith("patrimonio liquido"):
                        slot["pl"] = val
                    if stmt == "DRE" and ds.startswith(("lucro/prejuizo consolidado do periodo", "lucro ou prejuizo liquido consolidado", "lucro/prejuizo do periodo", "lucro ou prejuizo liquido do periodo")):
                        slot["ll"] = val
    return data, std


def _shares(kind: str, year: int) -> dict:
    path = cvm_file(f"CIA_ABERTA/DOC/{kind.upper()}/DADOS/{kind}_cia_aberta_{year}.zip")
    out: dict = {}
    name = f"{kind}_cia_aberta_composicao_capital_{year}.csv"
    if name not in zip_members(path):
        return out
    for r in iter_zip_csv(path, name.replace(".", r"\.") + "$"):
        k = digits(r["CNPJ_CIA"])
        cur = out.get(k)
        tag = (r["DT_REFER"], int(r["VERSAO"]))
        if cur is None or tag > cur[0]:
            out[k] = (tag, r)
    return out


def _latest_version(d: dict) -> dict:
    return d[max(d)]


def _pick(periods: dict, ordem: str, end: str | None = None) -> tuple[dict, str, str]:
    """Período acumulado mais longo com a ordem pedida (e fim pedido, se houver)."""
    best = None
    for (o, ini, fim), vals in periods.items():
        if o != ordem or (end and fim != end):
            continue
        if best is None or fim > best[2] or (fim == best[2] and ini < best[1]):
            best = (vals, ini, fim)
    return best or ({}, "", "")


def _merge(periods: dict, ordem: str, ini: str, fim: str) -> dict:
    """Junta os campos de todas as demonstrações do mesmo período (DRE, DVA, DFC)."""
    out: dict = {}
    for (o, i, f), vals in periods.items():
        if o == ordem and f == fim and (not i or not ini or i == ini):
            for k, v in vals.items():
                out.setdefault(k, v)
    return out


def _mi(v: float | None) -> float | None:
    return None if v is None else rnd(v / 1e6, 1)


def build(by_cnpj: dict[str, int], year: int | None = None, fre_shares: dict[int, tuple[int, int]] | None = None) -> list[dict]:
    y = year or today().year
    cds = set(by_cnpj.values())
    annual: dict = {}
    std_a: dict = {}
    for yr in (y - 1, y):
        try:
            d, s = _load("dfp", yr, cds)
        except Exception as e:  # o DFP do ano corrente só existe depois do primeiro fechamento
            log(f"fundamentos: sem DFP {yr} ({e})")
            continue
        annual.update(d)
        std_a.update(s)
    quarterly, std_q = _load("itr", y, cds)
    if not quarterly:
        quarterly, std_q = _load("itr", y - 1, cds)

    shares: dict = {}
    for kind, yr in (("dfp", y - 1), ("dfp", y), ("itr", y)):
        try:
            for k, v in _shares(kind, yr).items():
                if k not in shares or v[0] > shares[k][0]:
                    shares[k] = v
        except Exception:
            pass
    cnpj_of = {cd: k for k, cd in by_cnpj.items()}

    def best(store: dict, cd: int):
        """(base, dt_refer, períodos) do documento mais recente; prefere consolidado."""
        for base in ("con", "ind"):
            dates = sorted(k[2] for k in store if k[0] == cd and k[1] == base)
            if dates:
                return base, dates[-1], _latest_version(store[(cd, base, dates[-1])])
        return None

    index_a = defaultdict(list)
    for k in annual:
        index_a[k[0]].append(k)
    index_q = defaultdict(list)
    for k in quarterly:
        index_q[k[0]].append(k)

    out = []
    for cd in sorted(cds):
        if cd not in index_a and cd not in index_q:
            continue
        a = best({k: annual[k] for k in index_a.get(cd, [])}, cd)
        q = best({k: quarterly[k] for k in index_q.get(cd, [])}, cd)
        if a and q and q[1] <= a[1]:
            q = None  # o anual é mais novo que o último trimestral
        base = (q or a)[0]
        if a and q and a[0] != q[0]:
            # bases diferentes (consolidado x individual): fica só com o mais recente
            a = None
        rec: dict = {"cd": cd, "base": base}
        flows: dict = {}
        g = None
        if a:
            _, a_ini, a_fim = _pick(a[2], "U")
            fa = _merge(a[2], "U", a_ini, a_fim)
            _, p_ini, p_fim = _pick(a[2], "P")
            fp = _merge(a[2], "P", p_ini, p_fim)
            rec["ad"] = a[1]
            flows = {k: fa.get(k) for k in FLOW}
            if fa.get("rec") and fp.get("rec"):
                g = 100 * (fa["rec"] / fp["rec"] - 1)
        if q:
            _, y_ini, y_fim = _pick(q[2], "U", q[1])
            fy = _merge(q[2], "U", y_ini, y_fim)
            prev_end = f"{int(q[1][:4]) - 1}{q[1][4:]}"
            _, py_ini, py_fim = _pick(q[2], "P", prev_end)
            fpy = _merge(q[2], "P", py_ini, py_fim)
            rec["yd"] = q[1]
            if a:
                for k in FLOW:
                    if flows.get(k) is not None and fy.get(k) is not None and fpy.get(k) is not None:
                        flows[k] = flows[k] + fy[k] - fpy[k]
                    elif k in ("da", "fco"):
                        flows[k] = None  # sem os três pedaços não há LTM confiável
            if fy.get("rec") and fpy.get("rec"):
                g = 100 * (fy["rec"] / fpy["rec"] - 1)
        src = q or a
        bal = _merge(src[2], "U", "", src[1])
        # balanço: as contas patrimoniais não têm data de início
        for (o, i, f), vals in src[2].items():
            if o == "U" and f == src[1] and not i:
                for k, v in vals.items():
                    bal.setdefault(k, v)
        rec["bd"] = src[1]
        std = (std_q if q else std_a).get((cd, src[0], src[1]))
        fin = std is False or ("ebit" not in flows or flows.get("ebit") is None) and bal.get("dcp") is None and bal.get("dlp") is None and bal.get("pc") is None
        if fin:
            rec["fin"] = 1
        for k in ("rec", "ebit", "da", "df", "ll", "fco"):
            if fin and k not in ("ll",):
                continue
            v = _mi(flows.get(k))
            if v is not None:
                rec[k] = v
        if not fin and rec.get("ebit") is not None and rec.get("da") is not None:
            rec["ebitda"] = rnd(rec["ebit"] + abs(rec["da"]), 1)
        if g is not None and not fin and abs(g) < 1000:
            rec["g"] = rnd(g, 1)
        rec["ta"] = _mi(bal.get("ta"))
        rec["pl"] = _mi(bal.get("pl"))
        if not fin:
            cx = (bal.get("cx1") or 0) + (bal.get("cx2") or 0)
            db = (bal.get("dcp") or 0) + (bal.get("dlp") or 0)
            rec.update(cx=_mi(cx), db=_mi(db), dcp=_mi(bal.get("dcp") or 0), dl=_mi(db - cx), ac=_mi(bal.get("ac")), pc=_mi(bal.get("pc")))
        sh = shares.get(cnpj_of.get(cd, ""))
        on = pn = tes = 0
        if sh:
            r = sh[1]
            on, pn = int(to_float(r["QT_ACAO_ORDIN_CAP_INTEGR"]) or 0), int(to_float(r["QT_ACAO_PREF_CAP_INTEGR"]) or 0)
            tes = int(to_float(r["QT_ACAO_TOTAL_TESOURO"]) or 0)
        fre = (fre_shares or {}).get(cd)
        if fre and sum(fre):
            # o ITR/DFP informa quantidades em unidade ou em milhar, sem dizer qual; o FRE é sempre em unidades
            if on + pn and 800 <= sum(fre) / (on + pn) <= 1250:
                tes *= 1000
            on, pn = fre
            if tes >= on + pn:
                tes = 0
        if on or pn:
            rec.update(on=on, pn=pn, tes=tes)
        out.append({k: v for k, v in rec.items() if v is not None})
    log(f"fundamentos: {len(out)} companhias ({sum(1 for r in out if r.get('fin'))} financeiras, {sum(1 for r in out if 'ebitda' in r)} com EBITDA)")
    return out


if __name__ == "__main__":
    import sys

    from . import companies

    from . import ownership

    cos = companies.build()
    by = {digits(c["cnpj"]): c["cd"] for c in cos if c.get("cnpj")}
    own = ownership.build(by)
    res = build(by, fre_shares=own["shares"])
    for o in own["holders"]:
        if o["cd"] in (7870, 4820):
            print(o)
    name = {c["cd"]: c["n"] for c in cos}
    want = [a.upper() for a in sys.argv[1:]] or ["PETROBRAS", "VALE S", "KEPLER", "BANCO DO BRASIL", "AMERICANAS", "RAIZEN", "SAO MARTINHO"]
    for r in res:
        if any(w in name[r["cd"]].upper() for w in want):
            print(name[r["cd"]][:30], r)
