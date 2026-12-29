"""CADE — leitura dos textos de editais, despachos e resumos de atos de concentração.

O CADE descreve cada operação em texto corrido: o edital que dá publicidade à
notificação (partes, natureza da operação, setor), o despacho da Superintendência-Geral
que a decide e o resumo que as próprias requerentes escrevem. Este módulo transforma
esses textos em campos:

- ``separar_partes``   "A, B e C" → nomes; vírgula e " e " também aparecem dentro das razões sociais
- ``tipo_operacao``    natureza da operação → categorias
- ``decisao``          teor de uma decisão (CSV ou despacho) → um termo do vocabulário único
- ``cnaes``            códigos CNAE citados no setor
- ``edital`` e ``despacho``   documento publicado no SEI → registro
- ``papeis``           quem adquire e quem é adquirido, pelo resumo da operação

São regras sobre texto livre, medidas contra o CSV de dados abertos do próprio CADE:
a separação de partes erra a contagem em cerca de 2% das listas, 99,7% dos despachos
de 2026 caem em alguma categoria de decisão e o papel atribuído a uma parte estava
certo em nove de cada dez casos conferidos à mão. O texto original acompanha cada
registro para conferência.
"""
from __future__ import annotations

import collections
import datetime as dt
import html
import json
import re
import unicodedata
from pathlib import Path

from .util import strip_accents

LEXICO = Path(__file__).resolve().parent / "ref" / "cade_lexico.json"


def _plano(texto: str | None) -> str:
    """Minúsculas sem acento: forma em que as regras de categoria são escritas."""
    return strip_accents(texto or "").lower()


# --------------------------------------------------------------------------- processo e datas

