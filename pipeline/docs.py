"""Texto de documentos (PDF) arquivados no sistema ENET da CVM.

O download é feito uma única vez por documento (os protocolos são imutáveis) e o texto
é extraído com o utilitário `pdftotext` (poppler). Sem o utilitário, devolve texto vazio.
"""
from __future__ import annotations

import shutil
import subprocess
import time

from .common import CACHE, cached, log

ENET = "https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?Tela=ext&descTipo=IPE&CodigoInstituicao=1&numProtocolo={}&numSequencia={}&numVersao={}"
PAUSE = 3.0  # o servidor de documentos da CVM recusa rajadas
RETRY_AFTER_H = 12  # um documento recusado só é pedido de novo depois desse prazo
_refused = False  # depois da primeira recusa, a execução não pede mais nada ao servidor


def url_of(u: str) -> str:
    """'protocolo.sequencia.versao' -> URL pública do documento."""
    return ENET.format(*u.split("."))


def text_of(u: str, max_pages: int | None = None) -> str:
    """Texto do documento `u` ('protocolo.sequencia.versao'); '' se não for PDF legível."""
    txt = CACHE / "pdf" / f"{u}.txt"
    if txt.exists():
        return txt.read_text(encoding="utf-8", errors="replace")
    global _refused
    raw = CACHE / "pdf" / f"{u}.bin"
    if not raw.exists():
        mark = CACHE / "pdf" / f"{u}.refused"
        recent = mark.exists() and time.time() - mark.stat().st_mtime < RETRY_AFTER_H * 3600
        if _refused or recent:
            return ""
        try:
            raw = cached(url_of(u), "pdf", f"{u}.bin", max_age_h=None, timeout=180)
            time.sleep(PAUSE)
        except Exception as e:  # documento indisponível: segue sem o texto
            if "403" in str(e) or "429" in str(e):
                _refused = True
                mark.parent.mkdir(parents=True, exist_ok=True)
                mark.write_text(str(e))
                log(f"documento {u}: servidor recusou ({e}); sem novos pedidos nesta execução")
            else:
                log(f"documento {u}: {e}")
            return ""
    out = ""
    if raw.read_bytes()[:5].startswith(b"%PDF") and shutil.which("pdftotext"):
        cmd = ["pdftotext", "-layout", "-enc", "UTF-8"]
        if max_pages:
            cmd += ["-l", str(max_pages)]
        try:
            out = subprocess.run(cmd + [str(raw), "-"], capture_output=True, timeout=120).stdout.decode("utf-8", "replace")
        except Exception as e:
            log(f"pdftotext {u}: {e}")
    txt.write_text(out, encoding="utf-8")
    return out
