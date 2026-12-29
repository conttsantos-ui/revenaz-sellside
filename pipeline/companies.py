"""Cadastro de companhias abertas (CVM CAD) + tickers e segmento (CVM FCA)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from collections import defaultdict

from .common import clean, cvm_file, digits, iter_csv, iter_zip_csv, log, parse_date, today, title_pt

EQUITY_KINDS = {
    "Ações Ordinárias",
    "Ações Preferenciais",
    "Units",
    "BDRs",
    "Certificados de depósito de valores mobiliários",
    "Certificados de Depósito de Valores Mobiliários",
}

# situação do emissor -> código curto usado na interface
SIT_EMISSOR = {
    "FASE OPERACIONAL": "OP",
    "FASE PRÉ-OPERACIONAL": "PRE",
    "EM RECUPERAÇÃO JUDICIAL OU EQUIVALENTE": "RJ",
    "EM RECUPERAÇÃO EXTRAJUDICIAL": "RE",
    "FALIDA": "FAL",
    "EM LIQUIDAÇÃO JUDICIAL": "LIQJ",
    "LIQUIDAÇÃO EXTRAJUDICIAL": "LIQE",
    "PARALISADA": "PAR",
}
DISTRESS_CODES = {"RJ", "RE", "FAL", "LIQJ", "LIQE"}
TICKER_RE = re.compile(r"^[A-Z][A-Z0-9]{3}\d{1,2}[A-Z]?$")
MANUAL_TICKERS = Path(__file__).parent / "manual" / "tickers.json"


def _cd(s: str | None) -> int | None:
    d = digits(s)
    return int(d) if d else None


def _latest_by_company(rows, key_cnpj="CNPJ_Companhia"):
    """Agrupa linhas do FCA pela companhia mantendo só o documento mais recente
    (maior Data_Referencia, depois maior Versao)."""
    best: dict[str, tuple] = {}
    grouped: dict[str, list] = defaultdict(list)
    for r in rows:
        k = r[key_cnpj]
        ver = (r.get("Data_Referencia", ""), int(r.get("Versao") or 0))
        if k not in best or ver > best[k]:
            best[k] = ver
            grouped[k] = [r]
        elif ver == best[k]:
            grouped[k].append(r)
    return grouped


def build(years: list[int] | None = None, keep_cancelled_since: int | None = None) -> list[dict]:
    ty = today().year
    years = years or [ty - 1, ty]
    keep_since = keep_cancelled_since or ty - 2

    # ---- tickers / segmento (FCA), ano mais recente prevalece
    tickers: dict[str, list[str]] = {}
    seg: dict[str, str] = {}
    web: dict[str, str] = {}
    desc: dict[str, str] = {}
    for y in years:  # ordem crescente: o último sobrescreve
        try:
            z = cvm_file(f"CIA_ABERTA/DOC/FCA/DADOS/fca_cia_aberta_{y}.zip")
        except Exception as e:  # ano ainda não publicado
            log(f"FCA {y} indisponível: {e}")
            continue
        vm = _latest_by_company(iter_zip_csv(z, rf"fca_cia_aberta_valor_mobiliario_{y}\.csv$"))
        for cnpj, rows in vm.items():
            ts, sg = [], ""
            for r in rows:
                if r["Valor_Mobiliario"] not in EQUITY_KINDS:
                    continue
                fim = r.get("Data_Fim_Negociacao") or r.get("Data_Fim_Listagem")
                ini = parse_date(r.get("Data_Inicio_Negociacao"))
                # fim de negociação poucos dias depois do início é erro de preenchimento (ex.: RAIZ4)
                if fim and not (ini and parse_date(fim) and (parse_date(fim) - ini).days < 90):
                    continue
                if r.get("Mercado") not in ("Bolsa", "Balcão Organizado"):
                    continue
                code = clean(r["Codigo_Negociacao"]).upper()
                # o campo vem com lixo (código CVM, "ADR", "0000"...): só entra o que tem cara de ticker
                if TICKER_RE.match(code) and code not in ts:
                    ts.append(code)
                if r.get("Segmento") and r["Segmento"] != "Básico":
                    sg = r["Segmento"]
                elif not sg:
                    sg = r.get("Segmento") or ""
            if ts:
                tickers[cnpj] = sorted(ts)
            if ts or sg:
                seg[cnpj] = sg
        ge = _latest_by_company(iter_zip_csv(z, rf"fca_cia_aberta_geral_{y}\.csv$"))
        for cnpj, rows in ge.items():
            r = rows[0]
            w = clean(r.get("Pagina_Web"))
            if w and "." in w and " " not in w:
                web[cnpj] = w.lower().removeprefix("http://").removeprefix("https://").rstrip("/")
            d = clean(r.get("Descricao_Atividade"))
            if d:
                desc[cnpj] = d[:240]

    # ---- correções manuais para quem preencheu o código de negociação errado no FCA
    manual: dict[int, list[str]] = {}
    if MANUAL_TICKERS.exists():
        manual = {int(k): v for k, v in json.loads(MANUAL_TICKERS.read_text(encoding="utf-8")).get("tickers", {}).items()}

    # ---- cadastro
    out = []
    seen: set[int] = set()
    rows = list(iter_csv(cvm_file("CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv")))
    # um mesmo código CVM pode ter mais de uma linha (registros antigos): o ativo vem primeiro
    rows.sort(key=lambda r: (r["SIT"] != "ATIVO", r["DT_REG"]), reverse=False)
    for r in rows:
        cd = _cd(r["CD_CVM"])
        if cd is None or cd in seen:
            continue
        reg = r["SIT"]
        dcanc = parse_date(r["DT_CANCEL"])
        if reg == "CANCELADA" and (dcanc is None or dcanc.year < keep_since):
            continue
        seen.add(cd)
        cnpj = r["CNPJ_CIA"]
        name = clean(r["DENOM_SOCIAL"])
        trade = clean(r["DENOM_COMERC"]) or name
        sit = SIT_EMISSOR.get(r["SIT_EMISSOR"].strip(), "")
        rec = {
            "cd": cd,
            "cnpj": cnpj,
            "n": title_pt(name),
            "nc": title_pt(trade) if trade and trade != name else None,
            "t": tickers.get(cnpj) or manual.get(cd),
            "seg": seg.get(cnpj) or None,
            "s": clean(r["SETOR_ATIV"]) or None,
            "c": title_pt(r["CONTROLE_ACIONARIO"]) or None,
            "e": sit or None,
            "ed": r["DT_INI_SIT_EMISSOR"] or None if sit in DISTRESS_CODES else None,
            "r": {"ATIVO": "A", "CANCELADA": "C"}.get(reg, "S"),
            "dc": r["DT_CANCEL"] or None,
            "mc": title_pt(r["MOTIVO_CANCEL"]) or None,
            "cat": {"Categoria A": "A", "Categoria B": "B"}.get(r["CATEG_REG"]),
            "uf": r["UF"] or None,
            "web": web.get(cnpj),
            "d": desc.get(cnpj),
            "aud": title_pt(r["AUDITOR"]) or None,
        }
        out.append({k: v for k, v in rec.items() if v not in (None, "", [])})
    out.sort(key=lambda c: c["n"])
    log(f"companhias: {len(out)} ({sum(1 for c in out if c.get('t'))} com ticker, "
        f"{sum(1 for c in out if c.get('e') in DISTRESS_CODES)} em RJ/RE/falência/liquidação)")
    return out