PROCESSO = re.compile(r"(\d{5})\s?\.\s?(\d{6})\s?/\s?(\d{4})\s?-\s?(\d{2})")
_MESES = {m: i + 1 for i, m in enumerate(
    "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split())}


def _digito(digitos: str) -> str:
    resto = 11 - sum(int(d) * peso for d, peso in zip(reversed(digitos), range(2, 2 + len(digitos)))) % 11
    return str(resto - 10 if resto >= 10 else resto)


def processo_valido(numero: str) -> bool:
    """Confere os dois dígitos verificadores (módulo 11) do número único de protocolo.

    Resumos e editais são digitados à mão: um número com dígito trocado criaria um
    caso que não existe, então só entram os que passam na conferência.
    """
    d = re.sub(r"\D", "", numero or "")
    if len(d) != 17:
        return False
    primeiro = _digito(d[:15])
    return d[15:] == primeiro + _digito(d[:15] + primeiro)


def processos(texto: str | None) -> list[str]:
    """Números de processo válidos citados em ``texto``, na ordem em que aparecem e sem repetição."""
    achados = ("{}.{}/{}-{}".format(*m.groups()) for m in PROCESSO.finditer(texto or ""))
    return [p for p in dict.fromkeys(achados) if processo_valido(p)]


def data_extenso(texto: str | None) -> dt.date | None:
    """'24 de dezembro de 2026' ou '1º de fevereiro de 2018' → data."""
    m = re.search(r"(\d{1,2})\s*[ºo°]?\s+de\s+([A-Za-zçÇãÃ]+)\s+de\s+(\d{4})", texto or "")
    mes = _MESES.get(_plano(m.group(2))) if m else None
    try:
        return dt.date(int(m.group(3)), mes, int(m.group(1))) if mes else None
    except ValueError:
        return None


def data_br(texto: str | None) -> dt.date | None:
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", texto or "")
    try:
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
    except ValueError:
        return None


# --------------------------------------------------------------------------- partes
#
# "A, B e C" não pode ser cortado às cegas em vírgulas e " e ": os dois aparecem dentro de
# razões sociais ("Santander Corretora de Seguros, Investimentos e Serviços S.A."). O texto
# é cortado em todos os separadores e cada fragmento volta a se juntar ao anterior enquanto
# o nome acumulado não parece completo e o fragmento parece continuação dele (substantivo
# comum de atividade, início em minúscula, sufixo societário solto).

_SUFIXO = (r"S\.\s?A\.?(?:\s?U\.?)?(?: de C\.?\s?V\.?)?|S/A|SA|Ltda\.?|LTDA\.?|Limitada|EIRELI|Inc\.?|Incorporated|LLC|L\.L\.C\.?|"
           r"LLP|L\.P\.?|LP|Ltd\.?|LTD\.?|Limited|PLC|plc|Plc|Corp\.?|Corporation|Co\.|Company|B\.\s?V\.?|BV|N\.\s?V\.?|NV|"
           r"GmbH(?: & Co\.? KG)?|AG|SE|KG|KGaA|S\.\s?p\.\s?A\.?|SpA|S\.\s?[rR]\.\s?[lL]\.?|S\.\s?à\.?\s?r\.\s?l\.?|S\.?[aA]\.?[rR]\.?[lL]\.?|"
           r"SAS|S\.A\.S\.?|S\.L\.?U?\.?|AB|ASA|A/S|Oyj?|PJSC|JSC|Pte\.?(?:\s?Ltd\.?)?|Pty\.?(?:\s?Ltd\.?)?|K\.K\.?|"
           r"S\.C\.A\.?|SCA|SCSp|S\.C\.Sp\.?|S\.\s?de R\.L\.(?: de C\.V\.)?|ICAV|SICAV|SPE|S\.C\.P\.?|SCP")
_TEM_SUFIXO = re.compile(r"(?<![A-Za-zÀ-ÿ.])(?:%s)(?![A-Za-zÀ-ÿ])" % _SUFIXO)
_SUFIXO_NO_FIM = re.compile(r"(?<![A-Za-zÀ-ÿ.])(?:%s)\.?\s*(?:\([^)]*\)\s*)?(?:\s[-–]\s*[^,;]*)?$" % _SUFIXO)
_SO_SUFIXO = re.compile(r"^(?:%s|ME|EPP)\.?(?:\s*\([^)]*\))?$" % _SUFIXO)
# Palavras que, no fim do nome, o completam mesmo sem sufixo societário...
_FIM_DE_ENTIDADE = re.compile(r"(?:\b(?:Fund|Funds|Holdings?|Group|Partners|Trust|Bank|Multiestrat[ée]gia|Responsabilidade Limitada|"
                              r"Investimento no Exterior|Cr[ée]dito Privado|Padronizados?)|\))\s*$")
_FIM_DE_FUNDO = re.compile(r"\b(?:Funds?|Trust|Bank|Multiestrat[ée]gia|Responsabilidade Limitada|Investimento no Exterior|"
                           r"Cr[ée]dito Privado|Padronizados?|FIP|FII|FIDC|FIM)\s*$")
_SO_GRUPO = re.compile(r"^Grupo\s+\S+(?:\s+\S+)?$")
# ...e as que, no começo do fragmento, anunciam outra parte.
_INICIO_DE_ENTIDADE = re.compile(r"^(?:Fundos?\b|Cooperativa|Associa[çc][ãa]o|Funda[çc][ãa]o|Banco\b|Companhia|Cia\.?\s|Grupo\b|"
                                 r"Instituto|Cons[óo]rcio|Hospital|Usina|Uni[ãa]o\b|Estado\b|Munic[íi]pio|Sr\.|Sra\.|Esp[óo]lio|"
                                 r"Sociedade\b)", re.I)
_ATIVIDADE = re.compile(
    r"\b(Com[ée]rcio|Ind[úu]strias?|Servi[çc]os?|Participa[çc][õo]es|Participa[çc][ãa]o|Investimentos?|Administra[çc][ãa]o|"
    r"Administradora|Empreendimentos?|Importa[çc][ãa]o|Exporta[çc][ãa]o|Distribui[çc][ãa]o|Distribuidora|Log[íi]stica|"
    r"Transportes?|Consultoria|Gest[ãa]o|Tecnologia|Engenharia|Constru[çc][õo]es|Construtora|Alimentos|Bebidas|"
    r"Representa[çc][õo]es|Corretora|Seguros|Energia|Minera[çc][ãa]o|Agropecu[áa]ria|Agr[íi]cola|Imobili[áa]ri[ao]s?|"
    r"Incorpora[çc][õo]es|Incorporadora|Holdings?|Capital|Partners|Group|Grupo|Company|Companhia|Banco|Sistemas|"
    r"Solu[çc][õo]es|Produtos|Qu[íi]mic[oa]s?|Farmac[êe]utic[ao]s?|Sa[úu]de|Hospital|Educa[çc][ãa]o|Educacional|"
    r"Combust[íi]veis|Petr[óo]leo|G[áa]s|Fundo|Fund|Trust|Equity|Ventures?|Assessoria|Armaz[ée]ns|Gerais|Loca[çc][ãa]o|"
    r"Telecomunica[çc][õo]es|Comunica[çc][õo]es|Publicidade|M[íi]dia|Digital|Pagamentos|Financeira|Cr[ée]dito|"
    r"Securitizadora|Internacional|International|Global|Brasil|Brazil|Investment|Management|Limited|Corporation)\b", re.I)
# Substantivos que continuam uma razão social depois de "," ou " e "...
_CONTINUACAO = (r"Com[ée]rcio|Ind[úu]strias?|Gest[ãa]o|Servi[çc]os|Investimentos|Empreendimentos|Log[íi]stica|Transportes|Tecnologia|"
                r"Engenharia|Alimentos|Bebidas|Seguros|Resseguros|Energia|Produtos|Armaz[ée]ns|Neg[óo]cios|Meios|Outr[oa]s|"
                r"Insumos|M[áa]quinas|Pe[çc]as|T[íi]tulos|Valores|C[âa]mbio|Varejo|Atacado|Agroneg[óo]cios?|Bioenergia|"
                r"Celulose|Papel|A[çc][úu]car|[ÁA]lcool|Etanol|G[áa]s|[ÓO]leo|Saneamento|Infraestrutura|Turismo|Eventos|"
                r"Ensino|Pesquisa|Fomento|Urbanismo|Im[óo]veis|Sa[úu]de|Cosm[ée]ticos|Medicamentos|Fertilizantes|Gr[ãa]os|"
                r"Cereais|Carnes|Latic[íi]nios|Embalagens|Pl[áa]sticos|Metais|A[çc]os?|Ferro|Cimentos?|Tintas|Vidros|"
                r"T[êe]xteis|Cal[çc]ados|Confec[çc][õo]es|M[óo]veis|Ve[íi]culos|Autope[çc]as|Pneus|Navega[çc][ãa]o|Portos|"
                r"Terminais|Rodovias|Ferrovias|Aeroportos|Telecom|Internet|Software|Sistemas|Dados|M[íi]dia|Not[íi]cias|"
                r"Marketing|Propaganda|Franquias|Restaurantes|Hot[ée]is|Shopping|Lazer|Esportes|Cultura|Arte|Design|"
                r"Advocacia|Auditoria|Contabilidade|Per[íi]cia|Vigil[âa]ncia|Limpeza|Conserva[çc][ãa]o|Facilities|"
                r"Capital|Asset|Wealth|Trading|Shipping|Offshore|Onshore|Upstream|Downstream|Midstream|Renov[áa]veis|"
                r"Sustentabilidade|Ambiental|Res[íi]duos|Reciclagem|[ÁA]gua|Esgoto|Florestal|Pecu[áa]ria|Agricultura|"
                r"Avicultura|Suinocultura|Aquicultura|Pesca|Sementes|Mudas|Defensivos|Nutri[çc][ãa]o|Ra[çc][õo]es|Gen[ée]tica")
# ...e qualquer palavra com terminação típica de substantivo comum (Participações, Especialidades, Derivados).
_TERMINACAO = (r"(?=\w{6,}\b)\w*(?:[çc][õo]es|[çc][ãa]o|mentos?|dades?|agens?|oria|orias|ncias?|ismos?|[ií]sticas?|logias?|"
               r"urgias?|arias?|[íi]veis|[óo]veis|antes|entes|ados|idos|adas|idas|[íi]c[oa]s|ivos|ivas|[áa]ri[oa]s|ais|tur[ao]s?)")
_INICIO_DE_CONTINUACAO = re.compile(r"^(?:%s|%s)\b" % (_CONTINUACAO, _TERMINACAO))
# Prenomes com cara de substantivo comum (-aria, -ário, -ção).
_PRENOME = re.compile(r"^(?:Maria|M[áa]rio|D[áa]rio|Ros[áa]rio|Hil[áa]rio|Janu[áa]rio|Ces[áa]rio|Oleg[áa]rio|Concei[çc][ãa]o|Marias)\b")
_PESSOA = re.compile(r"^(?:[A-ZÀ-Ý][\wÀ-ÿ'’.-]*|d[aeo]s?|e|del|von|van|der|di|la|le)"
                     r"(?:\s+(?:[A-ZÀ-Ý][\wÀ-ÿ'’.-]*|d[aeo]s?|e|del|von|van|der|di|la|le)){0,8}$")
# "A Ltda. B S.A.": sufixo seguido de maiúscula, sem separador entre as duas partes.
_SEM_SEPARADOR = re.compile(r"((?:Ltda|LTDA|S\.A|S/A)\.?)\s+(?=[A-ZÀ-Ý0-9])"
                            r"(?!(?:de|do|da|dos|das|e|ME|EPP|EIRELI|SPE|SCP|Ltd|Inc|LLC|Brasil|Brazil|%s)\b)" % _CONTINUACAO)
_ABREVIATURA_NO_FIM = re.compile(r"(?:S\.A|S\.A\.U|Ltda|LTDA|Inc|Ltd|LTD|Corp|Co|B\.V|N\.V|L\.P|S\.p\.A|S\.r\.l|S\.à r\.l|Pte|Pty|K\.K|S\.C\.A)$")
SEPARADOR = re.compile(r"(\s*;\s*(?:e\s+)?|\s*,\s*(?:e\s+)?|\s+[eE]\s+|\s+/\s+)")
# Razões sociais que contêm separadores de lista ("B3 S.A. - Brasil, Bolsa, Balcão").
NOMES_PROTEGIDOS = (r"Brasil, Bolsa, Balc[ãa]o",)

_lexico: frozenset[str] | None = None


def lexico() -> frozenset[str]:
    """Palavras que continuam uma razão social, aprendidas das razões sociais do CSV do CADE."""
    global _lexico
    if _lexico is None:
        _lexico = frozenset(json.loads(LEXICO.read_text(encoding="utf-8"))["palavras"]) if LEXICO.exists() else frozenset()
    return _lexico


def _primeira_palavra(fragmento: str) -> str:
    m = re.match(r"[^\W\d_]+", fragmento)
    return _plano(m.group(0)) if m else ""


def aprender_lexico(nomes) -> list[str]:
    """Palavras que seguem "," ou " e " DENTRO de razões sociais oficiais e raramente começam uma.

    É como ``ref/cade_lexico.json`` foi gerado ("Indústria e Comércio", "Ginástica e Dança"):
    sem ele a separação erra perto de 6% das listas; com ele, 2%.
    """
    depois, inicio = collections.Counter(), collections.Counter()
    for nome in nomes:
        pedacos = SEPARADOR.split(re.sub(r"\s+", " ", nome or "").strip())
        frags = [p.strip() for p in pedacos[::2] if p.strip()]
        if frags:
            inicio[_primeira_palavra(frags[0])] += 1
        for frag in frags[1:]:
            palavra = _primeira_palavra(frag)
            if len(palavra) > 2 and not _SO_SUFIXO.match(frag) and not _INICIO_DE_ENTIDADE.match(frag):
                depois[palavra] += 1
    return sorted(p for p, n in depois.items() if n >= 2 * inicio.get(p, 0))


def _e_continuacao(fragmento: str) -> bool:
    if fragmento[:1].islower():
        return True
    if _PRENOME.match(fragmento):
        return False
    return bool(_INICIO_DE_CONTINUACAO.match(fragmento)) or _primeira_palavra(fragmento) in lexico()


def _termina_em_sufixo(nome: str) -> bool:
    m = _SUFIXO_NO_FIM.search(nome)
    return bool(m and m.start() > 0)


def _tem_sufixo(nome: str) -> bool:
    return any(m.start() > 0 for m in _TEM_SUFIXO.finditer(nome))


def _junta(nome: str, separador: str, frag: str) -> bool:
    """Decide se ``frag`` continua ``nome`` (True) ou começa outra parte (False)."""
    continua = _e_continuacao(frag)
    if _SO_SUFIXO.match(frag):                       # "IINO Kaiun Kaisha, Ltd."
        return True
    if ";" in separador:                             # ponto e vírgula sempre separa partes
        return False
    if frag[:1].islower():                           # exceção: "Tata Steel Limited e thyssenkrupp AG"
        return not (_termina_em_sufixo(nome) and _TEM_SUFIXO.search(frag))
    if "/" in separador:
        return not (_termina_em_sufixo(nome) or _FIM_DE_ENTIDADE.search(nome))
    if _termina_em_sufixo(nome) or nome.endswith(")"):       # "Vale S.A." | "Mineração Usiminas S.A."
        return False
    if _FIM_DE_FUNDO.search(nome) or _SO_GRUPO.match(nome):  # "... FIP Multiestratégia" e "Grupo SNF" já estão completos
        return False
    if _FIM_DE_ENTIDADE.search(nome):                # "X Holding" | "Participações S.A."
        return continua and not _INICIO_DE_ENTIDADE.match(frag)
    if _tem_sufixo(nome):                            # "Fulano S.A. Indústria" | "Comércio"
        return continua and not _TEM_SUFIXO.search(frag) and not _INICIO_DE_ENTIDADE.match(frag)
    if _INICIO_DE_ENTIDADE.match(frag):              # "Fundo ...", "Banco ...", "Companhia ..." começam outra parte
        return False
    return continua                                  # sem sufixo ainda: junta substantivo comum, separa nome próprio


def _separa_coladas(nome: str) -> list[str]:
    """Desfaz "A Ltda. B S.A.", duas partes escritas sem separador."""
    m = _SEM_SEPARADOR.search(nome)
    resto = nome[m.end():] if m else ""
    pessoa = (_PESSOA.match(resto) and len(resto.split()) >= 3 and not _ATIVIDADE.search(resto)
              and not _e_continuacao(resto))
    if m and (_termina_em_sufixo(resto.rstrip(". ")) or pessoa):
        return [nome[:m.end()].strip(), resto]
    return [nome]


def _arruma(nome: str) -> str:
    nome = re.sub(r"\s+", " ", nome).strip(" ;,").rstrip(".").rstrip()
    return nome + "." if _ABREVIATURA_NO_FIM.search(nome) else nome


def separar_partes(texto: str | None) -> list[str]:
    """Separa uma lista de partes ("A, B e C.") nos nomes de cada uma."""
    s = re.sub(r"\s+", " ", texto or "").strip().rstrip(".;, ")
    s = re.sub(r"((?:Ltda|LTDA|S\.A|Inc|Ltd)\.)[eE]\s", r"\1 e ", s)          # "Ltda.e Foo", sem o espaço
    for protegido in NOMES_PROTEGIDOS:
        s = re.sub(protegido, lambda m: m.group(0).replace(",", "\x01"), s, flags=re.I)
    pedacos = SEPARADOR.split(s)
    frags = [(pedacos[i].strip(), pedacos[i + 1] if i + 1 < len(pedacos) else "") for i in range(0, len(pedacos), 2)]
    frags = [(re.sub(r"^[oa]s?\s+(?=[A-ZÀ-Ý])", "", f), sep) for f, sep in frags if f]   # "X e o Fundo Y" → "Fundo Y"
    nomes: list[str] = []
    atual = separador = ""
    for frag, proximo in frags:
        if atual and _junta(atual, separador, frag):
            liga = separador if separador.strip() else " "
            atual += (", " if liga.strip() == "," else liga) + frag
        else:
            if atual:
                nomes.append(atual)
            atual = frag
        separador = proximo
    if atual:
        nomes.append(atual)
    soltos = [p for nome in nomes for p in _separa_coladas(nome)]
    return [_arruma(p).replace("\x01", ",") for p in soltos if p.strip(" .;,")]


# --------------------------------------------------------------------------- campos rotulados

_PLURAL = r"(?:\s?\((?:e?s|a?s|as|a)\)s?)?"          # "Requerente(s):", "Interessado(s):", "Advogado(a)s:"
_NAO_TERCEIRO = r"(?<!Terceiro )(?<!Terceiros )(?<!Terceira )(?<!Terceiras )"
ROTULOS = {
    # "Terceiro Interessado:" vem primeiro para não ser lido como o rótulo de partes "Interessado:".
    "terceiros": r"(?:Terceir[oa]s? Interessad[oa]s?%s)" % _PLURAL,
    # "Requererentes" é erro de digitação recorrente nos resumos de 2015.
    "partes": r"(?:Partes|Parte|Reque(?:re)?rentes?%s|%sInteressad[oa]s?%s|Representad[oa]s?%s)" % (_PLURAL, _NAO_TERCEIRO, _PLURAL, _PLURAL),
    "advogados": (r"(?:Advogad[oa]s?%s d[aeo]s? (?:Requerentes?|Partes|Interessad[oa]s?|Representad[oa]s?|Terceir[oa]s? Interessad[oa]s?)|"
                  r"Advogad[oa]\([oa]\)s?|Advogad[oa]s?\(as\)|Advogad[oa]\(s\)|Advogad[oa]s?/[oa]s?|Advogad[oa]s?|Advs?\.?|"
                  r"Representantes? legais?|Procurador(?:es|a|as)?)") % _PLURAL,
    "operacao": r"(?:Natureza d[ae] opera[çc][ãa]o|Tipo d[ea] opera[çc][ãa]o|Tipos? de ato|Natureza|Opera[çc][ãa]o)",
    "setor": (r"(?:(?:Setor(?:es)?|Segmentos?) econ[ôo]micos?(?: envolvidos?)?|Setor(?:es)?(?: envolvidos?)?|"
              r"Mercados? envolvidos?|Mercados? relevantes?)"),
}
_QUALQUER_ROTULO = r"(?:%s)\s*:" % "|".join(ROTULOS.values())
_LETRA_ANTES = r"(?<![A-Za-zÀ-ÿ])"
# Onde acaba o cabeçalho de partes e advogados e começa a decisão, nos despachos.
FIM_CABECALHO = (r"Decido|Decide-se|Diante|Com fulcro|Com fundamento|Nos termos|Tendo em vista|Considerando|Acolho|Determino|"
                 r"Integro as|Em atendimento|Pelos fundamentos|Publique-se|")
FIM_EDITAL = r"Publique-se|"


def campo(texto: str, chave: str, parada: str = "") -> str | None:
    """Conteúdo do campo rotulado ``chave`` ("Requerentes: ...") até o próximo rótulo, a ``parada`` ou o fim.
    O rótulo às vezes vem repetido ("Requerentes: Requerentes: A e B")."""
    m = re.search(r"%s(?:%s\s*:\s*)+(.*?)\s*(?=%s%s|%s$)" % (_LETRA_ANTES, ROTULOS[chave], _LETRA_ANTES, _QUALQUER_ROTULO, parada),
                  texto, re.I | re.S)
    return m.group(1).strip() if m else None


def _partes_sem_rotulo(texto: str) -> str | None:
    """Edital sem "Requerentes:": as partes são o que está entre o número do processo e o rótulo seguinte."""
    m = PROCESSO.search(texto)
    if not m:
        return None
    resto = texto[m.end():]
    seguinte = re.search(r"%s(?:%s)\s*:" % (_LETRA_ANTES, "|".join(ROTULOS[k] for k in ("advogados", "operacao", "setor"))),
                         resto, re.I)
    achado = re.sub(r"^[\s.\-–:;,]+", "", resto[:seguinte.start()] if seguinte else "")
    return re.sub(r"^(?:%s)(?![A-Za-zÀ-ÿ])\s*:?\s*" % ROTULOS["partes"], "", achado, flags=re.I).strip() or None


def campos_edital(texto: str, parada: str = FIM_EDITAL) -> tuple[str | None, str | None, str | None]:
    """(partes, operação, setor) do edital, tolerando as variações vistas de 2015 a 2026:
    rótulo de partes ausente, rótulo repetido e rótulo sem os dois pontos."""
    partes = campo(texto, "partes", parada)
    if partes:
        partes = re.sub(r"^(?:%s\s*:\s*)+" % ROTULOS["partes"], "", partes, flags=re.I).strip()
    operacao = campo(texto, "operacao", parada)
    if not operacao:                              # "Natureza da operação aquisição de controle."
        m = re.search(r"Natureza d[ae] opera[çc][ãa]o\s*[:\-–]?\s*(.*?)\s*(?=(?:Setor|Segmento)(?:es)? econ|%s$)" % parada,
                      texto, re.I | re.S)
        operacao = m.group(1).strip() if m else None
    setor = campo(texto, "setor", parada)
    if not setor:                                 # "Setor econômico envolvido Comércio varejista ..."
        m = re.search(r"(?:Setor(?:es)?|Segmentos?) econ[ôo]micos?(?: envolvidos?)?\s*[:\-–]?\s*(.*?)\s*(?=%s$)" % parada,
                      texto, re.I | re.S)
        setor = m.group(1).strip() if m else None
    return partes or _partes_sem_rotulo(texto), operacao, setor


# --------------------------------------------------------------------------- CNAE, operação e decisão

_CNAE_SUBCLASSE = re.compile(r"(?<!\d)(\d{2})\.?\s?(\d{2})\s?-\s?(\d)\s?[/-]\s?(\d{2})(?!\d)")
_CNAE_CLASSE = re.compile(r"(?<!\d)(\d{2})\.?(\d{2})\s?-\s?(\d)(?!\s?[/-]\s?\d)(?!\d)")
_HIFENS = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212"), "-")


def cnaes(texto: str | None) -> list[str]:
    """Códigos CNAE citados, no formato do CSV do CADE ("3511-5/01"; só a classe vira "3511-5")."""
    s = (texto or "").translate(_HIFENS)          # "35.11‐5/01" com hífen tipográfico
    subclasses = ["%s%s-%s/%s" % g for g in _CNAE_SUBCLASSE.findall(s)]
    classes = ["%s%s-%s" % g for g in _CNAE_CLASSE.findall(_CNAE_SUBCLASSE.sub(" ", s))]
    return list(dict.fromkeys(subclasses + classes))


# Categoria → expressão sobre o texto sem acento. A ordem é a de exibição: a primeira que casa é a principal.
TIPOS: dict[str, str] = {
    "joint_venture": r"joint?[\s-]?venture|\bjv\b|empresa comum|constituicao de (?:empresa|sociedade)",
    # "sem aquisição de controle" é o contrário: compra de participação minoritária.
    "aquisicao_controle": r"(?<!sem )aquisicao (?:de |do |indireta de |direta de |da totalidade do )?controle|aquisicao de 100|"
                          r"aquisicao da totalidade|aquisicao (?:de )?empresa|aquisicao de capital social|aquisicao societaria",
    "consolidacao_controle": r"consolidacao de controle",
    "aquisicao_participacao": r"aquisicao de (?:participac|quotas|cotas|acoes)|participacao (?:societaria|minoritaria|acionaria)|"
                              r"sem aquisicao de controle|subscricao",
    "aquisicao_ativos": r"aquisicao de (?:\w+ )?ativos?|aquisicao de (?:imovel|imoveis|direitos|carteira|estabelecimento|unidade|"
                        r"marca|planta)|cessao de (?:direitos|ativos)|trespasse|farm[\s-]?(?:in|out)|"
                        r"(?:arrendamento|transferencia|permuta) de (?:ativos?|planta|unidade)|arrendamento",
    "fusao": r"\bfusao\b|combinacao de negocios",
    "incorporacao": r"\bincorporacao\b",
    "contrato_associativo": r"contrato associativo|acordo associativo|(?:contrato|acordo) de associacao|alianca|consorcio|"
                            r"parceria|acordo de (?:cooperacao|codeshare)|contrato de (?:fornecimento|distribuicao|licenciamento)",
    "aquisicao_outros": r"\baquisicao\b",
}
# Tipos em que uma parte adquire algo de outra (nos demais não há adquirente a apontar).
TIPOS_DE_AQUISICAO = frozenset({"aquisicao_controle", "aquisicao_ativos", "aquisicao_participacao", "consolidacao_controle",
                                "aquisicao_outros"})


def tipo_operacao(texto: str | None) -> list[str]:
    """Natureza da operação, como escrita no edital ou no CSV → lista de categorias (``TIPOS``)."""
    t = _plano(texto).replace("aquisicoes", "aquisicao").replace("fusoes", "fusao")
    tipos = [nome for nome, regra in TIPOS.items() if re.search(regra, t)]
    if "aquisicao_outros" in tipos and len(tipos) > 1:      # "aquisição" genérica só vale sozinha
        tipos.remove("aquisicao_outros")
    return tipos or (["outros"] if t.strip() else [])


# Vocabulário único de decisão, em ordem de precedência quando um mesmo texto cita mais de um termo:
# a SG que impugna "com recomendação de reprovação" impugnou; quem reprova é o Tribunal.
DECISOES = ("impugnacao_tribunal", "aprovacao_com_restricoes", "reprovacao", "nao_conhecimento",
            "aprovacao_sem_restricoes", "arquivamento")
_CATEGORIAS: dict[str, str] = {
    "aprovacao_sem_restricoes": r"aprova(?:cao|r|do|da)?\b[^.;]{0,80}?sem restric",
    "aprovacao_com_restricoes": r"aprovacao (?:com restric|condicionada)|(?:celebracao|assinatura|homologacao) d[eo] "
                                r"(?:acc|acordo em controle)",
    "monitoramento_acc": r"cumprimento d[aeo]s? (?:requisitos|obrigac|clausula|acc|acordo)|descumprimento",
    # "Não conhecimento do recurso" e "impugnação apresentada por terceiro" são incidentes, não o desfecho do caso.
    "nao_conhecimento": r"nao conhec\w*\b(?! d[aeo]s? (?:recurso|pedido|impugnac|embargos|requerimento))",
    "impugnacao_tribunal": r"impugnacao (?:d[aeo] (?:presente )?(?:ato de concentracao|operacao) )?(?:ao|perante o) tribunal|"
                           r"(?:decido|decide-se|opino|opina-se) pela impugnacao|encaminhamento ao tribunal",
    "reprovacao": r"reprovacao|rejeicao|reprovar",
    "arquivamento": r"arquivamento|arquivad[oa] por|perda (?:de|do) objeto|desistencia",
    "complexidade": r"declar\w+ complex|complexo|dilacao de prazo",
    "emenda": r"emenda",
    "terceiro_interessado": r"terceir[oa]s? interessad",
    "rito_ordinario": r"rito ordinario|conversao (?:do|de) rito|nao enquadramento (?:do caso )?como procedimento sumario",
}


def categorias_decisao(texto: str | None) -> list[str]:
    """Tudo o que o texto de um despacho decide, inclusive atos de instrução (complexidade, emenda, terceiros)."""
    t = _plano(texto)
    return [nome for nome, regra in _CATEGORIAS.items() if re.search(regra, t)] or (["outros"] if t.strip() else [])


def decisao(texto: str | None) -> str | None:
    """Decisão de mérito em ``texto``, num só termo de ``DECISOES``; None se o texto não encerra o caso.

    Serve tanto para os rótulos do CSV ("Aprovação condicionada à celebração e ao
    cumprimento de ACC") quanto para o teor dos despachos ("Decido pela aprovação sem restrições").
    """
    achadas = categorias_decisao(texto)
    return next((d for d in DECISOES if d in achadas), None)


# --------------------------------------------------------------------------- documentos do SEI

_ASSINATURA = re.compile(r"assinado eletronicamente por\s*<b>(.*?)</b>\s*,\s*<b>(.*?)</b>\s*,\s*em\s*(\d{2}/\d{2}/\d{4})", re.S)
_ATO = re.compile(r"Ato de Concentra[çc][ãa]o\s*(?:Ordin[áa]rio|Sum[áa]rio)?\s*n[ºo°.]?\s*", re.I)
_CABECALHO_EDITAL = re.compile(r"Edital\s*(?:SG\s*)?n[ºo°.]?\s*([\d\.]+)(?:\s*/\s*\d{4})?\s*,?\s*de\s+"
                               r"(\d{1,2}\s*[ºo°]?\s+de\s+[A-Za-zçÇ]+\s+de\s+\d{4})", re.I)


def _linhas(trecho_html: str) -> list[str]:
    trecho_html = re.sub(r"<br\s*/?>", "\n", trecho_html)
    trecho_html = re.sub(r"</(?:p|div|tr|li|h\d|table)>", "\n", trecho_html)
    linhas = (re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x)).replace("\xa0", " ")).strip()
              for x in trecho_html.split("\n"))
    return [x for x in linhas if x]


