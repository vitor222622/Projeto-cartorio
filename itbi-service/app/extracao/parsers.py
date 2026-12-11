"""Leitura estruturada da ESCRITURA e da MATRÍCULA.

Cada informação sai com: valor, documento de origem, página, trecho e confiança (0 a 1).
Nada aqui é "verdade": tudo passa pela conferência humana antes de ir para o portal.
Regras de cuidado (guia, seção 4):
  - não deduzir 50% pelo estado civil; percentual só com base no texto (ou fica em branco);
  - distinguir vendedor, comprador, cônjuge e representante/procurador;
  - preservar zeros à esquerda e números como estão no documento.
"""
import re
from decimal import Decimal

from .util import (RE_DINHEIRO, achar_datas, data_br, documento_valido, formatar_documento, nome_antes,
                   nomes_iguais, norm_fixo, parse_dinheiro, so_digitos, tipo_documento)

LIMIAR_CONFIANCA = 0.8   # abaixo disso o campo aparece destacado na conferência


# ───────────── texto com mapa de páginas ─────────────
class Texto:
    def __init__(self, paginas, fonte):
        self.fonte = fonte
        partes, self.inicios = [], []
        pos = 0
        for p in paginas:
            # junta palavras quebradas no fim da linha ("COM-\nPRADORES" -> "COMPRADORES")
            texto = re.sub(r"([A-Za-zÀ-ÿ])-[ \t]*\n[ \t]*([A-Za-zÀ-ÿ])", r"\1\2", p["texto"])
            self.inicios.append((pos, p["numero"]))
            partes.append(texto + "\n\n")
            pos += len(texto) + 2
        self.T = "".join(partes)          # original (com acentos)
        self.N = norm_fixo(self.T)        # maiúsculas sem acento, MESMO tamanho
        self.ocr = any(p.get("ocr") for p in paginas)

    def pagina(self, pos):
        n = 1
        for ini, num in self.inicios:
            if ini <= pos:
                n = num
        return n

    def trecho(self, ini, fim, folga=60):
        t = self.T[max(0, ini - folga): min(len(self.T), fim + folga)]
        return re.sub(r"\s+", " ", t).strip()

    def campo(self, valor, ini=None, fim=None, conf=0.9, obs=None):
        c = {"valor": valor, "fonte": self.fonte, "confianca": round(conf * (0.85 if self.ocr else 1), 2)}
        if ini is not None:
            c["pagina"] = self.pagina(ini)
            c["trecho"] = self.trecho(ini, fim if fim is not None else ini)
        if obs:
            c["obs"] = obs
        return c


def vazio(obs, fonte="escritura"):
    return {"valor": None, "fonte": fonte, "confianca": 0.0, "obs": obs}


# ───────────── pessoas (nome + CPF/CNPJ) ─────────────
RE_DOC_ROTULO = re.compile(
    r"(C\.?\s?P\.?\s?F\.?(?:\s*/\s*M\.?\s?F\.?)?|C\.?\s?N\.?\s?P\.?\s?J\.?(?:\s*/\s*M\.?\s?F\.?)?)[^0-9]{0,40}?"
    r"(\d{3}\.?\d{3}\.?\d{3}-?\d{2}|\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})")
RE_ANUENTE = re.compile(r"ANUENCIA|ANUENTE|CONSENTIMENTO|INTERVENIENTE|COM\s+A\s+CONCORDANCIA")
RE_PLURAL_REPR = re.compile(r"(?:SEUS|SUAS)\s+(?:ADMINISTRADOR|SOCI|DIRETOR|PROCURADOR|REPRESENTANTE)")
RE_REPRESENTANTE = re.compile(r"REPRESENTAD[OA]|PROCURADOR|NA PESSOA DE|POR SEU (?:SOCIO|ADMINISTRADOR|DIRETOR)|SOCI[OA][ -]ADMINISTRADOR|ASSISTID[OA]")


UFS = {"AC": "ACRE", "AL": "ALAGOAS", "AP": "AMAPA", "AM": "AMAZONAS", "BA": "BAHIA", "CE": "CEARA", "DF": "DISTRITO FEDERAL",
       "ES": "ESPIRITO SANTO", "GO": "GOIAS", "MA": "MARANHAO", "MT": "MATO GROSSO", "MS": "MATO GROSSO DO SUL", "MG": "MINAS GERAIS",
       "PA": "PARA", "PB": "PARAIBA", "PR": "PARANA", "PE": "PERNAMBUCO", "PI": "PIAUI", "RJ": "RIO DE JANEIRO", "RN": "RIO GRANDE DO NORTE",
       "RS": "RIO GRANDE DO SUL", "RO": "RONDONIA", "RR": "RORAIMA", "SC": "SANTA CATARINA", "SP": "SAO PAULO", "SE": "SERGIPE", "TO": "TOCANTINS"}
