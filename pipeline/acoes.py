"""Quantidade de ações de cada companhia: qual das fontes da CVM vale hoje.

A CVM publica a contagem em dois lugares, e nenhum deles está sempre certo:

- o formulário de referência (FRE) traz o capital em unidades, com a data em que foi aprovado; é reapresentado a
  cada alteração, mas há companhia que demora a atualizar a linha do capital;
- a "composição do capital" das DFP/ITR traz a contagem na data do balanço, em unidades ou em milhares (sem dizer
  qual), às vezes líquida das ações em tesouraria, às vezes digitada errado, e fica para trás quando o evento é
  posterior ao trimestre.

A regra daqui usa as duas, as datas de cada uma e um árbitro que vem do próprio balanço: o lucro por ação. Lucro
atribuído aos controladores dividido pelo lucro por ação dá a quantidade média em circulação no período, e isso
diz qual das duas contagens valia no balanço. O resultado sai com a fonte usada, a alternativa descartada e um
estado que a página mostra, para que divergência nenhuma fique escondida.

Grupamento e desdobramento têm um cuidado a mais: a cotação precisa estar na mesma base da contagem. `price_basis`
olha a série de preços e diz se a última cotação já é posterior ao evento; quando não é, o valor de mercado usa a
contagem anterior (cotação antiga × contagem antiga), nunca a mistura das duas.

Tudo aqui é função pura (sem banco nem rede); `pipeline/empresas.py` busca os dados e chama `resolve`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

SAME = 0.005            # diferença relativa até a qual duas contagens são a mesma
NET_OF_TREASURY = 0.002   # balanço + tesouraria = FRE, dentro desta margem: a composição veio líquida de tesouraria
EPS_GOOD = 0.06         # o lucro por ação confirma uma contagem quando o lucro implícito fica a até 6% do reportado
EPS_EXACT = 0.005       # ... ou a 0,5%, quando o capital do FRE foi aprovado dentro do próprio período do lucro
EPS_GAP = 0.02          # e a outra contagem fica pelo menos 2 pontos pior (e três vezes pior)
SPLIT_TOL = 0.002       # razão a até 0,2% de um inteiro: grupamento ou desdobramento
SPLIT_MAX = 100         # fatores acima disso são erro de digitação, não evento societário
RECENT_DAYS = 200       # FRE aprovado até este prazo antes do balanço: evento que o balanço pode não refletir
BIG = 1.9               # contagem que cai a menos da metade: grupamento, mesmo sem razão inteira
DRIFT = 0.10            # diferença pequena sem árbitro (opções exercidas, cancelamentos): vale o balanço
UNCHANGED = 0.0005      # o balanço "não se mexeu" de um trimestre para o outro
FRESH_DAYS = 400        # linha de capital do FRE aprovada até este prazo antes do balanço ainda é notícia recente
PRICE_LAG_DAYS = 120    # sem salto na série até este prazo depois da aprovação: cotação ainda na base antiga
HISTORY_DAYS = 400      # balanços que servem de prova de que a contagem mudou antes de o evento chegar ao pregão
NEAR_DAYS = 200         # balanço que serve de contagem para uma data: até este prazo dela
JUMP_TOL = 1.6          # razão de contagens a até 1,6 vez do salto do preço (o primeiro pregão na base nova oscila muito)
MARK_BEFORE_DAYS = 90   # sem balanço na contagem antiga: evento marcado pela bolsa até tantos dias antes da aprovação

FRE_ORDER = {"Capital Emitido": 0, "Capital Integralizado": 1, "Capital Subscrito": 2}


@dataclass(frozen=True)
class Count:
    """Uma contagem: ordinárias, preferenciais e total, com tesouraria quando conhecida, e a data a que se refere."""
    on: float = 0.0
    pn: float = 0.0
    total: float = 0.0
    tes: float | None = None
    dt: date | None = None

    def scaled(self, k: float) -> "Count":
        return Count(self.on * k, self.pn * k, self.total * k, None if self.tes is None else self.tes * k, self.dt)


@dataclass(frozen=True)
class Eps:
    """Lucro por ação básico do último balanço (R$ por ação), por classe, e o lucro do mesmo período (R$ mil)."""
    on: float | None = None
    pn: float | None = None
    lucro: float | None = None
    dt_ini: date | None = None


@dataclass
class Resolved:
    on: float
    pn: float
    total: float
    tes: float | None            # ações em tesouraria (None = desconhecida)
    dt: date | None              # data a que a contagem se refere
    fonte: str                   # 'FRE' ou 'DEM' (composição do capital da DFP/ITR)
    estado: str                  # ver ESTADOS
    alt_total: float | None = None   # a contagem da outra fonte, quando diverge
    alt_dt: date | None = None
    eps_total: float | None = None   # quantidade média em circulação implícita no lucro por ação
    fator: float | None = None       # grupamento/desdobramento: contagem anterior ÷ contagem atual
    t0: date | None = None           # a partir de quando a contagem atual pode valer na bolsa
    notas: list[str] = field(default_factory=list)


ESTADOS = {
    "ok": "Formulário de referência e balanço coincidem.",
    "liquido": "O balanço informa a quantidade já sem as ações em tesouraria; somadas, coincide com o formulário de referência.",
    "cancelada": "O formulário de referência traz o total do balanço menos as ações em tesouraria: tesouraria cancelada.",
    "fre_posterior": "O formulário de referência registra alteração do capital aprovada depois do último balanço.",
    "fre_pendente": "O formulário de referência registra capital aprovado que os balanços ainda não mostram.",
    "dem_posterior": "O capital do formulário de referência é anterior ao que o balanço mostra.",
    "dem_incoerente": "A composição do capital do balanço não bate com o lucro por ação do próprio balanço; vale o formulário de referência.",
    "evento": "Grupamento ou desdobramento: as duas fontes diferem pelo fator do evento.",
    "divergente": "As fontes divergem e não há como decidir com segurança.",
    "so_fre": "Só o formulário de referência informa a quantidade.",
    "defasada": "A bolsa marcou grupamento ou desdobramento depois da última contagem informada à CVM; a quantidade fica em branco.",
}


def _n(x: float) -> str:
    return f"{round(x):,}".replace(",", ".")


def _d(dt: date | None) -> str:
    return dt.strftime("%d/%m/%Y") if dt else "data não informada"


def event_name(fator: float) -> str:
    """'grupamento de 10 para 1', 'desdobramento de 1 para 4' ou, sem razão inteira, a variação em vezes."""
    k = fator if fator >= 1 else 1 / fator
    whole = round(k)
    if whole >= 2 and abs(k / whole - 1) <= SPLIT_TOL:
        return f"grupamento de {whole} para 1" if fator > 1 else f"desdobramento de 1 para {whole}"
    times = f"{k:.1f}".replace(".", ",")
    return f"redução de {times} vezes na quantidade de ações" if fator > 1 else f"aumento de {times} vezes na quantidade de ações"


def describe(estado: str, fonte: str, total: float, tes: float | None, dt: date | None, alt: float | None,
             alt_dt: date | None, fator: float | None, t0: date | None) -> tuple[str, str]:
    """(nível, frase) para a página: 'ok', 'nota' (diferença explicada) ou 'atencao' (precisa de conferência humana)."""
    fre = "formulário de referência"
    q = f"Quantidade de ações: {_n(total)}"
    a = _n(alt) if alt else "outro número"
    if estado == "ok":
        return "ok", f"{q}; {fre} e balanço coincidem."
    if estado == "liquido":
        return "ok", (f"{q}; o balanço informa o número já sem as {_n(tes or 0)} em tesouraria e, com elas, coincide com o {fre}.")
    if estado == "cancelada":
        return "nota", f"{q}, do {fre}; o balanço de {_d(alt_dt)} trazia {a}, e a diferença são as ações que estavam em tesouraria (canceladas)."
    if estado == "fre_posterior":
        return "nota", f"{q}, aprovada em {_d(dt)} segundo o {fre}; o balanço de {_d(alt_dt)} trazia {a}."
    if estado == "fre_pendente":
        return "nota", f"{q}, aprovada em {_d(dt)} segundo o {fre}; os balanços seguem com {a} (capital ainda não refletido nas demonstrações)."
    if estado == "dem_posterior":
        return "nota", f"{q}, do balanço de {_d(dt)}; o {fre} ainda traz {a}" + (f", de {_d(alt_dt)}." if alt_dt else ".")
    if estado == "dem_incoerente":
        return "nota", (f"{q}, do {fre}; a composição do capital no balanço ({a}) não bate com o lucro por ação do próprio "
                        "balanço e foi desconsiderada.")
    if estado == "evento":
        when = f"aprovado em {_d(t0)}" if fonte == "FRE" else (f"depois do balanço de {_d(t0)}" if t0 else "já refletido no balanço")
        name = event_name(fator) if fator else "mudança na quantidade de ações"
        return "nota", f"{q}, depois de {name} ({when}); antes eram {a}."
    if estado == "divergente":
        used, other = (fre, "o balanço") if fonte == "FRE" else ("balanço", f"o {fre}")
        return "atencao", f"{q}, do {used}; {other} traz {a} e os dados não explicam a diferença. Confira antes de usar."
    if estado == "so_fre":
        return "nota", f"{q}, do {fre}" + (f" (aprovada em {_d(dt)})" if dt else "") + "; não há composição do capital em balanço para conferir."
    return "atencao", "Quantidade de ações não informada."


def _rel(a: float, b: float) -> float:
    return abs(a - b) / max(abs(a), abs(b)) if a or b else 0.0


def split_factor(a: float, b: float) -> float | None:
    """Fator inteiro k de 2 a 100 tal que a ≈ k·b (devolve k) ou b ≈ k·a (devolve 1/k); None se não houver."""
    if not a or not b or a <= 0 or b <= 0:
        return None
    r = a / b
    big = r if r >= 1 else 1 / r
    k = round(big)
    if k < 2 or k > SPLIT_MAX or abs(big / k - 1) > SPLIT_TOL:
        return None
    return float(k) if r >= 1 else 1.0 / k


def pick_fre(rows: list[tuple], today: date, dem_total: float | None = None) -> Count | None:
    """
    A linha de capital do formulário de referência que vale: a de aprovação mais recente (capital autorizado não é
    capital emitido; data no futuro é erro de digitação e conta como desconhecida). Quando há mais de uma linha
    com a mesma data e totais diferentes, fica a mais próxima da composição do balanço; sem balanço, capital
    emitido, depois integralizado, depois subscrito.

    `rows`: (tipo, data de aprovação, ordinárias, preferenciais, total).
    """
    valid = [r for r in rows if r[0] in FRE_ORDER and r[4] and r[4] > 0]
    if not valid:
        return None
    when = lambda r: r[1] if r[1] and r[1] <= today else None
    latest = max((when(r) for r in valid if when(r)), default=None)
    cands = [r for r in valid if when(r) == latest]

    def key(r):
        far = 0.0
        if dem_total and dem_total > 0:
            far = round(min(abs(math.log(dem_total * s / r[4])) for s in (1, 1000)), 3)
        return (far, FRE_ORDER[r[0]])

    _, _, on, pn, total = min(cands, key=key)
    return Count(on or 0.0, pn or 0.0, total, None, latest)


def scale_dem(dem: Count, ref_total: float) -> tuple[Count, int]:
    """A composição do capital vem em unidades ou em milhares: fica a escala que mais aproxima do total de referência."""
    if not dem.total or not ref_total:
        return dem, 1
    best = min((1, 1000), key=lambda s: abs(math.log(dem.total * s / ref_total)))
    return (dem.scaled(best) if best != 1 else dem), best


def _implied(c: Count, eps: Eps | None, tes: float | None) -> tuple[float, float] | None:
    """(lucro em R$ mil que o lucro por ação implica para esta contagem, ações fora da tesouraria); None sem dados."""
    if eps is None or not eps.lucro or not (eps.on or eps.pn):
        return None
    total = c.total or (c.on + c.pn)
    if total <= 0:
        return None
    out = 1.0
    if tes and 0 < tes < total:
        out = 1 - tes / total
    on, pn = (c.on, c.pn) if c.on + c.pn > 0 else (total, 0.0)
    e_on = eps.on if eps.on else eps.pn
    e_pn = eps.pn if eps.pn else eps.on
    implied = (e_on * on + e_pn * pn) * out / 1e3   # R$ mil
    return (implied, total * out) if implied else None


def implied_profit_error(c: Count, eps: Eps | None, tes: float | None) -> float | None:
    """
    Erro relativo entre o lucro reportado e o que o lucro por ação implica para esta contagem (ações fora da
    tesouraria). O lucro por ação é testado como veio, mil vezes maior e mil vezes menor: há quem o informe em
    milhares de reais ou por lote de mil ações. None quando não há o que comparar.
    """
    r = _implied(c, eps, tes)
    if r is None:
        return None
    return min(abs(r[0] * k / eps.lucro - 1) for k in (0.001, 1, 1000))


@dataclass(frozen=True)
class EpsCheck:
    """Resultado da conferência lucro por ação × ações = lucro."""
    motivo: str                    # confere | depois | media | fator | fontes | nao_confere
    erro: float                    # diferença relativa no período que mais se aproxima
    margem: float                  # quanto o arredondamento do lucro por ação explica
    media: float | None = None     # ações em circulação que o lucro por ação implica
    de: float | None = None        # quantidade no início do período, quando mudou durante ele


def eps_check(c: Count, tes: float | None, periods: list[Eps], estado: str,
              history: list[tuple[date, float]]) -> EpsCheck | None:
    """
    Confere a contagem escolhida contra o lucro por ação do último balanço. ``periods`` são os períodos daquela
    entrega (o acumulado e, no ITR, o trimestre): basta um fechar. Quando nenhum fecha, diz por quê, do mais
    para o menos inocente: a quantidade mudou depois do balanço (``depois``), mudou durante o período e o lucro
    por ação usa a média (``media``), a diferença é um número inteiro de vezes, cara de grupamento ou
    desdobramento ainda não refletido (``fator``), as duas fontes concordam na quantidade e a diferença está no
    lucro por ação informado (``fontes``), ou nada explica (``nao_confere``).
    ``history`` = [(data do balanço, total de ações)], na mesma unidade da contagem.
    """
    cands = []
    for p in periods:
        r = _implied(c, p, tes)
        if r is None:
            continue
        implied, out = r
        err = min(abs(implied * k / p.lucro - 1) for k in (0.001, 1, 1000))
        margin = eps_margin(p) or 0.0
        cands.append((err - max(EPS_GOOD, 1.5 * margin), err, margin, p, out * p.lucro / implied, out))
    if not cands:
        return None
    slack, err, margin, *_ = min(cands, key=lambda x: x[0])
    if slack <= 0:
        return EpsCheck("confere", err, margin)
    if estado in ("evento", "fre_posterior", "fre_pendente", "cancelada"):
        return EpsCheck("depois", err, margin)
    # Nada fechou: as explicações usam a quantidade que o lucro por ação implica, período a período.
    shown = None
    for _, e, m, p, avg, out in cands:
        if avg <= 0:
            continue            # lucro por ação e lucro com sinais opostos: não há quantidade implícita
        shown = shown or (e, m, avg)
        start = p.dt_ini - timedelta(days=5) if p.dt_ini else None
        seen = sorted((d, t) for d, t in history if t and t > 0 and (start is None or d >= start))
        counts = [t for _, t in seen] + [c.total]
        lo, hi = min(counts), max(counts)
        if hi / lo > 1 + SAME and lo * (out / c.total - 0.03) <= avg <= hi * 1.03:
            return EpsCheck("media", e, m, avg, seen[0][1] if seen else None)
    for _, e, m, p, avg, out in cands:
        same_class_eps = not (p.on and p.pn) or abs(p.on / p.pn - 1) <= 0.12   # classes com lucro por ação muito
        if avg <= 0 or not same_class_eps:                                       # diferente: não há "quantidade implícita"
            continue
        ratio = max(out / avg, avg / out)
        whole = round(ratio)
        if 2 <= whole <= SPLIT_MAX and m <= 0.01 and abs(ratio / whole - 1) <= max(SAME, m):
            return EpsCheck("fator", e, m, avg)
    e, m, avg = shown or (err, margin, None)
    return EpsCheck("fontes" if estado in ("ok", "liquido") else "nao_confere", e, m, avg)


def eps_margin(eps: Eps | None) -> float | None:
    """
    Quanto o arredondamento do lucro por ação pode mexer na conta (erro relativo): meio dígito da última casa
    informada sobre o valor. Lucro por ação de 0,01 com duas casas não confere nada; 2,86558 confere ao décimo de milésimo.
    """
    worst = None
    for e in (eps.on, eps.pn) if eps else ():
        if not e:
            continue
        text = repr(abs(float(e)))
        if "e" in text:
            mantissa, exp = text.split("e")
            places = len(mantissa.split(".")[1]) - int(exp) if "." in mantissa else -int(exp)
        else:
            places = len(text.split(".")[1]) if "." in text else 0
        margin = 0.5 * 10 ** -places / abs(e)
        worst = margin if worst is None else max(worst, margin)
    return worst


def eps_count(eps: Eps | None, ref_total: float) -> float | None:
    """Quantidade média em circulação implícita no lucro por ação, na escala mais próxima do total de referência."""
    if eps is None or not eps.lucro:
        return None
    e = eps.on if eps.on else eps.pn
    if not e:
        return None
    base = eps.lucro * 1e3 / e
    if base <= 0:
        return None
    if not ref_total:
        return base
    return min((base * 1000, base, base / 1000), key=lambda v: abs(math.log(v / ref_total)))


def _confirms(good: float | None, bad: float | None, limit: float = EPS_GOOD) -> bool:
    if good is None or good > limit:
        return False
    return bad is None or (bad >= 3 * good and bad - good >= EPS_GAP)


def resolve(fre: Count | None, dem: Count | None, eps: Eps | None = None,
            history: list[tuple[date, float]] | None = None) -> Resolved | None:
    """
    Decide a quantidade de ações.

    `fre`: linha de capital do formulário de referência (dt = data de aprovação). `dem`: composição do capital da
    última DFP/ITR, como veio (dt = data do balanço). `eps`: lucro por ação do mesmo balanço. `history`: totais
    dos balanços anteriores, como vieram, (data, total), em qualquer ordem.
    """
    if fre is None or not fre.total or fre.total <= 0:
        return None   # sem formulário de referência não há como saber a escala da composição do capital
    if dem is None or not dem.total or dem.total <= 0:
        return Resolved(fre.on, fre.pn, fre.total, None, fre.dt, "FRE", "so_fre")
    d, scale = scale_dem(dem, fre.total)
    tes = d.tes if d.tes is not None and 0 <= d.tes < d.total else None
    e_total = eps_count(eps, fre.total)
    newest = max(filter(None, (fre.dt, d.dt)), default=None)
    known = dict(eps_total=e_total)

    if tes and _rel(fre.total, d.total + tes) <= NET_OF_TREASURY and _rel(fre.total, d.total + tes) < _rel(fre.total, d.total):
        return Resolved(fre.on, fre.pn, fre.total, tes, newest, "FRE", "liquido", **known)
    if _rel(fre.total, d.total) <= SAME or (scale == 1000 and abs(fre.total - d.total) <= 1000):
        if scale == 1 and d.total != fre.total and fre.dt and d.dt and d.dt > fre.dt and d.on + d.pn > 0:
            # Diferença mínima com o balanço em unidades e mais novo que a linha do FRE: vale o balanço.
            return Resolved(d.on, d.pn, d.total, tes, d.dt, "DEM", "ok", **known)
        return Resolved(fre.on, fre.pn, fre.total, tes, newest, "FRE", "ok", **known)
    if tes and _rel(fre.total, d.total - tes) <= UNCHANGED:
        return Resolved(fre.on, fre.pn, fre.total, 0.0, newest, "FRE", "cancelada", alt_total=d.total, alt_dt=d.dt, **known)

    k = split_factor(d.total, fre.total)          # contagem do balanço ÷ contagem do FRE
    ratio = d.total / fre.total
    fre_later = bool(fre.dt and d.dt and fre.dt > d.dt)
    gap = (d.dt - fre.dt).days if fre.dt and d.dt else None
    tes_f = tes if tes is not None and tes < fre.total else None

    def after_change() -> float | None:
        """Tesouraria quando o FRE é mais novo que o balanço: ação cancelada sai da tesouraria."""
        if tes is not None and fre.total < d.total:
            return max(0.0, tes - (d.total - fre.total))
        return tes_f

    def use_fre(estado: str, tes_now: float | None, **extra) -> Resolved:
        return Resolved(fre.on, fre.pn, fre.total, tes_now, fre.dt, "FRE", estado,
                        alt_total=d.total, alt_dt=d.dt, **known, **extra)

    def use_dem(estado: str, **extra) -> Resolved:
        return Resolved(d.on, d.pn, d.total, tes, d.dt, "DEM", estado,
                        alt_total=fre.total, alt_dt=fre.dt, **known, **extra)

    fit_d = implied_profit_error(d, eps, tes)
    fit_f_strict = implied_profit_error(fre, eps, tes_f)
    fits = [e for e in (fit_f_strict, implied_profit_error(fre, eps, None)) if e is not None]
    fit_f_loose = min(fits) if fits else None
    inside = bool(eps and eps.dt_ini and fre.dt and fre.dt >= eps.dt_ini)   # capital aprovado dentro do período do lucro
    eps_says_dem = _confirms(fit_d, fit_f_strict, EPS_EXACT if inside else EPS_GOOD)
    eps_says_fre = _confirms(fit_f_loose, fit_d)

    if fre_later:
        if k is not None or ratio >= BIG:
            # Grupamento ou desdobramento aprovado depois do balanço: a tesouraria acompanha o fator.
            return use_fre("evento", None if tes is None else tes / ratio, fator=ratio, t0=fre.dt)
        return use_fre("fre_posterior", after_change())   # aumento de capital ou cancelamento depois do trimestre

    if k is not None:
        # O lucro por ação não diz qual contagem é a atual num grupamento (só em que base o balanço foi feito):
        # decide a data. Aprovação recente: o balanço ainda mostra a contagem antiga. Linha antiga do FRE: só
        # vale o balanço se o lucro por ação o confirmar; fator inteiro sem confirmação costuma ser dígito a mais.
        if gap is not None and gap <= RECENT_DAYS:
            return use_fre("evento", None if tes is None else tes / ratio, fator=ratio, t0=fre.dt)
        if eps_says_dem:
            return use_dem("evento", fator=1 / ratio)
        return use_fre("divergente", tes_f if tes_f is not None and tes_f < 0.3 * fre.total else None)

    # A história dos balanços diz se a contagem do FRE é um estado antigo (já apareceu num balanço anterior) ou
    # uma notícia que os balanços ainda não registraram (o balanço não se mexeu ao atravessar a data de aprovação).
    past = []
    for dt, total in history or []:
        if dt and total and total > 0 and (d.dt is None or dt < d.dt):
            past.append((dt, min((total, total * 1000), key=lambda v: abs(math.log(v / fre.total)))))
    seen = any(_rel(total, fre.total) <= SAME for _, total in past)
    before = max(((dt, total) for dt, total in past if fre.dt and dt < fre.dt), default=None)
    unchanged = before is not None and _rel(before[1], d.total) <= UNCHANGED
    drift_small = abs(ratio - 1) <= DRIFT

    if not seen and unchanged:
        return use_fre("fre_pendente", after_change())
    if eps_says_dem:
        # FRE parado numa contagem bem maior: houve grupamento no caminho, e a cotação precisa ser conferida.
        return use_dem("dem_posterior", fator=1 / ratio if 1 / ratio >= BIG else None)
    if eps_says_fre:
        return use_fre("dem_incoerente", tes_f if tes_f is not None and tes_f < 0.3 * fre.total else None)
    if seen and drift_small:
        return use_dem("dem_posterior")
    if not seen and gap is not None and gap <= FRESH_DAYS:
        return use_fre("divergente", after_change())   # linha recente do FRE que o balanço não acompanhou
    if drift_small:
        return use_dem("divergente")                   # diferença pequena, FRE antigo: vale o balanço, com o aviso
    return use_fre("divergente", tes_f if tes_f is not None and tes_f < 0.3 * fre.total else None)


def event_start(history: list[tuple[date, float]], now_total: float) -> date | None:
    """
    Para um evento em que o balanço já mostra a contagem atual: a data do último balanço que ainda mostrava a
    anterior. `history`: (data, total já na escala certa), do mais recente para o mais antigo. None quando toda a
    série conhecida já está na contagem atual (evento mais antigo que os dados).
    """
    for dt, total in history:
        if not total or total <= 0:
            continue
        r = total / now_total
        if r >= BIG or r <= 1 / BIG:
            return dt
    return None


def price_basis(series: list[tuple[date, float]], t0: date | None, fator: float) -> str:
    """
    A última cotação da série está na base de depois ('depois') ou de antes ('antes') do evento?

    `series`: (data, cotação) em ordem crescente. `fator`: contagem anterior ÷ contagem atual (10 num grupamento
    de 10 para 1; 0,1 num desdobramento de 1 para 10): é quanto a cotação deve saltar. Procura, a partir de `t0`,
    um passo entre duas cotações seguidas mais perto do fator que de zero (em logaritmo). Sem `t0` o evento é
    mais antigo que os dados, e a cotação já é posterior.
    """
    if not series or not fator or fator <= 0 or abs(math.log(fator)) < math.log(BIG) - 1e-9:
        return "depois"
    last_dt = series[-1][0]
    if t0 is None:
        return "depois"
    if last_dt <= t0:
        return "antes"
    target = math.log(fator)
    for (d0, p0), (d1, p1) in zip(series, series[1:]):
        if d1 <= t0 or not p0 or not p1 or p0 <= 0 or p1 <= 0:
            continue
        step = math.log(p1 / p0)
        if abs(step - target) < abs(step):
            return "depois"
    return "antes" if (last_dt - t0).days <= PRICE_LAG_DAYS else "depois"


def marked_basis(events: list[tuple[date, str, float]], fator: float | None, since: date | None, last_dt: date) -> str | None:
    """
    A base da cotação pelos eventos que a bolsa marcou no papel. `events`: (data, letras, razão de preços), com G
    para grupamento e B para bonificação ou desdobramento; `fator`: contagem anterior ÷ atual (acima de 1 pede
    grupamento, abaixo pede bonificação ou desdobramento); `since`: só valem eventos depois desta data.

    'depois' quando um evento do sentido certo aconteceu até `last_dt` (a data da cotação); 'antes' quando só
    aconteceu depois dela; None quando a bolsa não marcou nada que decida, e aí quem julga é `price_basis`, pela
    série de preços. A data marcada pela bolsa vale mais que a busca de um salto a partir da aprovação: a data que
    a companhia informa pode ser a de uma alteração de capital posterior ao primeiro pregão na base nova.
    """
    if not fator or fator <= 0 or abs(math.log(fator)) < math.log(BIG) - 1e-9:
        return None
    letra = "G" if fator > 1 else "B"
    hits = [d for d, letras, _ in events if letra in (letras or "") and (since is None or d > since)]
    if not hits:
        return None
    return "depois" if min(hits) <= last_dt else "antes"


def mark_window(fonte: str | None, t0: date | None, alt_dt: date | None) -> date | None:
    """
    A partir de quando um evento marcado pela bolsa pode ser o da mudança de contagem (o `since` de `marked_basis`).
    Contagem do formulário de referência: a mais antiga entre a aprovação e o balanço que ainda mostrava a contagem
    anterior; contagem do balanço: o último balanço na contagem anterior. Em qualquer caso com uma folga, porque o
    balanço pode demorar a mostrar a mudança.
    """
    ref = min(filter(None, (t0, alt_dt)), default=None) if fonte == "FRE" else t0
    return ref - timedelta(days=MARK_BEFORE_DAYS) if ref else None


def count_reflects(event_dt: date, razao: float | None, total: float | None, dt: date | None,
                   history: list[tuple[date, float]]) -> bool:
    """
    A contagem em uso já reflete o grupamento ou desdobramento que a bolsa marcou em `event_dt`?

    `razao`: fechamento do primeiro pregão na base nova ÷ fechamento anterior (perto de 10 num grupamento de 10
    para 1). `total` e `dt`: a contagem em uso e a data a que se refere. `history`: (data, total na mesma escala)
    dos balanços. Só julga salto de grupamento ou desdobramento (a partir de `BIG`).

    Reflete quando a mudança está registrada: a contagem em uso difere de algum balanço dos `HISTORY_DAYS`
    anteriores ao evento, no sentido do evento, em pelo menos `BIG` vezes (a proporção exata não é exigida, porque
    reestruturação costuma juntar grupamento e aumento de capital); ou algum balanço posterior ao evento mostra essa
    mudança em relação ao último anterior (a contagem pode ter mudado de novo depois: desdobramento seguido de
    grupamento volta ao número de partida). Sem registro, contagem de data anterior ao evento não o reflete;
    contagem de data posterior só é recusada quando ficou idêntica à do último balanço anterior ao evento (a
    companhia repetiu o número antigo).
    """
    if not razao or razao <= 0 or abs(math.log(razao)) < math.log(BIG) - 1e-9 or not total or total <= 0:
        return True
    sign = 1 if razao > 1 else -1          # grupamento: a contagem cai; desdobramento ou bonificação: sobe
    earlier = sorted(((d, old) for d, old in history
                      if d and old and old > 0 and d < event_dt and (event_dt - d).days <= HISTORY_DAYS), reverse=True)
    big = math.log(BIG) - 1e-9
    if any(sign * math.log(old / total) >= big for _, old in earlier):
        return True
    if earlier and any(sign * math.log(earlier[0][1] / now) >= big
                       for d, now in history if d and now and now > 0 and d >= event_dt):
        return True
    if dt and dt >= event_dt:
        return not (earlier and _rel(earlier[0][1], total) <= SAME)
    return False


def count_on(day: date, events: list[tuple[date, float]], now_total: float | None,
             history: list[tuple[date, float]]) -> tuple[date, float] | None:
    """
    A quantidade de ações na data `day`, quando a bolsa marcou grupamento, bonificação ou desdobramento depois dela:
    o balanço mais próximo de `day` que está na mesma base. É o denominador das posições de fundos, que a CVM divulga
    com meses de defasagem: dividir posição antiga pela contagem de hoje erra na proporção do evento.

    `events`: (data, razão de preços) de todos os eventos marcados. `history`: (data, total como veio no balanço, em
    unidades ou em milhares). `now_total`: a contagem em uso hoje, já depois dos eventos (None quando não é
    conhecida, e aí não há como conferir nada). Serve o balanço sem evento entre ele e `day`, a até `NEAR_DAYS`
    dias, cuja razão para a contagem de hoje fique a até `JUMP_TOL` vezes do salto somado dos eventos posteriores a
    `day`; a mesma conferência escolhe a escala do balanço. Ficam de fora o balanço entregue depois do evento, que
    às vezes já traz a contagem nova mesmo com data anterior, e a companhia que mudou o capital junto com o evento:
    nesses casos a contagem da data não é conhecida. Devolve (data do balanço, total em unidades) ou None.
    """
    after = [k for d, k in events if d > day and k and k > 0]
    if not after or not now_total or now_total <= 0:
        return None
    jump = sum(math.log(k) for k in after)
    marks = [d for d, _ in events]
    near = sorted(((abs((d - day).days), d, x) for d, x in history if d and x and x > 0), key=lambda c: (c[0], c[1]))
    for gap, d, x in near:
        if gap > NEAR_DAYS:
            break
        lo, hi = min(d, day), max(d, day)
        if any(lo < m <= hi for m in marks):
            continue                      # há evento entre o balanço e a data: bases diferentes
        for scale in (1, 1000):
            if abs(math.log(x * scale / now_total) - jump) <= math.log(JUMP_TOL):
                return d, x * scale
    return None


def describe_stale(count: float | None, count_dt: date | None, event_dt: date | None, razao: float | None) -> tuple[str, str]:
    """(nível, frase) da contagem anterior a um grupamento ou desdobramento que a bolsa já marcou (estado 'defasada')."""
    if razao and razao > 0:
        k = razao if razao >= 1 else 1 / razao
        times = f"{k:.1f}".replace(".", ",")
        what = "grupamento" if razao >= 1 else "bonificação ou desdobramento"
        jump = f" (o preço fechou {times} vezes {'acima' if razao >= 1 else 'abaixo'} do pregão anterior)"
    else:
        what, jump = "grupamento ou desdobramento", ""
    have = f"{_n(count)} em {_d(count_dt)}" if count else "a que consta"
    return "atencao", (f"A B3 marcou {what} das ações em {_d(event_dt)}{jump}, mas a última quantidade de ações informada à "
                       f"CVM, {have}, é anterior ao evento. Cotação na base nova com quantidade na base antiga erraria o valor "
                       "de mercado nessa mesma proporção: a ficha fica sem quantidade de ações, valor de mercado e múltiplos de "
                       "mercado até a companhia atualizar o capital na CVM.")


def basis_factor(px: float | None, ref: float | None, fator: float | None) -> float:
    """
    O que multiplica as ações de hoje para casar com a cotação `px`, dado que `ref` é uma cotação anterior ao evento:
    `fator` (contagem anterior ÷ atual) se `px` ainda é da base antiga, 1 se já é da nova. É a regra que a página
    aplica à cotação do dia e à digitada (app/js/valor.js, basisFactor); as duas são testadas juntas.
    """
    if not px or px <= 0 or not ref or ref <= 0 or not fator or fator <= 0 or fator == 1:
        return 1.0
    step, jump = math.log(px / ref), math.log(fator)
    return 1.0 if abs(step - jump) < abs(step) else float(fator)