def ler_documento(pagina: str) -> dict:
    """Página de um documento publicado no SEI → corpo do texto, data da última assinatura e processo de referência.

    O corpo vai do fim do timbre (linha do telefone ou do site) até "Publique-se"; o
    rodapé gerado pelo sistema traz o processo ("Referência: Processo nº ..."), que
    serve de conferência para o número digitado no texto.
    """
    principal = pagina.partition('<div unselectable="on"')[0]
    linhas = _linhas(principal)
    corte = 0
    for i, linha in enumerate(linhas[:12]):
        if linha.startswith("Telefone") or "www.cade.gov.br" in linha or "www.gov.br/cade" in linha:
            corte = i + 1
    corpo = []
    for linha in linhas[corte:]:
        if re.match(r"^Publique-se", linha, re.I):
            break
        corpo.append(linha)
    referencia = re.search(r"Refer[êe]ncia:\s*(?:</strong>)?\s*Processo\s*n[ºo°]\s*([\d\./\s-]+)", html.unescape(pagina))
    assinaturas = [data_br(data) for _, _, data in _ASSINATURA.findall(pagina)]
    return {"corpo": " ".join(corpo), "dt_assinatura": assinaturas[-1] if assinaturas else None,
            "referencia": (processos(referencia.group(1)) or [None])[0] if referencia else None}


