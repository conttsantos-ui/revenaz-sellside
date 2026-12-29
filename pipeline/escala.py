"""Escala das demonstrações: quando a companhia declara "reais" e entrega em milhares (ou o contrário).

Cada DFP e ITR diz em que escala estão os valores. A carga confia nisso para pôr tudo em R$ mil, e a declaração
às vezes está errada: a entrega sai mil vezes menor (ou maior) que as vizinhas. Acontece em poucas entregas por
ano, inclusive de companhias listadas.

A conferência usa o que a própria companhia escreveu, de dois jeitos:

1. Todo balanço traz, na mesma escala, o comparativo do exercício anterior, e esse comparativo tem de bater com o
   ativo total da entrega daquele exercício. Quando os dois diferem por um fator de mil, uma das duas entregas
   declarou a escala errada. Ligando cada entrega à do exercício anterior forma-se uma cadeia em que a escala de
   cada entrega fica conhecida em relação às outras.
2. O formulário de referência informa o capital social em reais, e o balanço tem a conta "capital social
   realizado". A razão entre os dois diz a escala verdadeira de uma entrega, sem depender das vizinhas.

A cadeia inteira é ancorada pelo capital social quando ele bate em alguma entrega; sem isso, pela escala das
entregas que declararam milhares, que é a regra do formulário. Fica sem conferência só a companhia que erra do
mesmo jeito em todas as entregas e não tem formulário de referência.

Funções puras; ``pipeline/fin.py`` busca os dados e aplica os fatores.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date

TOLERANCE = math.log10(3)   # comparativo a até 3x do valor original ainda é "o mesmo número" (reapresentações)
MAX_EXP = 1                 # só mil vezes para cima ou para baixo; diferença de um milhão costuma ser reapresentação
ANCHOR_TOL = math.log10(1.25)   # o capital do balanço tem de estar a até 25% do capital do formulário de referência
ANCHOR_MIN = 1e6            # capital menor que R$ 1 milhão não ancora: arredondamento e digitação pesam demais
ANCHOR_SHARE = 0.6          # fração das âncoras da cadeia que precisa concordar


@dataclass(frozen=True)
class Filing:
    """Uma entrega: documento, data, escala declarada e o ativo total (corrente e comparativo) como veio, por visão."""
    doc: str                                   # 'DFP' ou 'ITR'
    dt: date
    unidade: bool                              # declarou valores em reais (a carga divide por mil)
    ativo: dict[str, float]                    # visão ('con' | 'ind') → ativo total da data da entrega
    ativo_ant: dict[str, float]                # visão → ativo total do exercício anterior, no comparativo
    dt_ant: date | None = None                 # data do comparativo
    capital: float | None = None               # conta "capital social realizado" como a carga a deixou (R$ mil)

    @property
    def key(self) -> tuple[str, date]:
        return (self.doc, self.dt)


def _offset(child: Filing, parent: Filing) -> int | None:
    """Quantas vezes mil o comparativo de ``child`` está acima do valor que ``parent`` reportou (0 = batem)."""
    found = set()
    for view, prev in child.ativo_ant.items():
        cur = parent.ativo.get(view)
        if not prev or not cur or prev <= 0 or cur <= 0:
            continue
        ratio = math.log10((prev * (0.001 if child.unidade else 1)) / (cur * (0.001 if parent.unidade else 1)))
        d = round(ratio / 3)
        if abs(ratio - 3 * d) <= TOLERANCE and abs(d) <= MAX_EXP:
            found.add(d)
    return found.pop() if len(found) == 1 else None   # sem valor comparável, ou visões que discordam: não conclui


def _anchor(f: Filing, capital_reais: float | None) -> int | None:
    """
    Expoente que põe o capital social da entrega no valor do formulário de referência; None se não dá para dizer.
    Só vale quando os dois números coincidem (a menos da escala): capital que mudou de tamanho não prova nada, e
    um aumento de capital de mil vezes existe, em companhia recém-criada.
    """
    if not capital_reais or capital_reais < ANCHOR_MIN or not f.capital or f.capital <= 0:
        return None
    ratio = math.log10(capital_reais / 1e3 / f.capital)
    a = round(ratio / 3)
    return a if abs(ratio - 3 * a) <= ANCHOR_TOL and abs(a) <= MAX_EXP else None


def fix(filings: list[Filing], capital_reais: float | None = None) -> dict[tuple[str, date], int]:
    """
    Correção de escala de cada entrega de uma companhia: ``{(doc, data): expoente}``; o valor certo é o da carga
    vezes ``1000 ** expoente``. Só aparecem as entregas a corrigir. ``capital_reais`` é o capital social do
    formulário de referência, em reais.
    """
    by_date: dict[date, Filing] = {}
    for f in sorted(filings, key=lambda f: (f.dt, f.doc != "DFP")):
        by_date.setdefault(f.dt, f)             # na mesma data, a DFP é a referência
    parent: dict[tuple, tuple[tuple, int]] = {}
    for f in filings:
        p = by_date.get(f.dt_ant) if f.dt_ant else None
        if p is None or p.key == f.key or p.dt >= f.dt:
            continue
        d = _offset(f, p)
        if d is not None:
            parent[f.key] = (p.key, d)

    # Expoente de cada entrega em relação à raiz da sua cadeia.
    rel: dict[tuple, tuple[tuple, int]] = {}

    def locate(key: tuple) -> tuple[tuple, int]:
        path = []
        while key not in rel and key in parent:
            path.append(key)
            key = parent[key][0]
        root, x = rel.setdefault(key, (key, 0))
        for k in reversed(path):
            x -= parent[k][1]                   # comparativo mil vezes acima do original: esta entrega é dividida
            rel[k] = (root, x)
        return root, x

    chains: dict[tuple, list[tuple[Filing, int]]] = defaultdict(list)
    for f in filings:
        root, x = locate(f.key)
        chains[root].append((f, x))

    out: dict[tuple[str, date], int] = {}
    for members in chains.values():
        # Âncora absoluta: entregas em que o capital social bate com o formulário de referência dizem onde é o zero.
        anchors = [(f.dt, x - a) for f, x in members if (a := _anchor(f, capital_reais)) is not None]
        base = None
        if anchors:
            votes = Counter(c for _, c in anchors)
            top = max(votes.values())
            if top / len(anchors) >= ANCHOR_SHARE and (top >= 2 or len(members) == 1):
                tied = {c for c, n in votes.items() if n == top}
                base = max((dt, c) for dt, c in anchors if c in tied)[1]   # empate: a entrega mais recente
        if base is None:
            if len({x for _, x in members}) == 1:
                continue                        # cadeia toda na mesma escala e sem âncora: nada a conferir contra
            mil = Counter(x for f, x in members if not f.unidade)
            if not mil:
                continue                        # ninguém declarou milhares: não há regra a que voltar
            base = max(mil.items(), key=lambda kv: (kv[1], -abs(kv[0])))[0]
        proposed = {f.key: x - base for f, x in members}
        by_key = {f.key: f for f, _ in members}
        children: dict[tuple, list[tuple]] = defaultdict(list)
        for f, _ in members:
            if f.key in parent:
                children[parent[f.key][0]].append(f.key)
        for f, _ in members:
            e = proposed[f.key]
            if not e or abs(e) > MAX_EXP:
                continue
            # A correção tem de aproximar a entrega da vizinha a que está ligada (a anterior; na primeira da
            # cadeia, a seguinte). Se afasta, as colunas da própria entrega estão em escalas diferentes: não mexe.
            near = parent[f.key][0] if f.key in parent else min(children[f.key], key=lambda k: k[1], default=None)
            if near is not None and not _closer(f, by_key[near], e, proposed[near]):
                continue
            out[f.key] = e
    return out


def _closer(f: Filing, near: Filing, e: int, e_near: int) -> bool:
    """A correção ``e`` deixa o ativo de ``f`` mais perto do da vizinha (já com a correção dela) do que estava?"""
    for view, a in f.ativo.items():
        b = near.ativo.get(view)
        if not a or not b or a <= 0 or b <= 0:
            continue
        raw = math.log10((a * (0.001 if f.unidade else 1)) / (b * (0.001 if near.unidade else 1))) - 3 * e_near
        return abs(raw + 3 * e) < abs(raw)
    return True   # sem ativo comparável, vale a evidência do comparativo
