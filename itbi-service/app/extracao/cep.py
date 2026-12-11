"""CEP pela rua (ViaCEP, serviço público e gratuito dos Correios/viacep.com.br) quando a escritura não traz o CEP.
Só usa a resposta quando ela é inequívoca; senão deixa em branco para a pessoa completar na conferência."""
import re

import requests

from .util import norm

TIPOS = r"^(RUA|R\.|AVENIDA|AV\.?|TRAVESSA|TV\.?|RODOVIA|ESTRADA|ALAMEDA|PRACA|LINHA|VIA|SERVIDAO)\s+"


def buscar_cep(uf, cidade, logradouro, bairro="", numero=""):
    """Devolve (cep, observacao). cep = '' quando não dá para ter certeza."""
    if not (uf and cidade and logradouro) or len(uf) != 2:
        return "", ""
    rua = re.sub(TIPOS, "", norm(logradouro)).strip()
    if len(rua) < 3 or re.match(r"^(LOCALIDADE|COMUNIDADE|DISTRITO|CHACARA|SITIO)\b", norm(logradouro)):
        return "", "Endereço rural/sem rua: o CEP não pode ser procurado pela rua."
    try:
        r = requests.get(f"https://viacep.com.br/ws/{uf}/{cidade}/{rua}/json/", timeout=10)
        dados = r.json() if r.ok else []
    except Exception:
        return "", "Não consegui consultar o CEP (sem internet?)."
    if not isinstance(dados, list) or not dados:
        return "", "CEP não encontrado pela rua."
    alvo = norm(logradouro)
    mesmos = [d for d in dados if norm(d.get("logradouro")) == alvo or re.sub(TIPOS, "", norm(d.get("logradouro"))) == rua] or dados
    ceps = {d.get("cep") for d in mesmos}
    if len(ceps) > 1 and bairro:
        b = [d for d in mesmos if norm(d.get("bairro")) == norm(bairro)]
        if b:
            mesmos, ceps = b, {d.get("cep") for d in b}
    if len(ceps) == 1:
        return ceps.pop(), "CEP procurado pela rua (ViaCEP): confira."
    return "", f"A rua tem {len(ceps)} CEPs diferentes (depende do número): complete o CEP."
