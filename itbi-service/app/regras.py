"""Regras de negócio e validação ANTES de tocar no portal.

Níveis:
  erro     → bloqueia a execução no portal;
  aviso    → aparece na conferência, não bloqueia;
O que NÃO é feito aqui de propósito (guia: "não inventar regras tributárias"):
  - escolher alíquota ou calcular base/valor do imposto;
  - presumir 50% pelo estado civil;
  - decidir quem é o "principal responsável".
"""
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .config import cfg
from .extracao.util import documento_valido, nomes_iguais, parse_data_br, so_digitos, tipo_documento

TIPOS_SUPORTADOS = {"compra_venda": "Compra e venda", "permuta": "Permuta"}
CADASTROS_CONHECIDOS = {"Imóvel urbano", "Imóvel rural"}
ALIQUOTAS_PORTAL = ["Normal", "Financiado", "Normal e Financiado"]   # opções reais do campo "Aliquota" (conferido em 10/12/2026)
ALIQUOTAS_SUPORTADAS = {"Normal"}    # os campos de valor financiado ainda não foram vistos no portal
MAX_ANEXO_MB = 10                    # limite do portal por anexo
# Significado do campo "% de compra" no portal. Padrão: % do IMÓVEL (soma = fração transmitida).
# Mude para "transacao" (soma = 100) se a prefeitura confirmar que o campo é % da parte negociada.
SIGNIFICADO_PERCENTUAL = "imovel"
MATRICULA_VALIDADE_DIAS = 30     # só AVISO: confira a exigência vigente da prefeitura


def _dec(v):
    try:
        return Decimal(str(v).replace(",", ".")) if str(v).strip() != "" else None
    except (InvalidOperation, ValueError):
        return None


def _digitos_sem_zeros(v):
    return so_digitos(v).lstrip("0")


class Resultado:
    def __init__(self):
        self.itens = []

    def erro(self, campo, msg):
        self.itens.append({"nivel": "erro", "campo": campo, "mensagem": msg})

    def aviso(self, campo, msg):
        self.itens.append({"nivel": "aviso", "campo": campo, "mensagem": msg})

    def json(self):
        erros = [i for i in self.itens if i["nivel"] == "erro"]
        return {"ok": not erros, "erros": len(erros), "avisos": len(self.itens) - len(erros), "itens": self.itens,
                "verificado_em": datetime.now().isoformat(timespec="seconds")}