_RE_RES = re.compile(r"(?:RESIDENTES?|DOMICILIAD[OA]S?|COM\s+SEDE|ESTABELECID[OA])\b[^;]{0,80}?\b(?:NA|NO|A|EM|AO|SITO|SITUAD[OA])\s+"
                     r"((?:RUA|R\.|AVENIDA|AV\.?|TRAVESSA|RODOVIA|ESTRADA|ALAMEDA|PRACA|LINHA|VIA|SERVIDAO|CHACARA|SITIO|LOCALIDADE|COMUNIDADE|DISTRITO)\s[^,;]{2,90}?)\s*(?:,|;|$)\s*"
                     r"(?:(?:N\s*[O°º.]*\s*:?\s*)?(\d[\d.]*\s?[A-Z]?\b|S\s*/\s*N)\b)?")
_RE_COMPL = re.compile(r"\s*[-,]?\s*((?:APARTAMENTO|APTO?\.?|AP\.|CASA|SALA|BLOCO|BL\.|LOTE|FUNDOS|SOBRADO|TERREO|ANDAR|CONJUNTO|CJ\.)[^,;]{0,60})")
_RE_BAIRRO = re.compile(r"\b(?:BAIRRO\s+|(?=JARDIM\s|JD\.?\s|VILA\s|PARQUE\s|CONJUNTO\s|LOTEAMENTO\s|RESIDENCIAL\s|CENTRO\b|DISTRITO\s|ZONA\s))([^,;]{2,60})")
_RE_CIDADE = re.compile(r"\b(?:NESTA\s+CIDADE\s+(?:E\s+COMARCA\s+)?DE|NA\s+CIDADE\s+DE|NO\s+MUNICIPIO\s+DE|MUNICIPIO\s+DE|CIDADE\s+DE)\s+([A-Z][A-Z\s']{2,40}?)\s*(?:[-/,(]|\bESTADO\b)\s*(?:ESTADO\s+D[OAE]\s+)?([A-Z]{2}\b|[A-Z][A-Z ]{3,25})")
_RE_CIDADE_EM = re.compile(r"\bEM\s+([A-Z][A-Z\s']{2,40}?)\s*[-/]\s*([A-Z]{2})\b")
_RE_CEP = re.compile(r"CEP\s*(?:N\s*[O°º.]*)?\s*:?\s*(\d{2}\.?\d{3}\s*-?\s*\d{3})")
_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+", re.I)
_RE_FONE = re.compile(r"(?:TELEFONE|FONE|CELULAR|TEL\.?)\s*:?\s*(\(?\d{2}\)?\s*9?\s?\d{4}\s*-?\s*\d{4})")


def endereco_parte(tx: Texto, ini, fim):
    """Endereço de residência/sede escrito na qualificação da parte (para cadastrar o comprador no portal se ele não existir lá)."""
    N, T = tx.N, tx.T
    m = _RE_RES.search(N, ini, min(len(N), fim))
    if not m:
        return {}
    limpa = lambda a, b: re.sub(r"\s+", " ", T[a:b]).strip(" ,.-")
    tem_num = m.group(2) is not None and not re.match(r"S", N[m.start(2):m.end(2)])
    e = {"logradouro": limpa(*m.span(1)), "numero": re.sub(r"\s", "", T[m.start(2):m.end(2)]).replace(".", "") if tem_num else "S/N",
         "complemento": "", "bairro": "", "cep": "", "cidade": "", "uf": "", "telefone": "", "email": ""}
    pos = m.end()
    mc = _RE_COMPL.match(N, pos)
    if mc:
        e["complemento"] = limpa(*mc.span(1))
        pos = mc.end()
    cauda = min(len(N), pos + 260)
    mb = _RE_BAIRRO.search(N, pos, cauda)
    if mb:
        e["bairro"] = limpa(mb.start(), mb.end(1)) if not N[mb.start():mb.start() + 6] == "BAIRRO" else limpa(*mb.span(1))
    mcid = _RE_CIDADE.search(N, pos, cauda) or _RE_CIDADE_EM.search(N, pos, cauda)
    if mcid:
        e["cidade"] = limpa(*mcid.span(1))
        u = N[mcid.start(2):mcid.end(2)].strip()
        e["uf"] = u if u in UFS else next((k for k, v in sorted(UFS.items(), key=lambda kv: -len(kv[1])) if u == v or u.startswith(v + " ")), "")
    mcep = _RE_CEP.search(N, m.start(), min(len(N), pos + 320))
    if mcep:
        d = so_digitos(mcep.group(1))
        e["cep"] = d[:5] + "-" + d[5:] if len(d) == 8 else ""
    regiao_t = T[m.start():min(len(T), pos + 320)]
    me = _RE_EMAIL.search(T, ini, min(len(T), fim))
    if me:
        e["email"] = me.group(0).rstrip(".").lower()
    mf = _RE_FONE.search(N, ini, min(len(N), fim))
    if mf:
        e["telefone"] = mf.group(1)
    e["_pagina"] = tx.pagina(m.start())
    e["_trecho"] = re.sub(r"\s+", " ", regiao_t[:220])
    return e


