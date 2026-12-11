"""Junta a leitura da escritura e da matrícula e monta a PROPOSTA de declaração (o que a pessoa vai conferir)."""
from decimal import Decimal, InvalidOperation

from .parsers import ler_escritura, ler_matricula
from .texto import extrair_paginas


def _v(c):
    return c.get("valor") if isinstance(c, dict) else c


def _dec(s, padrao=None):
    try:
        return Decimal(str(s))
    except (InvalidOperation, TypeError, ValueError):
        return padrao


def _ev(c):
    if not isinstance(c, dict):
        return None
    return {k: c[k] for k in ("fonte", "pagina", "trecho", "confianca", "obs") if k in c}


def fmt_dec(d) -> str:
    return format(Decimal(d).normalize(), "f") if d is not None else ""


def resolver_percentuais(compradores, fracao):
    """Converte 'IGUAL' (partes iguais) e 'FRACAO' (único comprador) em números. Percentual = % do IMÓVEL."""
    fr = _dec(fracao, Decimal(100))
    iguais = [c for c in compradores if c.get("percentual") == "IGUAL"]
    for c in compradores:
        p = c.get("percentual")
        if p == "FRACAO":
            c["percentual"] = fmt_dec(fr)
        elif p == "IGUAL":
            cada = (fr / len(iguais)).quantize(Decimal("0.0001"))
            c["percentual"] = fmt_dec(cada)
    # arredondamento (ex.: 3 x 33,3333): a diferença vai para o primeiro, e fica registrado
    if iguais and len(iguais) > 1:
        soma = sum(_dec(c["percentual"], Decimal(0)) for c in iguais)
        dif = fr - soma
        if dif:
            iguais[0]["percentual"] = fmt_dec(_dec(iguais[0]["percentual"]) + dif)
    return compradores


def _comprador(c):
    e = {k: v for k, v in (c.get("endereco") or {}).items() if not k.startswith("_")}
    if e and not e.get("cep"):
        from .cep import buscar_cep
        e["cep"], obs = buscar_cep(e.get("uf"), e.get("cidade"), e.get("logradouro"), e.get("bairro"), e.get("numero"))
        if obs:
            e["obs_cep"] = obs
    return {"nome": c.get("nome", ""), "documento": c.get("documento", ""), "tipo": c.get("tipo", ""),
            "percentual": c.get("percentual") or "", "principal": False, "endereco": e}


def ler_documentos(caminho_escritura, caminho_matricula):
    pe = extrair_paginas(caminho_escritura) if caminho_escritura else []
    pm = extrair_paginas(caminho_matricula) if caminho_matricula else []
    esc = ler_escritura(pe) if pe else {"erro": "Escritura não enviada."}
    mat = ler_matricula(pm) if pm else {"erro": "Matrícula não enviada."}
    return esc, mat, {"escritura": len(pe), "matricula": len(pm),
                      "ocr_escritura": any(p["ocr"] for p in pe), "ocr_matricula": any(p["ocr"] for p in pm)}


