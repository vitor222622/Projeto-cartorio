"""Ferramentas de leitura: CPF/CNPJ, datas (inclusive por extenso), valores, percentuais e nomes."""
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation


def sem_acento(s: str) -> str:
    return unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode()


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", sem_acento(s).upper()).strip()


def norm_fixo(s: str) -> str:
    """Igual a norm(), mas SEM mudar o tamanho do texto (cada letra vira uma letra): assim as posições
    achadas no texto normalizado valem também no texto original (para recortar nomes com acento)."""
    out = []
    for c in s or "":
        if c.isspace():
            out.append(" ")
            continue
        b = unicodedata.normalize("NFD", c)[0]
        out.append(b.upper() if b.isascii() else ("O" if c in "º°" else "A" if c == "ª" else " "))
    return "".join(out)


def so_digitos(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


# ───────────── CPF / CNPJ ─────────────
def cpf_valido(v) -> bool:
    d = so_digitos(v)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        dv = (s * 10) % 11 % 10
        if dv != int(d[n]):
            return False
    return True


def cnpj_valido(v) -> bool:
    d = so_digitos(v)
    if len(d) != 14 or d == d[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, n in ((pesos1, 12), (pesos2, 13)):
        s = sum(int(d[i]) * pesos[i] for i in range(n))
        r = s % 11
        dv = 0 if r < 2 else 11 - r
        if dv != int(d[n]):
            return False
    return True


def tipo_documento(v):
    d = so_digitos(v)
    if len(d) == 11:
        return "CPF"
    if len(d) == 14:
        return "CNPJ"
    return None


def documento_valido(v) -> bool:
    t = tipo_documento(v)
    return (t == "CPF" and cpf_valido(v)) or (t == "CNPJ" and cnpj_valido(v))


def formatar_documento(v) -> str:
    d = so_digitos(v)
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return str(v or "")


RE_CPF = re.compile(r"(?<![\d./-])(\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11})(?![\d./-])")
RE_CNPJ = re.compile(r"(?<![\d./-])(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14})(?![\d./-])")


# ───────────── números por extenso (para datas e percentuais) ─────────────
_UNID = {
    "ZERO": 0, "UM": 1, "UMA": 1, "PRIMEIRO": 1, "DOIS": 2, "DUAS": 2, "TRES": 3, "QUATRO": 4, "CINCO": 5, "SEIS": 6,
    "SETE": 7, "OITO": 8, "NOVE": 9, "DEZ": 10, "ONZE": 11, "DOZE": 12, "TREZE": 13, "QUATORZE": 14, "CATORZE": 14,
    "QUINZE": 15, "DEZESSEIS": 16, "DEZASSEIS": 16, "DEZESSETE": 17, "DEZOITO": 18, "DEZENOVE": 19, "VINTE": 20,
    "TRINTA": 30, "QUARENTA": 40, "CINQUENTA": 50, "CINCOENTA": 50, "SESSENTA": 60, "SETENTA": 70, "OITENTA": 80,
    "NOVENTA": 90, "CEM": 100, "CENTO": 100, "DUZENTOS": 200, "TREZENTOS": 300, "QUATROCENTOS": 400, "QUINHENTOS": 500,
    "SEISCENTOS": 600, "SETECENTOS": 700, "OITOCENTOS": 800, "NOVECENTOS": 900,
}


def extenso_para_int(txt: str):
    """'dois mil e vinte e seis' -> 2026 ; 'dez' -> 10 ; devolve None se não entender."""
    palavras = [p for p in re.split(r"[\s\-]+", norm(txt)) if p and p != "E"]
    if not palavras:
        return None
    total, parcial = 0, 0
    for p in palavras:
        if p == "MIL":
            total += (parcial or 1) * 1000
            parcial = 0
        elif p in _UNID:
            parcial += _UNID[p]
        else:
            return None
    return total + parcial


MESES = {"JANEIRO": 1, "FEVEREIRO": 2, "MARCO": 3, "ABRIL": 4, "MAIO": 5, "JUNHO": 6, "JULHO": 7, "AGOSTO": 8,
         "SETEMBRO": 9, "OUTUBRO": 10, "NOVEMBRO": 11, "DEZEMBRO": 12}
_MES_RE = "|".join(MESES)
_PAL_NUM = "|".join(sorted(_UNID, key=len, reverse=True))
_NUM_EXT = rf"(?:{_PAL_NUM})(?:\s+(?:E\s+)?(?:{_PAL_NUM}))*"
_ANO_EXT = rf"(?:(?:DOIS|UM)\s+)?MIL(?:\s+(?:E\s+)?(?:{_PAL_NUM}))*"


def _data_ok(a, m, d):
    try:
        return date(a, m, d)
    except (ValueError, TypeError):
        return None


def achar_datas(texto: str):
    """Todas as datas do texto, na ordem em que aparecem: [(date, inicio, fim, trecho)].
    Entende: 10/03/2026 · 10 de março de 2026 · aos dez dias do mês de março do ano de dois mil e vinte e seis."""
    t = norm_fixo(texto)
    achadas = []
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", t):
        d = _data_ok(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if d:
            achadas.append((d, m.start(), m.end()))
    padrao_ext = re.compile(
        rf"\b(?:AOS?\s+)?(?P<dia>\d{{1,2}}|{_NUM_EXT})\s*(?:\(\s*\d{{1,2}}\s*\)\s*)?(?:DIAS?\s+)?(?:DO\s+MES\s+)?DE\s+(?P<mes>{_MES_RE})\s+"
        rf"(?:DO\s+ANO\s+)?(?:DE\s+)?(?P<ano>\d{{4}}|{_ANO_EXT})\b")
    for m in padrao_ext.finditer(t):
        dia_txt = m.group("dia").strip()
        dia_txt = re.sub(r"^(AOS?|NO|EM)\s+", "", dia_txt)
        dia = int(dia_txt) if dia_txt.isdigit() else extenso_para_int(dia_txt.split(" DIAS")[0])
        ano_txt = m.group("ano").strip()
        ano = int(ano_txt) if ano_txt.isdigit() else extenso_para_int(ano_txt)
        d = _data_ok(ano, MESES[m.group("mes")], dia) if dia and ano else None
        if d:
            achadas.append((d, m.start(), m.end()))
    achadas.sort(key=lambda x: x[1])
    # remove duplicadas sobrepostas (extenso seguido do número entre parênteses)
    final = []
    for d, i, f in achadas:
        if final and i < final[-1][2] + 40 and final[-1][0] == d:
            continue
        final.append((d, i, f))
    return [(d, i, f, t[max(0, i - 20): f + 20]) for d, i, f in final]


def data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def parse_data_br(s):
    m = re.match(r"^\s*(\d{2})/(\d{2})/(\d{4})\s*$", str(s or ""))
    return _data_ok(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


# ───────────── dinheiro e percentuais ─────────────
def parse_dinheiro(s):
    """'R$ 350.000,00' -> Decimal('350000.00')"""
    m = re.search(r"(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})|\d+(?:,\d{1,2})?)", str(s or ""))
    if not m:
        return None
    try:
        return Decimal(m.group(1).replace(".", "").replace(",", "."))
    except InvalidOperation:
        return None


def dinheiro_br(v) -> str:
    if v is None or v == "":
        return ""
    v = Decimal(str(v)).quantize(Decimal("0.01"))
    inteiro, dec = f"{v:.2f}".split(".")
    inteiro = f"{int(inteiro):,}".replace(",", ".")
    return f"R$ {inteiro},{dec}"


RE_DINHEIRO = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})")


def parse_percentual(s):
    """'50%' / '33,33 %' / 'cinquenta por cento' -> Decimal"""
    t = norm(s)
    m = re.search(r"(\d{1,3}(?:[.,]\d{1,4})?)\s*%", t)
    if m:
        return Decimal(m.group(1).replace(",", "."))
    m = re.search(r"([A-Z ]+?)\s+POR\s+CENTO", t)
    if m:
        n = extenso_para_int(m.group(1).split("(")[-1])
        return Decimal(n) if n is not None else None
    return None


# ───────────── nomes ─────────────
_PALAVRAS_NAO_NOME = {
    "CPF", "CNPJ", "RG", "MF", "SSP", "PR", "BRASILEIRO", "BRASILEIRA", "CASADO", "CASADA", "SOLTEIRO", "SOLTEIRA",
    "OUTORGANTE", "OUTORGANTES", "OUTORGADO", "OUTORGADA", "OUTORGADOS", "VENDEDOR", "VENDEDORA", "VENDEDORES",
    "COMPRADOR", "COMPRADORA", "COMPRADORES", "ADQUIRENTE", "ADQUIRENTES", "PERMUTANTE", "PERMUTANTES", "TRANSMITENTE",
    "ESCRITURA", "PUBLICA", "MATRICULA", "INSCRITO", "INSCRITA", "PORTADOR", "PORTADORA", "LTDA", "ME", "EPP", "SA", "S/A",
    "PRIMEIRO", "SEGUNDO", "PRIMEIRA", "SEGUNDA", "NO", "N", "SOB", "LIVRO", "FOLHA", "FLS", "TOLEDO",
}
_SUFIXO_PJ = r"(?:LTDA\.?|S/?A\.?|EIRELI|ME|EPP|SOCIEDADE ANONIMA)"


_ROTULOS_PARTE = ("COMPRADOR", "COMPRADORA", "COMPRADORES", "VENDEDOR", "VENDEDORA", "VENDEDORES", "OUTORGADOS",
                  "OUTORGADAS", "OUTORGANTES", "ADQUIRENTE", "ADQUIRENTES", "TRANSMITENTE", "TRANSMITENTES")


def _pedaco_de_rotulo(tok):
    """'PRADORES' (resto de 'COM-PRADORES' quebrado na linha) não é nome."""
    t = norm(tok).strip("-.,")
    return len(t) >= 6 and any(r.endswith(t) and r != t for r in _ROTULOS_PARTE)


def nome_antes(texto: str, pos: int, janela: int = 350):
    """Procura, de trás para frente a partir de pos, o último NOME EM MAIÚSCULAS (2+ palavras). Devolve (nome, inicio) ou (None, None)."""
    ini = max(0, pos - janela)
    trecho = texto[ini:pos]
    cands = list(re.finditer(
        rf"((?:[A-ZÀ-Ý][A-ZÀ-Ý'´`\-]+\.?)(?:\s+(?:(?:D[AEO]S?|E|&)(?=\s)|[A-ZÀ-Ý][A-ZÀ-Ý'´`\-]+\.?))+(?:\s+{_SUFIXO_PJ})?)", trecho))
    for m in reversed(cands):
        nome = m.group(1).strip(" ,.-")
        toks = nome.split()
        while toks and (norm(toks[0]) in _PALAVRAS_NAO_NOME or norm(toks[0]) in ("DA", "DE", "DO", "DAS", "DOS", "E", "&")
                        or _pedaco_de_rotulo(toks[0])):
            toks = toks[1:]   # tira rótulos grudados antes do nome ("OUTORGANTE VENDEDORA HBS ...")
        nome = " ".join(toks)
        palavras = [p for p in norm(nome).split() if p not in ("DA", "DE", "DO", "DAS", "DOS", "E", "&")]
        uteis = [p for p in palavras if p not in _PALAVRAS_NAO_NOME]
        if len(uteis) >= 2 and len(uteis) >= len(palavras) - 1:
            # corta palavras de qualificação grudadas no fim
            while nome and norm(nome.split()[-1]) in _PALAVRAS_NAO_NOME and not re.search(_SUFIXO_PJ + r"$", norm(nome)):
                nome = " ".join(nome.split()[:-1])
            return re.sub(r"\s+", " ", nome), ini + m.start()
    return None, None


def nomes_iguais(a, b) -> bool:
    na = [p for p in norm(a).split() if p not in ("DA", "DE", "DO", "DAS", "DOS", "E")]
    nb = [p for p in norm(b).split() if p not in ("DA", "DE", "DO", "DAS", "DOS", "E")]
    return bool(na) and na == nb