def validar(dados: dict, extraido: dict = None, docs: list = None, hoje: date = None) -> dict:
    r = Resultado()
    extraido = extraido or {}
    docs = docs or []
    hoje = hoje or date.today()
    tipo = (dados or {}).get("tipo_operacao")
    if tipo not in TIPOS_SUPORTADOS:
        r.erro("tipo_operacao", "Tipo de operação precisa ser compra e venda ou permuta (inventário/partilha não fazem parte desta versão).")
    decls = (dados or {}).get("declaracoes") or []
    if not decls:
        r.erro("declaracoes", "Nenhuma declaração montada.")
    if tipo == "compra_venda" and len(decls) != 1:
        r.erro("declaracoes", "Compra e venda deve ter UMA declaração (com todos os compradores).")
    if tipo == "permuta":
        if len(decls) != 2:
            r.erro("declaracoes", "Permuta é montada como DUAS declarações vinculadas (uma para cada imóvel).")
        if not dados.get("permuta_confirmada"):
            r.erro("permuta_confirmada", "Confirme o procedimento da permuta na prefeitura (imóveis, partes, valores e ordem) e marque a confirmação. "
                                         "O sistema não aplica regra tributária própria para permuta.")
        inscs = [_digitos_sem_zeros(d.get("imovel", {}).get("inscricao")) for d in decls]
        if len(set(inscs)) != len(inscs):
            r.erro("declaracoes", "As duas declarações da permuta estão com a MESMA inscrição de imóvel.")

    vend_docs = {so_digitos(v.get("documento")) for v in dados.get("vendedores") or [] if v.get("documento")}
    for i, d in enumerate(decls):
        p = f"declaracoes.{i}"
        im, tr = d.get("imovel") or {}, d.get("transacao") or {}
        rural = (im.get("cadastro") or "") == "Imóvel rural"
        if rural:
            r.aviso(f"{p}.imovel.cadastro", "Imóvel RURAL: vai por Protocolo › Abertura de Processos (com escritura e matrícula), não pela declaração do ITBI Online.")
        elif not so_digitos(im.get("inscricao")):
            r.erro(f"{p}.imovel.inscricao", "Informe a inscrição municipal (é por ela que o portal pesquisa o imóvel).")
        if not im.get("cadastro"):
            r.erro(f"{p}.imovel.cadastro", "Informe o 'Cadastro do imóvel' (ex.: Imóvel urbano).")
        elif im["cadastro"] not in CADASTROS_CONHECIDOS:
            r.aviso(f"{p}.imovel.cadastro", f"'{im['cadastro']}' não está entre as opções já vistas no portal; precisa ser igual à lista do portal.")
        # compradores
        comps = d.get("compradores") or []
        if not comps:
            r.erro(f"{p}.compradores", "Adicione pelo menos um comprador.")
        vistos, soma, principais = set(), Decimal(0), 0
        for j, c in enumerate(comps):
            pc = f"{p}.compradores.{j}"
            doc = so_digitos(c.get("documento"))
            if not documento_valido(doc):
                r.erro(f"{pc}.documento", f"{c.get('nome') or 'Comprador'}: CPF/CNPJ inválido ({c.get('documento') or 'vazio'}).")
            elif doc in vistos:
                r.erro(f"{pc}.documento", f"{c.get('nome') or doc}: comprador repetido.")
            vistos.add(doc)
            if tipo_documento(doc) and c.get("tipo") and c["tipo"] != ("PJ" if tipo_documento(doc) == "CNPJ" else "PF"):
                r.aviso(f"{pc}.tipo", f"{c.get('nome')}: tipo (PF/PJ) não combina com o documento; ajustado pelo documento.")
            if not (c.get("nome") or "").strip():
                r.erro(f"{pc}.nome", f"Comprador {c.get('documento')}: informe o nome.")
            pct = _dec(c.get("percentual"))
            if pct is None:
                r.erro(f"{pc}.percentual", f"{c.get('nome') or 'Comprador'}: informe o percentual (o sistema não presume divisão igual).")
            elif pct <= 0 or pct > 100:
                r.erro(f"{pc}.percentual", f"{c.get('nome')}: percentual deve ser maior que 0 e até 100.")
            else:
                soma += pct
            if c.get("principal"):
                principais += 1
            if tipo == "compra_venda" and doc and doc in vend_docs:
                r.erro(f"{pc}.documento", f"{c.get('nome')}: aparece como vendedor E comprador. Confira.")
        fr = _dec(d.get("fracao_transmitida")) or Decimal(100)
        alvo = fr if SIGNIFICADO_PERCENTUAL == "imovel" else Decimal(100)
        if comps and all(_dec(c.get("percentual")) for c in comps) and abs(soma - alvo) > Decimal("0.01"):
            r.erro(f"{p}.compradores", f"A soma dos percentuais é {soma.normalize():f}%, mas deveria ser {alvo.normalize():f}% "
                                       f"({'fração transmitida do imóvel' if SIGNIFICADO_PERCENTUAL == 'imovel' else 'total da transação'}).")
        if fr < 100:
            r.aviso(f"{p}.fracao_transmitida", f"Venda parcial: transmite {fr.normalize():f}% do imóvel. Confira no portal o campo 'venda parcial' e o significado de '% de compra'.")
        if comps and principais != 1 and not rural:
            r.erro(f"{p}.compradores", "Marque exatamente UM comprador como 'principal responsável' (o sistema não escolhe sozinho).")
        # transação
        dt = parse_data_br(tr.get("data"))
        if not dt:
            r.erro(f"{p}.transacao.data", "Data da transação inválida (use dd/mm/aaaa). Ela vem do começo da escritura — nunca a data de hoje.")
        elif dt > hoje:
            r.erro(f"{p}.transacao.data", "A data da transação está no futuro.")
        val = _dec(tr.get("valor"))
        if val is None or val <= 0:
            r.erro(f"{p}.transacao.valor", "Informe o valor da transação.")
        aliq = (tr.get("aliquota") or "").strip()
        if not aliq:
            r.erro(f"{p}.transacao.aliquota", "Escolha a alíquota (no portal: Normal, Financiado ou Normal e Financiado).")
        elif aliq not in ALIQUOTAS_PORTAL:
            r.erro(f"{p}.transacao.aliquota", f"'{aliq}' não é uma opção do portal (Normal, Financiado ou Normal e Financiado).")
        elif aliq not in ALIQUOTAS_SUPORTADAS:
            r.erro(f"{p}.transacao.aliquota", f"'{aliq}' ainda não é preenchido pelo robô (os campos do valor financiado não foram mapeados). Faça esta declaração manualmente.")
        if not (tr.get("tipo_instrumento") or "").strip():
            r.aviso(f"{p}.transacao.tipo_instrumento", "Tipo de instrumento vazio (no portal o exemplo é 'Lavrado/Cartório').")

    # anexos
    tipos = {x.get("tipo") for x in docs}
    for t, nome in (("escritura", "a escritura"), ("matricula", "a matrícula")):
        if t not in tipos:
            r.erro("anexos", f"Falta anexar {nome}.")
    for x in docs:
        if (x.get("tamanho") or 0) > MAX_ANEXO_MB * 1024 * 1024:
            r.erro("anexos", f"O arquivo {x.get('nome') or x.get('tipo')} tem mais de {MAX_ANEXO_MB} MB, o limite do portal. Envie uma versão menor.")
    anexos = dados.get("anexos") or {}
    if "anexo" not in tipos and not anexos.get("confirmo_exigencias"):
        r.erro("anexos.confirmo_exigencias", "O portal lista também: comprovante de endereço, RG e CPF do comprador. "
                                             "Anexe esses documentos ou marque que confirmou que não são exigidos.")

    # divergências entre os documentos (leitura automática)
    _divergencias(r, dados, extraido, hoje)
    return r.json()