def pessoas_no_trecho(tx: Texto, ini, fim, papel):
    """Cada CPF/CNPJ rotulado no trecho vira uma pessoa; o nome é o último NOME EM MAIÚSCULAS antes dele."""
    out, limite, fim_parte, ultimo_papel = [], ini, ini, None
    for m in RE_DOC_ROTULO.finditer(tx.N, ini, fim):
        doc = so_digitos(m.group(2))
        nome, pos_nome = nome_antes(tx.T[:m.start()], m.start(), janela=max(120, min(700, m.start() - limite)))
        p0 = pos_nome if pos_nome is not None else m.start()
        antes = tx.N[max(limite, p0 - 160):p0]
        desde_parte = tx.N[fim_parte:p0]
        if RE_ANUENTE.search(antes):
            p_papel = "anuente"            # cônjuge/companheiro(a) que só concorda: NÃO é comprador
        elif RE_REPRESENTANTE.search(antes):
            p_papel = "representante"
        elif ultimo_papel == "representante" and RE_REPRESENTANTE.search(desde_parte) and RE_PLURAL_REPR.search(desde_parte):
            p_papel = "representante"      # "representada por seus administradores: FULANO ...; e, BELTRANO ..."
        else:
            p_papel = papel
        ultimo_papel = p_papel
        valido = documento_valido(doc)
        conf = 0.9 if (nome and valido) else 0.6 if (nome or valido) else 0.3
        out.append({
            "nome": nome or "", "documento": formatar_documento(doc), "tipo": "PJ" if tipo_documento(doc) == "CNPJ" else "PF",
            "documento_valido": valido, "papel": p_papel, "fonte": tx.fonte, "pagina": tx.pagina(m.start()),
            "trecho": tx.trecho(pos_nome if pos_nome is not None else m.start(), m.end(), 30),
            "confianca": round(conf * (0.85 if tx.ocr else 1), 2), "_pos": m.start(), "_fim": m.end(),
        })
        limite = m.end()
        if p_papel == papel:
            fim_parte = m.end()
    # endereço: da pessoa até a próxima pessoa da MESMA parte (o cônjuge anuente costuma vir antes do "residentes e domiciliados")
    for k, p in enumerate(out):
        prox = next((q["_pos"] for q in out[k + 1:] if q["papel"] == p["papel"]), fim)
        p["endereco"] = endereco_parte(tx, p["_fim"], max(prox, min(fim, p["_fim"] + 900)) if prox == fim else prox)
    # mesma pessoa citada duas vezes no mesmo trecho
    vistos, unicos = set(), []
    for p in out:
        k = so_digitos(p["documento"])
        if k in vistos:
            continue
        vistos.add(k)
        unicos.append(p)
    return unicos


# ───────────── seções da escritura ─────────────
R_VEND = r"OUTORGANTES?\s*(?:E\s*RECIPROCAMENTE\s*OUTORGAD[OA]S?\s*)?(?:VENDEDOR(?:A|ES|AS)?|TRANSMITENTES?|ALIENANTES?)|\bVENDEDOR(?:A|ES|AS)?\s*:"
R_COMP = r"OUTORGAD[OA]S?\s*(?:COMPRADOR(?:A|ES|AS)?|ADQUIRENTES?)|\bCOMPRADOR(?:A|ES|AS)?\s*:|\bADQUIRENTES?\s*:"
R_PERM1 = r"PRIMEIR[OA]S?\s*(?:OUTORGANTES?\s*)?PERMUTANTES?|PERMUTANTES?\s*(?:DE\s*UM\s*LADO|A)\b"
R_PERM2 = r"SEGUND[OA]S?\s*(?:OUTORGANTES?\s*)?PERMUTANTES?|PERMUTANTES?\s*(?:DE\s*OUTRO\s*LADO|B)\b"
R_FIM_QUALIF = (r"\b\d{1,2}\s*-\s*(?:DA|DO|DAS|DOS|CAPACIDADE|CERTID|DECLARA)\b|CAPACIDADE\s+DAS\s+PARTES|\bOBJETO\b|\bDO\s+IMOVEL\b|\bIMOVEL\s*:|PELO\s+PRESENTE|DISSERAM|DISSE\s+(?:O|A)|CLAUSULA|E\s+PERANTE\s+MIM|"
                r"\bOS\s+PRESENTES\b|RECONHECIDOS?\s+COMO|\bE\s+ASSIM\b|POR\s+ELES?\s+(?:FOI|ME)\s+DITO")


def _secao(N, padrao, inicio=0, outros=()):
    m = re.search(padrao, N[inicio:])
    if not m:
        return None
    ini = inicio + m.end()
    fins = [len(N)]
    for p in list(outros) + [R_FIM_QUALIF]:
        m2 = re.search(p, N[ini:])
        if m2:
            fins.append(ini + m2.start())
    return ini, min(fins)