def _processo_do_ato(corpo: str, referencia: str | None) -> str | None:
    """Processo do ato de concentração: o número que segue "Ato de Concentração nº", senão o primeiro
    válido do texto, senão o do rodapé."""
    ato = _ATO.search(corpo)
    depois = processos(corpo[ato.end():]) if ato else []
    return (depois or processos(corpo) or [referencia])[0]


def edital(doc: dict, linha: dict) -> dict | None:
    """Edital de publicidade de um ato de concentração → registro; None para os demais editais da série
    (processos seletivos, notificações de representados em processos de conduta)."""
    corpo = doc["corpo"]
    if not (re.search(r"atos? de concentra[çc][ãa]o", corpo, re.I) and re.search(
            r"publicidade|Natureza d[ae] opera[çc][ãa]o\s*:|Setor(?:es)? econ[ôo]micos?(?: envolvidos?)?\s*:", corpo, re.I)):
        return None
    cabecalho = _CABECALHO_EDITAL.search(corpo)
    partes, operacao, setor = campos_edital(corpo)
    return {
        "processo": _processo_do_ato(corpo, doc["referencia"]),
        "dt_edital": data_extenso(cabecalho.group(2)) if cabecalho else None,
        "retificacao": bool(re.search(r"retifica|onde se l[êe]", corpo, re.I)),
        "partes": separar_partes(partes),
        "operacao_txt": operacao.strip(" .") if operacao else None,
        "tipo_operacao": tipo_operacao(operacao),
        "setor_txt": setor.strip(" .") if setor else None,
        "cnaes": cnaes(setor or corpo),
        "fonte": "edital",
        **_publicacao(linha),
    }