def _v(c):
    return c.get("valor") if isinstance(c, dict) else c


def _divergencias(r, dados, ext, hoje):
    esc, mat = ext.get("escritura") or {}, ext.get("matricula") or {}
    if not esc or not mat or esc.get("erro") or mat.get("erro"):
        return
    decl = (dados.get("declaracoes") or [{}])[0]
    if dados.get("tipo_operacao") == "compra_venda":
        insc_d = _digitos_sem_zeros(decl.get("imovel", {}).get("inscricao"))
        insc_m = _digitos_sem_zeros(_v(mat.get("inscricao")))
        if insc_d and insc_m and insc_d != insc_m and not dados.get("divergencias_conferidas"):
            r.erro("declaracoes.0.imovel.inscricao", f"Inscrição diferente entre a declaração ({decl['imovel']['inscricao']}) e a matrícula ({_v(mat['inscricao'])}). "
                                                    "Confira (pode ser erro de leitura) e marque 'divergências conferidas'.")
        num_d = so_digitos(decl.get("imovel", {}).get("matricula"))
        num_m = so_digitos(_v(mat.get("numero")))
        if num_d and num_m and num_d != num_m and not dados.get("divergencias_conferidas"):
            r.erro("declaracoes.0.imovel.matricula", f"Número da matrícula diferente: escritura {decl['imovel']['matricula']} × matrícula {_v(mat['numero'])}.")
        props = mat.get("proprietarios") or []
        if props:
            for v in dados.get("vendedores") or []:
                ok = any(so_digitos(p.get("documento")) == so_digitos(v.get("documento")) for p in props if p.get("documento")) \
                     or any(nomes_iguais(p.get("nome"), v.get("nome")) for p in props)
                if not ok and not dados.get("divergencias_conferidas"):
                    r.erro("vendedores", f"Vendedor {v.get('nome') or v.get('documento')} não aparece como proprietário na matrícula. "
                                         "Confira (matrícula desatualizada? leitura errada?) e marque 'divergências conferidas'.")
    dc = parse_data_br(_v(mat.get("data_certidao")))
    if dc and (hoje - dc).days > MATRICULA_VALIDADE_DIAS:
        r.aviso("anexos", f"A certidão da matrícula parece ser de {dc.strftime('%d/%m/%Y')} ({(hoje - dc).days} dias). O portal pede 'matrícula atualizada'.")


def normalizar(dados: dict) -> dict:
    """Ajustes seguros antes de salvar: tipo PF/PJ pelo documento, textos aparados."""
    for d in dados.get("declaracoes") or []:
        for c in d.get("compradores") or []:
            t = tipo_documento(c.get("documento"))
            if t:
                c["tipo"] = "PJ" if t == "CNPJ" else "PF"
            c["nome"] = (c.get("nome") or "").strip().upper()
            c["percentual"] = str(c.get("percentual") or "").replace(",", ".").strip()
            c["principal"] = bool(c.get("principal"))
        for k in ("aliquota", "tipo_instrumento", "observacoes", "data", "valor"):
            if k in (d.get("transacao") or {}):
                d["transacao"][k] = str(d["transacao"][k] or "").strip()
    return dados


def chave_declaracao(decl: dict, tipo: str) -> str:
    """Impressão digital: mesma inscrição + compradores + data + valor + tipo = mesma declaração (não enviar 2x)."""
    base = {
        "t": tipo, "i": _digitos_sem_zeros(decl.get("imovel", {}).get("inscricao")),
        "c": sorted((so_digitos(c.get("documento")), str(_dec(c.get("percentual")))) for c in decl.get("compradores") or []),
        "d": (decl.get("transacao") or {}).get("data"), "v": str(_dec((decl.get("transacao") or {}).get("valor"))),
    }
    if (decl.get("imovel") or {}).get("cadastro") == "Imóvel rural":   # rural não tem inscrição: usa a matrícula
        base["m"] = so_digitos(decl["imovel"].get("matricula"))
    return hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest()[:40]


def chave_processo(dados: dict) -> str:
    return "|".join(chave_declaracao(d, dados.get("tipo_operacao")) for d in dados.get("declaracoes") or [])


def pode_enviar_real(dados: dict):
    """Travas extras do envio definitivo (além de AUTO_SUBMIT e do perfil admin)."""
    if not cfg.AUTO_SUBMIT:
        return False, "Envio real desligado (AUTO_SUBMIT=false). Só o modo de teste está liberado."
    if dados.get("tipo_operacao") == "permuta" and not cfg.PERMUTA_ENVIO_LIBERADO:
        return False, "Envio real de permuta travado até a regra da prefeitura ser confirmada (PERMUTA_ENVIO_LIBERADO)."
    return True, ""