def _tipo_operacao(tx: Texto):
    cab = tx.N[:3500]
    m = re.search(r"ESCRITURA\s+PUBLICA\s+DE\s+([A-Z ,]{5,120})", cab)
    titulo = m.group(1) if m else cab[:400]
    ini = (m.start() if m else 0)
    if re.search(r"INVENTARIO|PARTILHA|DOACAO|DIVORCIO", titulo):
        return tx.campo("fora_do_escopo", ini, ini + 80, 0.9, "Inventário, partilha e doação não fazem parte desta versão.")
    if "PERMUTA" in titulo:
        return tx.campo("permuta", ini, ini + 80, 0.95)
    if re.search(r"COMPRA\s+E\s+VENDA", titulo):
        return tx.campo("compra_venda", ini, ini + 80, 0.95)
    if "PERMUTA" in cab:
        return tx.campo("permuta", cab.find("PERMUTA"), cab.find("PERMUTA") + 40, 0.6)
    if re.search(r"COMPRA\s+E\s+VENDA", cab):
        i = re.search(r"COMPRA\s+E\s+VENDA", cab).start()
        return tx.campo("compra_venda", i, i + 40, 0.6)
    return vazio("Não identifiquei se é compra e venda ou permuta.")


def _data_inicio(tx: Texto):
    """Guia: usar a data que aparece no COMEÇO da escritura (não a data de hoje)."""
    datas = achar_datas(tx.T[:2500])
    if not datas:
        return vazio("Não achei a data no começo da escritura — informe manualmente.")
    d, i, f, _ = datas[0]
    conf = 0.9 if re.search(r"\bAOS?\b|\bEM\b|\bNO\s+DIA\b", tx.N[max(0, i - 25):i + 6]) else 0.75
    return tx.campo(data_br(d), i, f, conf, "Data do início da escritura. Confirme se é a data que o portal pede em 'Data da transação'.")


def _valor(tx: Texto):
    melhores = []
    for m in re.finditer(r"PRECO|VALOR\s+(?:DE|TOTAL|DA\s+(?:VENDA|TRANSACAO|PERMUTA))|PELA\s+QUANTIA|IMPORTANCIA", tx.N):
        janela = tx.N[m.start(): m.start() + 260]
        md = RE_DINHEIRO.search(janela)
        if not md:
            continue
        contexto = tx.N[max(0, m.start() - 60): m.start() + 40]
        if re.search(r"VENAL|AVALIA|IPTU|ITBI|EMOLUMENTO|CUSTAS|FUNREJUS|SELO", contexto + janela[:md.start()]):
            continue
        peso = 3 if re.search(r"CERTO\s+E\s+AJUSTADO|TOTAL", janela[:md.start() + 5]) else 2 if "PRECO" in janela[:10] else 1
        ini = m.start() + md.start()
        melhores.append((peso, -ini, ini, ini + len(md.group(0)), md.group(1)))
    if not melhores:
        return vazio("Não achei o preço/valor da transação.")
    melhores.sort(reverse=True)
    _, _, ini, fim, txt = melhores[0]
    return tx.campo(str(parse_dinheiro(txt)), ini, fim, 0.85 if melhores[0][0] >= 2 else 0.65)


def _valor_referencia(tx: Texto, palavra):
    m = re.search(palavra + r"[^R]{0,120}R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})", tx.N)
    if not m:
        return None
    return tx.campo(str(parse_dinheiro(m.group(1))), m.start(), m.end(), 0.8)


def _fracao(tx: Texto):
    m = re.search(r"(?:PARTE|FRACAO|QUOTA|COTA)\s+IDEAL\s+(?:DE\s+|CORRESPONDENTE\s+A\s+|EQUIVALENTE\s+A\s+)?(\d{1,3}(?:[.,]\d{1,4})?)\s*%", tx.N)
    if m:
        return tx.campo(str(Decimal(m.group(1).replace(",", "."))), m.start(), m.end(), 0.8,
                        "Fração do imóvel que está sendo transmitida. A soma dos percentuais dos compradores é comparada com ela.")
    m = re.search(r"\bMETADE\s+IDEAL\b|\b50\s*%\s+DO\s+IMOVEL", tx.N)
    if m:
        return tx.campo("50", m.start(), m.end(), 0.7)
    m = re.search(r"TOTALIDADE\s+DO\s+(?:REFERIDO\s+)?IMOVEL|IMOVEL\s+(?:TODO|INTEIRO)|LIVRE\s+E\s+DESEMBARACAD", tx.N)
    if m:
        return tx.campo("100", m.start(), m.end(), 0.75)
    return {"valor": "100", "fonte": "padrao", "confianca": 0.5,
            "obs": "Não achei fração no texto; considerei o imóvel inteiro (100%). Confira se não é venda parcial."}