def montar_proposta(esc: dict, mat: dict) -> dict:
    """Proposta inicial (campos simples, prontos para editar) + evidências de cada campo."""
    ev = {}
    tipo = _v(esc.get("tipo_operacao")) or ""
    data = _v(esc.get("data_transacao")) or ""
    fracao = _v(esc.get("fracao_transmitida")) or "100"
    im = esc.get("imovel") or {}
    insc = _v(im.get("inscricao")) or _v(mat.get("inscricao")) or ""
    if not _v(im.get("inscricao")) and _v(mat.get("inscricao")):
        ev["declaracoes.0.imovel.inscricao"] = _ev(mat["inscricao"])
    proprietarios = [p.get("nome") for p in (mat.get("proprietarios") or []) if p.get("nome")]

    financiado = bool(esc.get("financiamento"))
    aliq_padrao = "" if financiado else "Normal"

    def decl(rotulo, imovel, compradores, valor, fr):
        if compradores:          # regra do cartório: o 1º comprador que aparece na escritura é o principal
            compradores[0]["principal"] = True
        return {
            "rotulo": rotulo,
            "imovel": {"cadastro": imovel.get("cadastro") or "Imóvel urbano", "tipo_pesquisa": "Nº Inscrição",
                       "inscricao": imovel.get("inscricao") or "", "matricula": imovel.get("matricula") or "",
                       "endereco": imovel.get("endereco") or ""},
            "fracao_transmitida": fr,
            "compradores": compradores,
            "transacao": {"data": data, "valor": valor or "", "aliquota": aliq_padrao, "tipo_instrumento": "ESCRITURA", "observacoes": ""},
        }

    if tipo == "permuta" and esc.get("permuta"):
        pm = esc["permuta"]
        ims = pm.get("imoveis") or []
        p1 = [dict(x) for x in pm.get("parte_1") or []]
        p2 = [dict(x) for x in pm.get("parte_2") or []]
        for grupo in (p1, p2):
            if len(grupo) == 1:
                grupo[0]["percentual"] = "FRACAO"
        i1 = ims[0] if ims else {}
        i2 = ims[1] if len(ims) > 1 else {}
        d1 = decl("Permuta — imóvel 1 (sai da 1ª parte, vai para a 2ª)",
                  {"inscricao": i1.get("inscricao"), "matricula": i1.get("matricula"), "cadastro": _v(im.get("cadastro"))},
                  [_comprador(c) for c in resolver_percentuais(p2, "100")], i1.get("valor"), "100")
        d2 = decl("Permuta — imóvel 2 (sai da 2ª parte, vai para a 1ª)",
                  {"inscricao": i2.get("inscricao"), "matricula": i2.get("matricula"), "cadastro": _v(im.get("cadastro"))},
                  [_comprador(c) for c in resolver_percentuais(p1, "100")], i2.get("valor"), "100")
        for i, x in enumerate((i1, i2)):
            if x:
                ev[f"declaracoes.{i}.imovel.inscricao"] = {"fonte": "escritura", "pagina": x.get("pagina"), "trecho": x.get("trecho"), "confianca": 0.5,
                                                         "obs": "Na permuta a ordem dos imóveis foi deduzida do texto. Confirme."}
        declaracoes = [d1, d2]
        vendedores = [{"nome": p.get("nome"), "documento": p.get("documento")} for p in p1 + p2]
    else:
        brutos = [dict(c) for c in esc.get("compradores") or []]
        presumido = len(brutos) > 1 and all(not c.get("percentual") for c in brutos)
        if presumido:   # escritura não diz a proporção: partes iguais (Código Civil, art. 1.315, parágrafo único)
            for c in brutos:
                c["percentual"] = "IGUAL"
        comps = resolver_percentuais(brutos, fracao)
        declaracoes = [decl("Declaração", {"inscricao": insc, "matricula": _v(im.get("matricula")) or _v(mat.get("numero")),
                                           "endereco": _v(im.get("endereco")) or _v(mat.get("endereco")), "cadastro": _v(im.get("cadastro"))},
                            [_comprador(c) for c in comps], _v(esc.get("valor")), fracao)]
        vendedores = [{"nome": p.get("nome"), "documento": p.get("documento")} for p in esc.get("vendedores") or []]
        for i, c in enumerate(esc.get("compradores") or []):
            ev[f"declaracoes.0.compradores.{i}"] = {"fonte": "escritura", "pagina": c.get("pagina"), "trecho": c.get("trecho"), "confianca": c.get("confianca")}
            if c.get("origem_percentual"):
                ev[f"declaracoes.0.compradores.{i}.percentual"] = dict(c["origem_percentual"], fonte="escritura")
            elif presumido:
                ev[f"declaracoes.0.compradores.{i}.percentual"] = {
                    "fonte": "regra", "confianca": 0.6,
                    "obs": "A escritura não diz a proporção: dividido em partes iguais (Código Civil, art. 1.315, parágrafo único). "
                           "Confira. Atenção: casados na separação de bens costumam precisar da fração escrita na escritura para o registro."}
        if not esc.get("compradores"):
            ev["declaracoes.0.compradores"] = {"confianca": 0, "obs": "Nenhum comprador identificado: adicione manualmente."}
    for i in range(len(declaracoes)):
        ev.setdefault(f"declaracoes.{i}.transacao.data", _ev(esc.get("data_transacao")))
        ev.setdefault(f"declaracoes.{i}.transacao.valor", _ev(esc.get("valor")))
        ev.setdefault(f"declaracoes.{i}.fracao_transmitida", _ev(esc.get("fracao_transmitida")))
        ev.setdefault(f"declaracoes.{i}.imovel.inscricao", _ev(im.get("inscricao")))
        ev.setdefault(f"declaracoes.{i}.imovel.cadastro", _ev(im.get("cadastro")))
        ev[f"declaracoes.{i}.transacao.aliquota"] = ({"confianca": 0, "obs": "A escritura cita financiamento/alienação fiduciária: escolha a opção certa (o robô só preenche 'Normal')."}
                                                    if financiado else {"confianca": 0.7, "obs": "Sugestão 'Normal' (a escritura não cita financiamento). Confira."})
    ev["tipo_operacao"] = _ev(esc.get("tipo_operacao"))
    return {
        "tipo_operacao": tipo,
        "declaracoes": declaracoes,
        "vendedores": vendedores,
        "proprietarios_matricula": proprietarios,
        "anexos": {"confirmo_exigencias": False, "extras": []},
        "permuta_confirmada": False,
        "_evidencias": {k: v for k, v in ev.items() if v},
    }
