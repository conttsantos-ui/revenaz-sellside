"""Liga nomes de partes (CADE, ofertas) às companhias abertas do cadastro.

A regra é conservadora de propósito: um vínculo errado é pior do que um vínculo que falta.
  - nome inteiro igual, depois de tirar sufixos societários;
  - ou o nome da parte começa pelo nome da companhia, desde que este tenha duas palavras
    ou uma palavra longa e pouco comum (ex.: "petrobras transporte" -> Petrobras).
"""
from __future__ import annotations

import re
from collections import defaultdict

from .common import norm

_LEGAL = {
    "sa", "s", "a", "ltda", "cia", "companhia", "inc", "llc", "ltd", "plc", "corp", "corporation", "gmbh", "nv", "bv", "ag",
    "spa", "sas", "sarl", "lp", "limited", "eireli", "me", "epp", "holding", "holdings", "participacoes", "em", "recuperacao",
    "judicial", "extrajudicial", "liquidacao", "sociedade", "anonima", "group", "grupo", "co",
}
# palavras que sozinhas não identificam ninguém
_GENERIC = {
    "brasil", "brasileira", "brasileiro", "nacional", "energia", "investimentos", "empreendimentos", "industria", "industrias",
    "comercio", "servicos", "capital", "global", "nova", "novo", "sul", "norte", "rio", "sao", "santa", "santo", "banco",
    "porto", "uniao", "alianca", "via", "light", "rumo", "vale", "ser", "oi", "vivo", "tim", "azul", "gol", "natura", "ambev",
    "telecom", "logistica", "saude", "educacao", "construtora", "agro", "agricola", "alimentos", "bioenergia", "petroleo",
    "mineracao", "siderurgica", "financeira", "seguros", "seguradora", "transportes", "imobiliaria", "tecnologia", "digital",
    "internacional", "america", "americas", "latina", "geral", "central", "real", "ouro", "verde", "terra", "mar", "sol",
}
_SPLIT = re.compile(r"[^a-z0-9]+")


def core(name: str | None) -> tuple[str, ...]:
    """Palavras do nome sem sufixos societários nem conectivos."""
    n = norm(name).replace("s.a.", " ").replace("s/a", " ")
    n = re.sub(r"\(.*?\)", " ", n)
    n = n.split(" - ")[0] if " - " in n and len(n.split(" - ")[0]) > 3 else n
    toks = [t for t in _SPLIT.split(n) if t and t not in _LEGAL and t not in {"de", "da", "do", "das", "dos", "e", "the", "of"}]
    return tuple(toks)


class Matcher:
    def __init__(self, companies: list[dict]):
        self.exact: dict[tuple[str, ...], list[dict]] = defaultdict(list)
        self.prefix: dict[tuple[str, ...], list[dict]] = defaultdict(list)
        for c in companies:
            names = {c.get("n"), c.get("nc")}
            for nm in names:
                k = core(nm)
                if not k:
                    continue
                self.exact[k].append(c)
                if len(k) >= 2 and not all(t in _GENERIC for t in k):
                    self.prefix[k].append(c)
                elif len(k) == 1 and len(k[0]) >= 7 and k[0] not in _GENERIC:
                    self.prefix[k].append(c)

    @staticmethod
    def _best(cands: list[dict]) -> dict:
        # prefere quem tem ação negociada e o cadastro mais antigo (a holding do grupo)
        return sorted(cands, key=lambda c: (0 if c.get("t") else 1, len(c.get("n") or ""), c["cd"]))[0]

    def find(self, party: str) -> dict | None:
        k = core(party)
        if not k:
            return None
        if k in self.exact:
            return self._best(self.exact[k])
        for n in range(min(len(k) - 1, 4), 0, -1):
            cands = self.prefix.get(k[:n])
            if cands:
                return self._best(cands)
        return None