def _lote_quadra(tx: Texto):
    ml = re.search(r"LOTE\s+(?:URBANO\s+|DE\s+TERRAS?\s+)?(?:N\s*[O.]?\s*)?(\d+[A-Z\-]*)", tx.N)
    if not ml:
        return None
    mq = re.search(r"QUADRA\s+(?:N\s*[O.]?\s*)?(\w+)", tx.N[ml.end(): ml.end() + 400])
    mlo = re.search(r"(LOTEAMENTO|JARDIM|VILA|CONJUNTO)\s+([A-Z ]{3,60}?)(?=[,.;]|\s+LOCALIZAD|\s+SITUAD)", tx.N[ml.end(): ml.end() + 600])
    partes = [f"Lote {ml.group(1)}"] + ([f"Quadra {mq.group(1)}"] if mq else []) + ([f"{mlo.group(1).title()} {mlo.group(2).strip().title()}"] if mlo else [])
    return tx.campo(", ".join(partes), ml.start(), ml.end() + 200, 0.6, "Imóvel sem rua/número: descrição por lote e quadra.")


def _imovel(tx: Texto):
    im = {}
    mats = []
    for m in re.finditer(r"MATRICULA\s*(?:SOB\s*)?(?:N\s*[O.]?\s*|NUMERO\s*|NO\s*)?(\d{1,3}(?:\.\d{3})+|\d{2,7})\b", tx.N):
        perto = tx.N[max(0, m.start() - 120): m.end() + 120]
        if re.search(r"REGISTRO\s+CIVIL|CASAMENTO|NASCIMENTO|OBITO|ASSENTO|DIVORCIO", perto) or re.match(r"\s+\d{2}\s+\d{2}", tx.N[m.end():m.end() + 8]):
            continue   # matrícula do registro civil (certidão de casamento etc.), não do imóvel
        mats.append((m.group(1), m.start(), m.end()))
    mats.sort(key=lambda x: 0 if re.search(r"REGISTRO\s+DE\s+IMOVEIS|OFICIO", tx.N[x[2]: x[2] + 120]) else 1)
    im["matricula"] = tx.campo(mats[0][0], mats[0][1], mats[0][2], 0.85) if mats else vazio("Matrícula não encontrada na escritura.")
    insc = [(m.group(1), m.start(), m.end()) for m in re.finditer(
        r"(?:INSCRICAO|CADASTRO|INDICACAO)\s+(?:IMOBILIARIA|MUNICIPAL|CADASTRAL|FISCAL|NO\s+CADASTRO)[^0-9]{0,40}?(\d[\d.\-/]*\d|\d)", tx.N)]
    im["inscricao"] = tx.campo(insc[0][0], insc[0][1], insc[0][2], 0.85) if insc else vazio("Inscrição municipal não encontrada — é ela que o portal pesquisa.")
    re_end = r"((?:RUA|AVENIDA|AV\.|ALAMEDA|TRAVESSA|ESTRADA|RODOVIA|LINHA)\s+[^,]{3,80}?,?\s*(?:N\s*[O.]?\s*)?\d{1,6})"
    me = None
    for ancora in (r"SITUAD[OA]", r"DO\s+IMOVEL|IMOVEL\s*:|IMOVEL\s+URBANO|IMOVEL\s+RURAL", r"PROPRIETARI"):
        for ma_ in re.finditer(ancora, tx.N):
            me = re.compile(re_end).search(tx.N, ma_.start(), ma_.start() + 400)
            if me:
                break
        if me:
            break
    if me:
        im["endereco"] = tx.campo(re.sub(r"\s+", " ", tx.T[me.start(1):me.end(1)]).strip(), me.start(), me.end(), 0.6)
    else:
        im["endereco"] = _lote_quadra(tx) or vazio("Endereço não encontrado.")
    urb = re.search(r"(?:LOTE|IMOVEL|TERRENO|APARTAMENTO|UNIDADE)\s+(?:DE\s+TERRAS?\s+)?URBAN[OA]|PERIMETRO\s+URBANO|\bAPARTAMENTO\b", tx.N)
    rur = re.search(r"IMOVEL\s+RURAL|PROPRIEDADE\s+RURAL|\bINCRA\b|\bCCIR\b|\bNIRF\b|\bHECTARES?\b|\bGLEBA\b", tx.N)
    if rur and not urb:
        im["cadastro"] = tx.campo("Imóvel rural", rur.start(), rur.end(), 0.7, "Opção do campo 'Cadastro do imóvel' no portal.")
    else:
        im["cadastro"] = tx.campo("Imóvel urbano", urb.start() if urb else None, urb.end() if urb else None, 0.9 if urb and not rur else 0.6,
                                  "Opção do campo 'Cadastro do imóvel' no portal.")
    ma = re.search(r"AREA\s+(?:TOTAL\s+)?(?:DE\s+)?(\d{1,3}(?:\.\d{3})*(?:,\d{1,4})?)\s*(M2|M²|METROS\s+QUADRADOS|HA|HECTARES)", tx.N)
    if ma:
        im["area"] = tx.campo(ma.group(1) + " " + ma.group(2).replace("METROS QUADRADOS", "m²"), ma.start(), ma.end(), 0.75)
    im["_todas_matriculas"] = [x[0] for x in mats]
    im["_todas_inscricoes"] = [x[0] for x in insc]
    return im


