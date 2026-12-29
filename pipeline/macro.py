"""Indicadores de referência: Selic, CDI, IPCA, PTAX e feriados nacionais (BrasilAPI)."""
from __future__ import annotations

import datetime as dt
import json

from .common import http_get, log, today

API = "https://brasilapi.com.br/api"


def _get(path: str):
    return json.loads(http_get(f"{API}{path}", timeout=40))


def _ptax(moeda: str) -> dict | None:
    """Última cotação de fechamento disponível (volta até 7 dias)."""
    d = today()
    for _ in range(8):
        try:
            cot = _get(f"/cambio/v1/cotacao/{moeda}/{d.isoformat()}").get("cotacoes") or []
        except Exception:
            cot = []
        if cot:
            fech = [c for c in cot if "FECHAMENTO" in c.get("tipo_boletim", "").upper()] or cot
            c = fech[-1]
            return {"v": round(float(c["cotacao_venda"]), 4), "d": d.isoformat(), "b": c.get("tipo_boletim", "").title()}
        d -= dt.timedelta(days=1)
    return None


def build() -> dict:
    out: dict = {"taxas": {}, "cambio": {}, "feriados": []}
    try:
        for t in _get("/taxas/v1"):
            out["taxas"][t["nome"].upper()] = t["valor"]
    except Exception as e:
        log(f"macro: taxas indisponíveis ({e})")
    for m in ("USD", "EUR"):
        c = _ptax(m)
        if c:
            out["cambio"][m] = c
    y = today().year
    for yr in (y, y + 1):
        try:
            out["feriados"] += [f["date"] for f in _get(f"/feriados/v1/{yr}")]
        except Exception as e:
            log(f"macro: feriados {yr} indisponíveis ({e})")
    log(f"macro: {out['taxas']} {({k: v['v'] for k, v in out['cambio'].items()})} {len(out['feriados'])} feriados")
    return out
