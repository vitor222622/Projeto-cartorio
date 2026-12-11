import copy
from datetime import date

from app import regras

DOCS = [{"tipo": "escritura"}, {"tipo": "matricula"}]


def base():
    return {
        "tipo_operacao": "compra_venda",
        "vendedores": [{"nome": "ANTONIO CARLOS PEREIRA", "documento": "291.417.776-38"}],
        "declaracoes": [{
            "imovel": {"cadastro": "Imóvel urbano", "inscricao": "0030191", "matricula": "45.678"},
            "fracao_transmitida": "100",
            "compradores": [
                {"nome": "JOAO", "documento": "529.982.247-25", "percentual": "50", "principal": True},
                {"nome": "MARIA", "documento": "11.222.333/0001-81", "percentual": "50", "principal": False}],
            "transacao": {"data": "10/03/2026", "valor": "350000.00", "aliquota": "Normal", "tipo_instrumento": "Lavrado/Cartório"}}],
        "anexos": {"confirmo_exigencias": True},
    }


def erros(d, docs=DOCS, ext=None):
    v = regras.validar(d, ext, docs, hoje=date(2026, 12, 7))
    return [i["campo"] for i in v["itens"] if i["nivel"] == "erro"]


def test_valido_pf_e_pj():
    assert erros(base()) == []


def test_soma_diferente_da_fracao():
    d = base()
    d["declaracoes"][0]["compradores"][1]["percentual"] = "40"
    assert "declaracoes.0.compradores" in erros(d)


def test_venda_parcial_soma_igual_a_fracao():
    d = base()
    d["declaracoes"][0]["fracao_transmitida"] = "50"
    d["declaracoes"][0]["compradores"][0]["percentual"] = "25"
    d["declaracoes"][0]["compradores"][1]["percentual"] = "25"
    assert erros(d) == []


def test_percentual_vazio_cpf_invalido_principal():
    d = base()
    c = d["declaracoes"][0]["compradores"]
    c[0]["percentual"] = ""
    c[1]["documento"] = "11.222.333/0001-80"
    c[0]["principal"] = False
    e = erros(d)
    assert "declaracoes.0.compradores.0.percentual" in e
    assert "declaracoes.0.compradores.1.documento" in e
    assert "declaracoes.0.compradores" in e      # nenhum principal


def test_aliquota_nunca_inventada_e_data_futura():
    d = base()
    d["declaracoes"][0]["transacao"]["aliquota"] = ""
    d["declaracoes"][0]["transacao"]["data"] = "01/01/2030"
    e = erros(d)
    assert "declaracoes.0.transacao.aliquota" in e and "declaracoes.0.transacao.data" in e


def test_anexos_exigidos_pelo_portal():
    d = base()
    d["anexos"]["confirmo_exigencias"] = False      # comprovante/RG/CPF não são exigidos (cartório, 11/12/2026)
    assert "anexos.confirmo_exigencias" not in erros(d)
    assert erros(d, DOCS + [{"tipo": "anexo"}]) == []
    assert "anexos" in erros(base(), [{"tipo": "escritura"}])


def test_permuta_exige_confirmacao_e_duas_declaracoes():
    d = base()
    d["tipo_operacao"] = "permuta"
    e = erros(d)
    assert "permuta_confirmada" in e and "declaracoes" in e
    d2 = copy.deepcopy(d["declaracoes"][0])
    d2["imovel"]["inscricao"] = "7002"
    d["declaracoes"].append(d2)
    d["permuta_confirmada"] = True
    assert erros(d) == []


def test_inventario_fora_do_escopo():
    d = base()
    d["tipo_operacao"] = "fora_do_escopo"
    assert "tipo_operacao" in erros(d)


def test_divergencia_inscricao_e_vendedor():
    ext = {"escritura": {"x": 1}, "matricula": {"inscricao": {"valor": "753683"}, "numero": {"valor": "45.678"},
                                                "proprietarios": [{"nome": "OUTRA PESSOA", "documento": "111.444.777-35"}]}}
    e = erros(base(), ext=ext)
    assert "declaracoes.0.imovel.inscricao" in e and "vendedores" not in e   # vendedor fora da matrícula = só aviso
    d = base()
    d["divergencias_conferidas"] = True
    assert erros(d, ext=ext) == []


def test_chave_idempotencia_estavel():
    a, b = base(), base()
    b["declaracoes"][0]["compradores"].reverse()
    assert regras.chave_processo(a) == regras.chave_processo(b)
    b["declaracoes"][0]["transacao"]["valor"] = "350000.01"
    assert regras.chave_processo(a) != regras.chave_processo(b)