def _percentuais(tx: Texto, compradores, sec):
    """Percentual de cada comprador SÓ quando o texto disser. Nunca pelo estado civil."""
    obs = []
    ini_s, fim_s = sec if sec else (0, len(tx.N))
    # 1) percentual escrito logo depois da qualificação de cada comprador
    for i, c in enumerate(compradores):
        fim = compradores[i + 1]["_pos"] if i + 1 < len(compradores) else min(len(tx.N), c["_fim"] + 500)
        janela = tx.N[c["_fim"]: fim]
        for outro in compradores:          # não "invade" o trecho que fala de outro comprador
            if outro is c or not outro["nome"]:
                continue
            po = [x for x in norm_fixo(outro["nome"]).split() if len(x) > 2]
            mo = re.search(re.escape(po[0]) + r"(?:\s+[A-Z]+){0,5}?\s+" + re.escape(po[-1]), janela) if len(po) >= 2 else None
            if mo:
                janela = janela[:mo.start()]
        corte = re.search(r"\bDO\s+IMOVEL\b|\bIMOVEL\s*:|\bOBJETO\b|PELO\s+PRESENTE|PELO\s+PRECO", janela)
        if corte:
            janela = janela[:corte.start()]
        clausula = re.split(r"(?<!\d)[.;](?!\d)", janela, maxsplit=1)[0]
        m = re.search(r"(?:PROPORCAO|FRACAO|PERCENTUAL|PERCENTAGEM|PARTE\s+IDEAL|QUOTA|COTA|CORRESPONDENTE)\D{0,25}?(\d{1,3}(?:[.,]\d{1,4})?)\s*%", janela) \
            or re.search(r"\(?\s*(\d{1,3}(?:[.,]\d{1,4})?)\s*%\s*\)?", clausula)
        if m and re.search(r"^\s*(?:\([^)]{0,40}\)\s*)?PARA\s+CADA", janela[m.end():m.end() + 60]):
            m = None   # é o "X% para cada um" (tratado no passo 3)
        if m:
            c["percentual"] = str(Decimal(m.group(1).replace(",", ".")))
            c["origem_percentual"] = {"pagina": tx.pagina(c["_fim"] + m.start()), "trecho": tx.trecho(c["_fim"] + m.start(), c["_fim"] + m.end(), 50), "confianca": 0.85}
    # 2) percentual citado junto do nome em outra parte (ex.: "cabendo a JOÃO 70% e a MARIA 30%")
    for c in compradores:
        if c.get("percentual") or not c["nome"]:
            continue
        partes = [p for p in norm_fixo(c["nome"]).split() if len(p) > 2]
        if len(partes) < 2:
            continue
        alvo = re.escape(partes[0]) + r"(?:\s+[A-Z]+){0,5}?\s+" + re.escape(partes[-1])
        for m in re.finditer(alvo, tx.N):
            if ini_s <= m.start() < fim_s and m.start() <= c["_pos"] <= m.end() + 700:
                continue   # é a própria qualificação
            mp = re.search(r"^\D{0,60}?(\d{1,3}(?:[.,]\d{1,4})?)\s*%", tx.N[m.end(): m.end() + 120])
            if mp:
                c["percentual"] = str(Decimal(mp.group(1).replace(",", ".")))
                c["origem_percentual"] = {"pagina": tx.pagina(m.start()), "trecho": tx.trecho(m.start(), m.end() + mp.end(), 30), "confianca": 0.8}
                break
    faltam = [c for c in compradores if not c.get("percentual")]
    # 3) "em partes iguais" / "na proporção de X% para cada um"
    if faltam and len(compradores) > 1:
        m = re.search(r"EM\s+PARTES\s+IGUAIS|(?:NA\s+PROPORCAO\s+DE\s+)?(\d{1,3}(?:[.,]\d{1,4})?)\s*%\s*(?:\([^)]{0,40}\)\s*)?PARA\s+CADA(?:\s+UM)?|METADE\s+PARA\s+CADA|EM\s+COMUM\s+E\s+(?:EM\s+)?PARTES\s+IGUAIS|NA\s+PROPORCAO\s+DE\s+(?:1/2|METADE)", tx.N)
        if m:
            if m.group(1):
                cada = Decimal(m.group(1).replace(",", "."))
            else:
                cada = None   # divide a fração transmitida igualmente (calculado nas regras)
            for c in faltam:
                c["percentual"] = str(cada) if cada is not None else "IGUAL"
                c["origem_percentual"] = {"pagina": tx.pagina(m.start()), "trecho": tx.trecho(m.start(), m.end(), 60), "confianca": 0.8}
            obs.append("A escritura diz que a aquisição é em partes iguais.")
            faltam = []
    # 4) um único comprador: fica com toda a fração transmitida (marcado para conferência)
    if faltam and len(compradores) == 1:
        compradores[0]["percentual"] = "FRACAO"
        compradores[0]["origem_percentual"] = {"confianca": 0.7, "trecho": "Único adquirente: recebe toda a fração transmitida."}
        faltam = []
    if faltam:
        obs.append("Não achei o percentual de " + ", ".join(c["nome"] or c["documento"] for c in faltam) + ". Sem proporção na escritura: dividido em partes iguais (Código Civil, art. 1.315). Confira na conferência.")
    return obs