def edital_do_indice(linha: dict) -> dict | None:
    """Registro mínimo de um edital cujo texto não está no cache, pelo resumo que a SG preencheu no
    índice até 2024 ("Edital referente ao Ato de Concentração nº ... Requerentes: A e B.")."""
    resumo = linha.get("resumo") or ""
    if not re.search(r"atos? de concentra[çc][ãa]o", resumo, re.I):
        return None
    processo = _processo_do_ato(resumo, None)
    if not processo:
        return None
    return {"processo": processo, "dt_edital": data_extenso(linha.get("trecho")), "retificacao": False,
            "partes": separar_partes(campo(resumo, "partes")), "operacao_txt": None, "tipo_operacao": [],
            "setor_txt": None, "cnaes": [], "fonte": "indice", **_publicacao(linha)}


def _teor(corpo: str) -> str:
    """O que o despacho decide: o texto depois do número do processo e do cabeçalho de partes e advogados.

    Sem esse corte, um "Terceiro Interessado:" do cabeçalho seria lido como decisão sobre terceiros.
    """
    ato = _ATO.search(corpo)
    numero = PROCESSO.search(corpo, ato.end() if ato else 0) or PROCESSO.search(corpo)
    teor = corpo[numero.end():] if numero else corpo
    for cabecalho in (campo(corpo, "advogados", FIM_CABECALHO), campo(corpo, "partes", FIM_CABECALHO)):
        if cabecalho and cabecalho in teor:
            return teor.split(cabecalho, 1)[1]
    return teor


