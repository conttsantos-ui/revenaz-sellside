"""Entregas que a base da CVM traz em mais de uma cópia.

Os arquivos de dados abertos da CVM trazem algumas entregas com a demonstração inteira repetida: cada conta aparece
duas, três ou quatro vezes na mesma demonstração, da mesma versão e do mesmo período. Acontece quase sempre com
companhias recém-registradas, e em poucos casos porque a companhia entregou dois documentos com o mesmo número de
versão. As linhas não dizem de qual cópia vieram, e a ordem delas no arquivo não ajuda (muda de uma conta para a outra).

Lidas sem cuidado, as cópias erram número de dois jeitos: toda soma de subcontas conta em dobro, e onde as cópias
divergem o valor escolhido depende da ordem de leitura. Aqui cada conta volta a valer uma vez só. Quando as cópias
trazem o mesmo valor (quase sempre), não há o que decidir. Quando divergem, vale a primeira evidência que decidir:

1. ``soma``         só um dos valores fecha as somas da própria demonstração: conta de cima igual à soma das de
                    baixo, e os subtotais do resultado, do valor adicionado e do fluxo de caixa. "Zero igual a
                    zero" não conta: total preenchido com o detalhe em branco é comum em entrega normal;
2. ``comparativo``  a entrega seguinte da companhia repete o período como comparativo, e o valor dela é um dos que
                    as cópias trazem (se ela também veio em cópias que divergem na conta, vale a entrega depois);
3. ``outra``        outra demonstração da mesma entrega dá o número: ativo total igual a passivo total, e lucro do
                    período igual à remuneração de capitais próprios do valor adicionado.

Sem evidência, ficam as apostas, que a conferência sinaliza como tais:

4. ``maioria``      o valor que aparece em mais da metade das cópias;
5. ``preenchida``   uma cópia em branco e outra preenchida: fica a preenchida;
6. ``indefinida``   duas versões inteiras, cada uma fechando as suas somas, e nada que diga qual vale. Fica uma
                    delas por inteiro (a do maior valor na primeira conta em que diferem), para a demonstração
                    continuar fechando e a escolha não depender da ordem de leitura.

Depois de cada escolha as somas são refeitas, e o que elas passam a decidir leva o mesmo rótulo. Conta que só
existe numa minoria das cópias (linha livre de uma versão anterior) sai. Nada aqui é estimado: o valor escolhido
é sempre um dos que a CVM distribui, e toda conta em que as cópias divergem fica registrada.

Quanto cada regra acerta foi medido em dezembro de 2026, decidindo as cópias sem o comparativo e conferindo a
escolha com ele onde existe: soma, 16 contas de 16 (6 entregas); maioria, 27 de 27 (3 entregas); preenchida, 6 de 6
(1 entrega); o desempate de ``indefinida``, 19 de 65. As contas de uma entrega acertam ou erram juntas, e são
poucas entregas: por isso maioria e preenchida continuam sinalizadas como aposta, e ``indefinida`` pede o
documento original. Nenhuma escolha por soma, maioria ou cópia preenchida foi contrariada.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from itertools import product

TOL = 1.5           # R$ mil: arredondamento das somas
EXATO = 0.01        # soma que fecha sem arredondamento nenhum
MAX_COMBOS = 4096   # combinações testadas por soma
# Conta que marca o começo de cada demonstração: aparece uma vez por cópia, em todo plano de contas.
RAIZ = ("1", "2", "3.01", "6.01", "7.01")

COMO = {"soma": "pela soma das contas da própria demonstração",
        "comparativo": "pelo comparativo da entrega seguinte",
        "outra": "por outra demonstração da mesma entrega",
        "maioria": "pelo valor da maioria das cópias",
        "preenchida": "pela única cópia preenchida",
        "indefinida": "sem critério que decida"}
CONFIRMADA = ("iguais", "soma", "comparativo", "outra")   # o resto é aposta

# Subtotais de cada demonstração, por modelo de plano de contas: (total, parcelas), em números de segundo nível.
# Os do resultado são os que a conferência "Resultado soma" usa. Os do valor adicionado e do fluxo de caixa
# fecham em mais de 99,5% das entregas sem cópias da base (medido em dezembro de 2026).
DRE = {
    "geral": [(3, (1, 2)), (5, (3, 4)), (7, (5, 6)), (9, (7, 8)), (11, (9, 10))],
    "banco": [(3, (1, 2)), (5, (3, 4)), (7, (5, 6))],
    "seguradora": [(3, (1, 2)), (7, (3, 4, 5, 6)), (9, (7, 8)), (11, (9, 10)), (13, (11, 12))],
}
DVA = {
    "geral": [(3, (1, 2)), (5, (3, 4)), (7, (5, 6)), (8, (7,))],
    "banco": [(4, (1, 2, 3)), (6, (4, 5)), (8, (6, 7)), (9, (8,))],
    "seguradora": [(3, (1, 2)), (6, (3, 4, 5)), (8, (6, 7)), (10, (8, 9)), (11, (10,))],
}

# Contas que duas demonstrações da mesma entrega têm de repetir (pela descrição: o código muda com o modelo).
# Ativo × passivo fecha em 99,98% das entregas sem cópias; lucro × capitais próprios, em 91%. Como só entram
# quando um dos valores das cópias é exatamente o da outra demonstração, a regra que falha não decide nada.
_LUCRO = re.compile(r"^lucro ?(/|ou) ?prejuizo( liquido)?( consolidado)? do periodo")
_CAPITAIS = "remuneracao de capitais proprios"
PAR = {"BPA": "BPP", "BPP": "BPA", "DRE": "DVA", "DVA": "DRE"}


@dataclass(frozen=True)
class Escolha:
    valor: float | None          # None: a conta fica de fora (só existe numa minoria das cópias)
    como: str
    candidatos: tuple            # valores diferentes que as cópias trazem, em ordem crescente (None = ausente)


def modelo(descricoes) -> str:
    """Modelo do plano de contas pela descrição (sem acentos, em minúsculas) da conta 3.01, como em ``fin.build``."""
    ds = [d or "" for d in descricoes]
    if any(re.match(r"receitas d. intermediacao financeira", d) for d in ds):
        return "banco"
    if any(d.startswith(("receitas das operacoes", "receitas das atividades segurador")) for d in ds):
        return "seguradora"
    return "geral"


def ancora(stmt: str, descricoes: dict[str, str]) -> str | None:
    """Código da conta que a demonstração par (``PAR``) tem de repetir. ``descricoes``: código → descrição normalizada."""
    if stmt in ("BPA", "BPP"):
        codigo = "1" if stmt == "BPA" else "2"
        return codigo if codigo in descricoes else None
    if stmt == "DRE":
        achadas = [c for c, d in descricoes.items() if len(c) == 4 and _LUCRO.match(d or "")]
    elif stmt == "DVA":
        achadas = [c for c, d in descricoes.items() if len(c) == 7 and (d or "").startswith(_CAPITAIS)]
    else:
        return None
    return achadas[0] if len(achadas) == 1 else None


def aditiva(stmt: str, pai: str) -> bool:
    """A conta ``pai`` é a soma das subcontas? Lucro por ação e saldos de caixa não são."""
    return not (stmt == "DRE" and pai.startswith("3.99")) and not (stmt == "DFC" and pai.startswith("6.05"))


def _pai(conta: str) -> str | None:
    return conta.rsplit(".", 1)[0] if "." in conta else None


def _ordem(v: float | None) -> tuple:
    return (v is not None, v if v is not None else 0.0)


def _num(v: float | None) -> float:
    return v or 0.0


def _fundo(conta: str) -> tuple:
    return (conta.count("."), conta)


def _somas(stmt: str, tpl: str, contas) -> list[tuple]:
    """Somas que a demonstração tem de fechar: ``(total, ((parcela, sinal), ...))``, só com contas que existem."""
    regras = []
    filhos: dict[str, list[str]] = {}
    for conta in contas:
        pai = _pai(conta)
        if pai in contas and aditiva(stmt, pai):
            filhos.setdefault(pai, []).append(conta)
    for pai in sorted(filhos, key=_fundo):
        regras.append((pai, tuple((f, 1) for f in sorted(filhos[pai]))))
    prefixo = {"DRE": "3", "DVA": "7"}.get(stmt)
    for t, ps in {"DRE": DRE, "DVA": DVA}.get(stmt, {}).get(tpl, []):
        total = f"{prefixo}.{t:02d}"
        presentes = tuple((f"{prefixo}.{p:02d}", 1) for p in ps if f"{prefixo}.{p:02d}" in contas)
        if total in contas and presentes:     # parcela que a companhia não usa vale zero
            regras.append((total, presentes))
    if stmt == "DFC" and "6.05" in contas:
        # variação de caixa = operações + investimentos + financiamentos + câmbio = saldo final − saldo inicial
        presentes = tuple((c, 1) for c in ("6.01", "6.02", "6.03", "6.04") if c in contas)
        if presentes:
            regras.append(("6.05", presentes))
        if "6.05.01" in contas and "6.05.02" in contas:
            regras.append(("6.05", (("6.05.02", 1), ("6.05.01", -1))))
    return regras


def resolve(stmt: str, copias: int, contas: dict[str, list[float]], *, tpl: str = "geral",
            comparativo: dict[str, float] | None = None, outra: dict[str, float] | None = None) -> dict[str, Escolha]:
    """Um valor por conta numa demonstração que veio em ``copias`` cópias.

    ``contas`` leva, para cada código, os valores das linhas (no máximo um por cópia; a ordem não importa).
    ``comparativo``: o que a entrega seguinte repete para o mesmo período, por código. ``outra``: o que outra
    demonstração da mesma entrega dá para a conta (ver ``ancora``). As duas só entram onde quem chama as tem.
    """
    votos: dict[str, Counter] = {}
    cand: dict[str, tuple] = {}
    feito: dict[str, Escolha] = {}
    dom: dict[str, list] = {}
    for conta, valores in contas.items():
        n = max(copias, len(valores))
        c = Counter(valores)
        if len(valores) < n:
            c[None] = n - len(valores)
        cand[conta] = tuple(sorted(c, key=_ordem))
        if len(c) == 1:
            feito[conta] = Escolha(cand[conta][0], "iguais", cand[conta])
        elif not any(c):                      # zero numa cópia, ausente na outra: é a mesma coisa
            feito[conta] = Escolha(0.0, "iguais", cand[conta])
        else:
            if None in c and 0.0 in c:        # idem: os votos da ausência contam para o zero
                c[0.0] += c.pop(None)
            dom[conta] = sorted(c, key=_ordem)
        votos[conta] = c
    if not dom:
        return feito
    regras = _somas(stmt, tpl, contas)

    def decide(conta: str, valor, rotulo: str) -> None:
        feito[conta] = Escolha(valor, rotulo, cand[conta])
        del dom[conta]

    def fecham(regra) -> tuple[list[str], list[tuple]] | None:
        """Contas em aberto da soma e as combinações dos valores delas que a fecham (``None``: a soma não opina).

        Soma em que só fecha "tudo zero" não opina: total preenchido com as parcelas em branco é o jeito mais comum
        de uma soma não fechar numa entrega normal (de 4% a 9% dos totais do segundo nível para baixo), e por isso
        "zero igual a zero" não prova que o total preenchido esteja errado.
        """
        total, parcelas = regra
        membros = [total] + [p for p, _ in parcelas]
        abertas = [m for m in membros if m in dom]
        if not abertas:
            return None
        tamanho = 1
        for m in abertas:
            tamanho *= len(dom[m])
        if tamanho > MAX_COMBOS:
            return None
        fixo = {m: _num(feito[m].valor) for m in membros if m in feito}
        boas, com_valor = [], False
        for combo in product(*(dom[m] for m in abertas)):
            v = {**fixo, **{m: _num(x) for m, x in zip(abertas, combo)}}
            erro = abs(v[total] - sum(s * v[p] for p, s in parcelas))
            if erro <= TOL:
                boas.append((erro, combo))
                com_valor = com_valor or any(v.values())
        if not com_valor:
            return None
        if any(e <= EXATO for e, _ in boas):  # havendo soma exata, arredondamento não é alternativa
            boas = [b for b in boas if b[0] <= EXATO]
        return abertas, [combo for _, combo in boas]

    def propaga(rotulo: str) -> None:
        """Tira de cada conta os valores que não fecham nenhuma soma, até nada mais mudar."""
        mudou = True
        while mudou and dom:
            mudou = False
            for regra in regras:
                r = fecham(regra)
                if not r:                     # soma que nenhuma combinação fecha não é evidência de nada
                    continue
                abertas, boas = r
                for i, m in enumerate(abertas):
                    vivos = {combo[i] for combo in boas}
                    if len(vivos) < len(dom[m]):
                        dom[m] = [x for x in dom[m] if x in vivos]
                        mudou = True
                        if len(dom[m]) == 1:
                            decide(m, dom[m][0], rotulo)

    def pela_evidencia(rotulo: str, evidencia: dict[str, float] | None) -> None:
        for conta in sorted(evidencia or {}, key=_fundo):
            if conta not in dom:
                continue
            alvo = evidencia[conta]
            perto = sorted(dom[conta], key=lambda v: (abs(_num(v) - alvo), _ordem(v)))
            d0 = abs(_num(perto[0]) - alvo)
            if d0 <= TOL and (len(perto) == 1 or abs(_num(perto[1]) - alvo) - d0 > EXATO):
                decide(conta, perto[0], rotulo)
                propaga(rotulo)

    def em_branco(conta: str) -> float | None:
        """O valor preenchido, se a conta é "em branco numa cópia, preenchida na outra" e nada aponta outra leitura."""
        cheios = [v for v in dom[conta] if _num(v) != 0]
        pai = _pai(conta)
        if len(cheios) != 1 or len(cheios) == len(dom[conta]) or (pai in contas and pai in dom):
            return None
        for regra in regras:
            if conta != regra[0] and conta not in [p for p, _ in regra[1]]:
                continue
            r = fecham(regra)
            if not r:
                continue
            abertas, boas = r
            i = abertas.index(conta)
            # a alternativa a "preenchida" tem de ser "tudo em branco": se com a conta zerada a soma fecha porque
            # outra conta compensa, são duas classificações do mesmo valor, e não uma cópia por preencher
            if not any(combo[i] == cheios[0] for combo in boas):
                return None
            if any(_num(combo[i]) == 0 and any(_num(x) != 0 for x in combo) for combo in boas):
                return None
        return cheios[0]

    propaga("soma")
    pela_evidencia("comparativo", comparativo)
    pela_evidencia("outra", outra)
    for conta in sorted(dom, key=_fundo):
        if conta in dom:
            n = sum(votos[conta].values())
            for v in dom[conta]:
                if 2 * votos[conta][v] > n:
                    decide(conta, v, "maioria")
                    propaga("maioria")
                    break
    achou = True
    while achou and dom:
        achou = False
        for conta in sorted(dom, key=_fundo):
            valor = em_branco(conta)
            if valor is not None:
                decide(conta, valor, "preenchida")
                propaga("preenchida")
                achou = True
                break
    while dom:
        conta = min(dom, key=_fundo)
        decide(conta, max(dom[conta], key=lambda v: (votos[conta][v], _num(v) != 0, _ordem(v))), "indefinida")
        propaga("indefinida")
    return feito