def _imoveis_permuta(tx: Texto, im):
    out = []
    insc = im["_todas_inscricoes"]
    for i, num in enumerate(dict.fromkeys(im["_todas_matriculas"])):
        pos = tx.N.find(num)
        janela = tx.N[pos: pos + 300] if pos >= 0 else ""
        md = RE_DINHEIRO.search(janela)
        out.append({"matricula": num, "inscricao": insc[i] if i < len(insc) else "",
                    "valor": str(parse_dinheiro(md.group(1))) if md else "",
                    "pagina": tx.pagina(max(pos, 0)), "trecho": tx.trecho(max(pos, 0), max(pos, 0) + 120, 80)})
    return out[:4]


def _limpar(pessoas):
    for p in pessoas:
        p.pop("_pos", None)
        p.pop("_fim", None)
    return pessoas


def ler_escritura(paginas) -> dict:
    tx = Texto(paginas, "escritura")
    if len(tx.T.strip()) < 200:
        return {"erro": "Não consegui ler o texto da escritura (nem com OCR). Envie um PDF com melhor qualidade.", "ocr": tx.ocr}
    r = {"ocr": tx.ocr, "observacoes_leitura": []}
    r["tipo_operacao"] = _tipo_operacao(tx)
    r["data_transacao"] = _data_inicio(tx)
    r["valor"] = _valor(tx)
    for chave, palavra in (("valor_venal", r"VALOR\s+VENAL"), ("valor_avaliacao", r"AVALIAD[OA]|AVALIACAO")):
        v = _valor_referencia(tx, palavra)
        if v:
            r[chave] = v
    r["fracao_transmitida"] = _fracao(tx)
    mf = re.search(r"ALIENACAO\s+FIDUCIARIA|FINANCIAMENTO|SISTEMA\s+FINANCEIRO\s+DA\s+HABITACAO|\bSFH\b|CREDOR\s+FIDUCIARIO", tx.N)
    if mf:
        r["financiamento"] = tx.campo(True, mf.start(), mf.end(), 0.8)
    r["imovel"] = _imovel(tx)
    N = tx.N
    if r["tipo_operacao"]["valor"] == "permuta":
        s1 = _secao(N, R_PERM1, 0, [R_PERM2])
        s2 = _secao(N, R_PERM2, s1[0] if s1 else 0, [R_PERM1])
        p1 = pessoas_no_trecho(tx, *s1, "permutante_1") if s1 else []
        p2 = pessoas_no_trecho(tx, *s2, "permutante_2") if s2 else []
        if not s1 or not s2:
            r["observacoes_leitura"].append("Não identifiquei os dois lados da permuta (primeiro/segundo permutante). Preencha na conferência.")
        r["permuta"] = {
            "parte_1": _limpar([p for p in p1 if p["papel"] != "representante"]),
            "parte_2": _limpar([p for p in p2 if p["papel"] != "representante"]),
            "imoveis": _imoveis_permuta(tx, r["imovel"]),
            "obs": "Ordem dos imóveis deduzida pela ordem no texto (confiança baixa). Confirme qual imóvel sai de cada parte.",
        }
        r["representantes"] = _limpar([p for p in p1 + p2 if p["papel"] == "representante"])
        r["vendedores"], r["compradores"] = [], []
    else:
        sv = _secao(N, R_VEND, 0, [R_COMP])
        sc = _secao(N, R_COMP, sv[0] if sv else 0, [R_VEND])
        vend = pessoas_no_trecho(tx, *sv, "vendedor") if sv else []
        comp = pessoas_no_trecho(tx, *sc, "comprador") if sc else []
        if not sv:
            r["observacoes_leitura"].append("Não achei a parte dos VENDEDORES (outorgantes).")
        if not sc:
            r["observacoes_leitura"].append("Não achei a parte dos COMPRADORES (outorgados).")
        compradores = [c for c in comp if c["papel"] == "comprador"]
        r["anuentes"] = _limpar([p for p in vend + comp if p["papel"] == "anuente"])
        for a in r["anuentes"]:
            r["observacoes_leitura"].append(f"{a['nome'] or a['documento']} aparece como ANUENTE (só concorda) — não foi incluído(a) como comprador(a).")
        r["observacoes_leitura"] += _percentuais(tx, compradores, sc)
        for c in compradores:
            c["principal"] = False      # marcado só pela pessoa na conferência (guia: só com regra confirmada)
        r["representantes"] = _limpar([p for p in vend + comp if p["papel"] == "representante"])
        r["vendedores"] = _limpar([v for v in vend if v["papel"] == "vendedor"])
        r["compradores"] = _limpar(compradores)
        conj = re.findall(r"CASAD[OA]\s+COM\s+([A-Z ]{5,80}?)\s*,", N[sc[0]:sc[1]]) if sc else []
        docs_comp = {c["nome"] for c in compradores}
        for nome in conj:
            if not any(nomes_iguais(nome, d) for d in docs_comp):
                r["observacoes_leitura"].append(f"Cônjuge citado ({nome.strip().title()}) sem CPF próprio entre os compradores: confira o regime de bens e se também adquire.")
    for k in ("_todas_matriculas", "_todas_inscricoes"):
        r["imovel"].pop(k, None)
    if tx.ocr:
        r["observacoes_leitura"].append("O documento foi lido por OCR (era imagem): confira com atenção os números.")
    return r