def _vigente(teor: str) -> str:
    """Numa retificação ("onde se lê: X, leia-se: Y") vale só o Y. Sem tirar o X, o despacho que troca
    "aprovação sem restrições" por "não conhecimento" traria as duas decisões."""
    trechos = re.split(r"leia-se\s*:?", teor, flags=re.I)
    if len(trechos) == 1:
        return teor
    return " ".join(re.split(r"onde se l[êe]", trecho, flags=re.I)[0] for trecho in trechos[1:])


def despacho(doc: dict, linha: dict) -> dict | None:
    """Despacho da Superintendência-Geral em ato de concentração → registro; None se trata de outra coisa."""
    corpo = doc["corpo"]
    if not re.search(r"Ato de Concentra[çc][ãa]o", corpo, re.I):
        return None
    processo = _processo_do_ato(corpo, doc["referencia"])
    categorias = categorias_decisao(_vigente(_teor(corpo)))
    decidido = next((d for d in DECISOES if d in categorias), None)
    if decidido == "arquivamento" and "monitoramento_acc" in categorias:
        decidido = None                              # arquiva denúncia de descumprimento de ACC, não o caso
    return {
        "processo": processo,
        "dt_decisao": doc["dt_assinatura"],
        "categorias": categorias,
        "decisao": decidido,
        "retificacao": bool(re.search(r"onde se l[êe]|leia-se|retifica", corpo, re.I)),
        # A apuração de ato de concentração (APAC) investiga operação consumada sem notificação: é outro processo.
        "apac": bool(re.search(r"Apura[çc][ãa]o de Ato de Concentra", corpo[:500], re.I)),
        "ordinario": bool(re.search(r"Ato de Concentra[çc][ãa]o\s+Ordin[áa]rio", corpo, re.I)),
        **_publicacao(linha),
    }