# ───────────── matrícula ─────────────
RE_REGISTRO = re.compile(r"\b(?:R|AV)\s*[.\-]?\s*(\d{1,3})\s*[-/.]\s*(?:M\s*[-.]?\s*)?\d[\d.]*")


def ler_matricula(paginas) -> dict:
    tx = Texto(paginas, "matricula")
    if len(tx.T.strip()) < 100:
        return {"erro": "Não consegui ler o texto da matrícula (nem com OCR).", "ocr": tx.ocr}
    N = tx.N
    r = {"ocr": tx.ocr, "observacoes_leitura": []}
    m = re.search(r"MATRICULA\s*(?:N\s*[O.]?\s*|NUMERO\s*|NO\s*)?:?\s*(\d{1,3}(?:\.\d{3})+|\d{1,7})\b", N)
    r["numero"] = tx.campo(m.group(1), m.start(), m.end(), 0.9) if m else vazio("Número da matrícula não encontrado.", "matricula")
    m = re.search(r"(?:INSCRICAO|CADASTRO|INDICACAO)\s+(?:IMOBILIARIA|MUNICIPAL|CADASTRAL|FISCAL)[^0-9]{0,40}?(\d[\d.\-/]*\d|\d)", N)
    r["inscricao"] = tx.campo(m.group(1), m.start(), m.end(), 0.85) if m else vazio("Inscrição municipal não consta na matrícula.", "matricula")
    me = re.search(r"((?:RUA|AVENIDA|AV\.|ALAMEDA|TRAVESSA|ESTRADA|RODOVIA|LINHA)\s+[^,\n]{3,80}?,?\s*(?:N\s*[O.]?\s*)?\d{1,6})", N)
    r["endereco"] = tx.campo(re.sub(r"\s+", " ", tx.T[me.start(1):me.end(1)]).strip(), me.start(), me.end(), 0.6) if me else vazio("Endereço não encontrado.", "matricula")
    ma = re.search(r"AREA\s+(?:TOTAL\s+)?(?:DE\s+)?(\d{1,3}(?:\.\d{3})*(?:,\d{1,4})?)\s*(M2|M²|METROS\s+QUADRADOS|HA|HECTARES)", N)
    if ma:
        r["area"] = tx.campo(ma.group(1) + " " + ma.group(2).replace("METROS QUADRADOS", "m²"), ma.start(), ma.end(), 0.75)
    # proprietários atuais = adquirentes do ÚLTIMO registro de transmissão (R-n); sem registros, o proprietário da abertura
    blocos = list(RE_REGISTRO.finditer(N))
    trans = []
    for i, b in enumerate(blocos):
        fim = blocos[i + 1].start() if i + 1 < len(blocos) else len(N)
        if N[b.start()] == "R" and re.search(r"COMPRA\s+E\s+VENDA|ADQUIRENTE|TRANSMISS|PERMUTA|DOACAO|PARTILHA|ARREMATA|ADJUDICA", N[b.start():fim]):
            trans.append((b.start(), fim))
    props, origem = [], ""
    if trans:
        ini, fim = trans[-1]
        sub = re.search(r"ADQUIRENTES?|COMPRADOR(?:A|ES|AS)?|OUTORGAD[OA]S?|DONATARI[OA]S?|HERDEIR[OA]S?", N[ini:fim])
        a = ini + sub.end() if sub else ini
        props = [p for p in pessoas_no_trecho(tx, a, fim, "proprietario") if p["papel"] != "representante"]
        origem = "último registro de transmissão"
    if not props:
        sub = re.search(r"PROPRIETARI[OA]S?\s*:?", N)
        if sub:
            props = pessoas_no_trecho(tx, sub.end(), min(len(N), sub.end() + 1500), "proprietario")
            origem = "abertura da matrícula"
    r["proprietarios"] = _limpar(props)
    r["proprietarios_origem"] = origem
    if not props:
        r["observacoes_leitura"].append("Não identifiquei os proprietários atuais na matrícula.")
    datas = achar_datas(tx.T)
    if datas:
        d, i, f, _ = datas[-1]
        r["data_certidao"] = tx.campo(data_br(d), i, f, 0.6, "Última data do documento (normalmente a da certidão). Confira se a matrícula está atualizada.")
    if tx.ocr:
        r["observacoes_leitura"].append("A matrícula foi lida por OCR: confira os números.")
    return r