def _publicacao(linha: dict) -> dict:
    return {"id": linha["id"], "dt_publicacao": dt.date.fromisoformat(linha["publicacao"]) if linha.get("publicacao") else None}


# --------------------------------------------------------------------------- papéis das partes
#
# O "Resumo da Operação" do CSV é escrito pelas requerentes ("aquisição, pela A, da totalidade
# das quotas da B, detidas pela C"). Cada menção a uma parte é classificada pelas palavras que
# a cercam; menções coordenadas ("A, B e C") herdam o papel da anterior.

_GENERICAS = frozenset(
    "s a sa ltda inc llc ltd limited corp corporation co company bv nv gmbh ag se spa srl sarl plc lp fundo de do da dos das e em "
    "the of participacoes investimentos investimento holding holdings grupo group brasil brazil recuperacao judicial banco "
    "companhia cia industria comercio servicos energia empreendimentos imobiliarios administracao gestao capital fund "
    "international internacional global sociedade associacao cooperativa empresa nova novo sao santa participacao produtos "
    "alimentos distribuidora construtora incorporadora transportes logistica tecnologia engenharia mineracao agricola "
    "agropecuaria hospital instituto fundacao consorcio central nacional comercial industrial geral gerais norte sul leste "
    "oeste america american first united general national partners management equity ventures solutions systems".split())
_ANTES_DO_NOME = r"(?:[ao]s?\s+)?(?:empresas?\s+|sociedades?\s+|grupo\s+|sr[a.]*\s+)?$"
_DE_VENDEDOR = re.compile(
    r"(?:(?:detid|controlad|pertencent|alienad|vendid|cedid|transferid|locad|arrendad|operad|explorad)\w*(?:\s+[\w-]+){0,3}?"
    r"\s+(?:pel[oa]s?|por|[aà]s?|aos?)|(?:titularidade|de propriedade)(?:\s+[\w-]+){0,2}?\s+d[aeo]s?)\s+" + _ANTES_DO_NOME)
_AGENTE = re.compile(r"(?:pel[oa]s?|por parte d[aeo]s?|por)\s+" + _ANTES_DO_NOME)
_DESTINO = re.compile(r"(?:para|[aà]|ao)\s+" + _ANTES_DO_NOME)
_COMPRA = re.compile(r"aquisi|adquir|compra|subscri|incorporac|consolidac|assunc")
_VENDA = re.compile(r"alienac|venda|cessao|transferencia|desinvestimento")
_VERBO_DE_COMPRA = re.compile(r"^\W{0,3}(?:\([^)]{0,60}\)\W{0,3})?(?:ira\s+|pretende\s+|devera\s+|passara a\s+|passa a\s+|vai\s+)?"
                              r"(?:adquir|compr|incorporar|subscrev|deter\b|assumir)")
_DE_ALVO = re.compile(
    r"(?:capital(?: social| votante| total)*|acoes(?: de emissao| representativas[\w\s%,]{0,60})?|quotas|cotas|"
    r"controle(?: societario| unitario| acionario| integral| total)?|participacao(?: societaria| acionaria| minoritaria)?"
    r"(?:[\w\s%,]{0,60})?|ativos|negocios?|operacoes|unidades?|lojas?|subsidiaria|empresa-alvo|empresa alvo)\s+"
    r"(?:d[aeo]s?|n[ao]s?|em)\s+(?:[ao]s?\s+)?(?:empresas?\s+|sociedades?\s+)?$")
_COORDENADA = re.compile(r"^(?:\s*\([^)]{0,80}\))?\s*(?:,|e|e\s+pel[oa]s?|e\s+d[aeo]s?|,\s*e|,\s*pel[oa]s?|,\s*d[aeo]s?)"
                         r"\s*(?:[ao]s?\s+)?$")


def _alinhado(texto: str | None) -> str:
    """Minúsculas sem acento, com um caractere de saída para cada caractere de entrada (as posições se mantêm)."""
    return "".join((unicodedata.normalize("NFD", c)[:1] or c).lower() for c in unicodedata.normalize("NFC", texto or ""))


def _apelidos(nome: str, fantasia: str | None) -> list[list[str]]:
    """Formas pelas quais o resumo pode citar a parte: razão social, nome fantasia e as primeiras palavras distintivas."""
    inteiro = [t for t in re.split(r"[^a-z0-9]+", _alinhado(nome)) if t]
    distintas = [t for t in inteiro if t not in _GENERICAS and len(t) > 2]
    apelidos = [inteiro, [t for t in re.split(r"[^a-z0-9]+", _alinhado(fantasia)) if t], distintas[:3], distintas[:2]]
    if distintas and len(distintas[0]) >= 5:
        apelidos.append(distintas[:1])
    return [a for a in apelidos if a and sum(map(len, a)) >= 3]


def _mencoes(partes: list[tuple[str, str | None]], texto: str) -> list[tuple[int, int, int]]:
    """(início, fim, índice da parte) de cada menção, ficando a mais longa quando duas se sobrepõem."""
    todas = []
    for i, (nome, fantasia) in enumerate(partes):
        for apelido in _apelidos(nome, fantasia):
            regra = r"(?<![a-z0-9])" + r"[^a-z0-9]+".join(map(re.escape, apelido)) + r"(?![a-z0-9])"
            todas += [(m.start(), m.end(), i) for m in re.finditer(regra, texto)]
    todas.sort(key=lambda x: (x[0], x[0] - x[1]))
    mantidas: list[tuple[int, int, int]] = []
    for mencao in todas:
        if not mantidas or mencao[0] >= mantidas[-1][1]:
            mantidas.append(mencao)
    return mantidas


def _papel(texto: str, inicio: int, fim: int, anterior: tuple | None) -> str | None:
    antes, depois, contexto = texto[max(0, inicio - 110): inicio], texto[fim: fim + 90], texto[max(0, inicio - 400): inicio]
    compras = [m.start() for m in _COMPRA.finditer(contexto)]
    vendas = [m.start() for m in _VENDA.finditer(contexto)]
    ultimo = "compra" if compras and (not vendas or compras[-1] > vendas[-1]) else "venda" if vendas else None
    coordenada = anterior is not None and _COORDENADA.search(texto[anterior[1]: inicio])
    if _DE_VENDEDOR.search(antes):
        return "vendedor"
    if coordenada and anterior[2]:                  # "detidas pelo Grupo A e pelo Grupo B": B herda o papel de A
        return anterior[2]
    if _AGENTE.search(antes) and ultimo:
        return "adquirente" if ultimo == "compra" else "vendedor"
    if _DESTINO.search(antes) and ultimo == "venda":
        return "adquirente"
    if _VERBO_DE_COMPRA.search(depois):
        return "adquirente"
    return "alvo" if _DE_ALVO.search(antes) else None


def papeis(partes: list[tuple[str, str | None]], resumo: str | None) -> dict[int, str]:
    """Índice da parte → "adquirente", "alvo" ou "vendedor", para as partes que o resumo permite classificar.

    ``partes`` são pares (razão social, nome fantasia). Vale a primeira menção classificável de cada parte.
    """
    texto = _alinhado(resumo)
    achados: dict[int, str] = {}
    anterior = None
    for inicio, fim, i in _mencoes(partes, texto):
        papel = _papel(texto, inicio, fim, anterior)
        if papel:
            achados.setdefault(i, papel)
        anterior = (inicio, fim, papel)
    return achados


# --------------------------------------------------------------------------- reparo de texto


def sem_interrogacao(texto: str | None) -> str | None:
    """Devolve travessões, aspas e apóstrofos que o CSV do CADE grava como "?".

    Só nos contextos em que um ponto de interrogação de verdade não aparece: isolado
    entre espaços (travessão), entre duas letras (apóstrofo de "d'água") e aos pares em
    volta de uma expressão curta (aspas). O que sobra fica como está.
    """
    if not texto or "?" not in texto:
        return texto
    s = re.sub(r"(?<=\s)\?(?=\s)", "–", texto)
    s = re.sub(r"(?<=[A-Za-zÀ-ÿ])\?(?=[A-Za-zÀ-ÿ])", "’", s)
    return re.sub(r"(?<![\w?])\?(?=\w)([^?\n]{0,80}?)(?<=[\w.)])\?(?![\w?])", r"“\1”", s)
