"""Leitura de documentos (todos FICTÍCIOS, gerados por tests/gerar_documentos.py)."""
from datetime import date
from decimal import Decimal

import pytest

from app.extracao import util
from app.extracao.extrator import ler_documentos, montar_proposta, resolver_percentuais

F = "tests/fixtures/"


def proposta(esc, mat="matricula_45678.pdf"):
    e, m, info = ler_documentos(F + esc, F + mat)
    return e, m, info, montar_proposta(e, m)


# ───── utilidades ─────
def test_cpf_cnpj():
    assert util.cpf_valido("529.982.247-25")
    assert not util.cpf_valido("529.982.247-24")
    assert not util.cpf_valido("111.111.111-11")
    assert util.cnpj_valido("11.222.333/0001-81")
    assert not util.cnpj_valido("11.222.333/0001-80")
    assert util.tipo_documento("11222333000181") == "CNPJ"
    assert util.formatar_documento("52998224725") == "529.982.247-25"


@pytest.mark.parametrize("texto,esperado", [
    ("Aos dez (10) dias do mês de março do ano de dois mil e vinte e seis (2026), nesta", date(2026, 3, 10)),
    ("que aos cinco dias do mês de novembro do ano de dois mil e vinte e seis (05/11/2026), nesta", date(2026, 11, 5)),
    ("Aos vinte e dois dias do mês de abril de 2026, nesta", date(2026, 4, 22)),
    ("No dia primeiro de janeiro de dois mil e vinte e sete.", date(2027, 1, 1)),
    ("Toledo, 10 de março de 2026.", date(2026, 3, 10)),
    ("em 14/02/2012.", date(2012, 2, 14)),
])
def test_datas(texto, esperado):
    assert util.achar_datas(texto)[0][0] == esperado


def test_dinheiro_percentual():
    assert util.parse_dinheiro("R$ 1.200.000,00") == Decimal("1200000.00")
    assert util.dinheiro_br("80000.00") == "R$ 80.000,00"
    assert util.parse_percentual("33,33 %") == Decimal("33.33")
    assert util.parse_percentual("cinquenta por cento") == Decimal(50)


def test_percentuais_iguais_tres_compradores_somam_100():
    cs = resolver_percentuais([{"percentual": "IGUAL"}] * 0 + [{"percentual": "IGUAL"}, {"percentual": "IGUAL"}, {"percentual": "IGUAL"}], "100")
    assert sum(Decimal(c["percentual"]) for c in cs) == Decimal(100)


# ───── escrituras ─────
def test_casal_5050_texto():
    e, m, info, p = proposta("escritura_casal_5050.pdf")
    d = p["declaracoes"][0]
    assert p["tipo_operacao"] == "compra_venda"
    assert d["transacao"]["data"] == "10/03/2026"          # data do COMEÇO da escritura
    assert d["transacao"]["valor"] == "350000.00"           # preço, não o valor venal nem emolumentos
    assert d["imovel"]["inscricao"] == "0030191"            # zeros à esquerda preservados
    assert [c["percentual"] for c in d["compradores"]] == ["50", "50"]
    assert len(p["vendedores"]) == 2
    assert [c["principal"] for c in d["compradores"]] == [True, False]   # regra do cartório: 1º da escritura é o principal


def test_casal_5050_escaneado_ocr():
    e, m, info, p = proposta("escritura_casal_5050_escaneada.pdf", "matricula_45678_escaneada.pdf")
    assert info["ocr_escritura"] and info["ocr_matricula"]
    d = p["declaracoes"][0]
    assert {util.so_digitos(c["documento"]) for c in d["compradores"]} == {"39825979194", "34167211017"}
    assert d["transacao"]["data"] == "10/03/2026"


def test_pj_e_pf_percentuais_diferentes_e_representante():
    e, m, info, p = proposta("escritura_pj_7030.pdf")
    comps = p["declaracoes"][0]["compradores"]
    assert [(c["tipo"], c["percentual"]) for c in comps] == [("PJ", "70"), ("PF", "30")]
    assert e["representantes"][0]["nome"] == "CLAUDIO ROBERTO MENDES"   # sócio que representa NÃO é comprador


def test_venda_parcial():
    e, m, info, p = proposta("escritura_parcial.pdf")
    d = p["declaracoes"][0]
    assert d["fracao_transmitida"] == "50"
    assert d["compradores"][0]["percentual"] == "50"


def test_sem_percentual_divide_igual():
    e, m, info, p = proposta("escritura_sem_percentual.pdf")
    assert [c["percentual"] for c in p["declaracoes"][0]["compradores"]] == ["50", "50"]   # art. 1.315 CC (regra do cartório)
    assert any("1.315" in o for o in e["observacoes_leitura"])


def test_permuta_duas_declaracoes():
    e, m, info, p = proposta("escritura_permuta.pdf")
    assert p["tipo_operacao"] == "permuta"
    d1, d2 = p["declaracoes"]
    assert d1["imovel"]["inscricao"] == "7001" and d2["imovel"]["inscricao"] == "7002"
    assert d1["compradores"][0]["nome"] == "BEATRIZ HELENA KRUGER"     # imóvel da 1ª parte vai para a 2ª
    assert d2["compradores"][0]["nome"] == "FERNANDO LUIZ CASAGRANDE"
    assert p["permuta_confirmada"] is False


def test_modelo_igual_ao_real_anuente_e_administradores():
    """Mesma estrutura da escritura real enviada pelo cartório (dados inventados)."""
    e, m, info, p = proposta("escritura_modelo_real.pdf", "matricula_modelo_real_escaneada.pdf")
    d = p["declaracoes"][0]
    assert [c["nome"] for c in d["compradores"]] == ["RAFAEL AUGUSTO MOREIRA"]    # companheira anuente NÃO entra
    assert d["compradores"][0]["percentual"] == "100"
    assert e["anuentes"][0]["nome"] == "MARIA APARECIDA DOS SANTOS SILVA"
    assert {r["nome"] for r in e["representantes"]} == {"CLAUDIO ROBERTO MENDES", "ANTÔNIO CARLOS PEREIRA"}
    assert p["vendedores"][0]["nome"] == "AGROPECUÁRIA VALE VERDE LTDA"
    assert d["imovel"]["matricula"] == "45.678"           # não confunde com a matrícula do registro civil
    assert d["imovel"]["inscricao"] == "75363"
    assert d["imovel"]["cadastro"] == "Imóvel urbano"     # "Zona Rural" no endereço do comprador não engana
    assert d["transacao"]["data"] == "05/11/2026" and d["transacao"]["valor"] == "80000.00"
    assert m["ocr"] and m["proprietarios"][0]["documento"] == e["vendedores"][0]["documento"]


def test_dois_compradores_sem_proporcao_vira_50_50():
    from app.extracao.extrator import montar_proposta
    esc = {"tipo_operacao": "compra_venda", "fracao_transmitida": "100",
           "compradores": [{"nome": "PEDRO PEREIRA VIDAL", "documento": "016.494.889-98"},
                           {"nome": "MARIA GLORIA DA SILVA VIDAL", "documento": "042.566.529-14"}]}
    p = montar_proposta(esc, {})
    c = p["declaracoes"][0]["compradores"]
    assert [x["percentual"] for x in c] == ["50", "50"] and [x["principal"] for x in c] == [True, False]
    assert "1.315" in p["_evidencias"]["declaracoes.0.compradores.0.percentual"]["obs"]


def test_cep_pela_rua(monkeypatch):
    from app.extracao import cep
    class R:
        ok = True
        def __init__(self, d): self.d = d
        def json(self): return self.d
    um = [{"cep": "85903-430", "logradouro": "Rua Carlos Drummond de Andrade", "bairro": "Jardim Coopagro"}]
    monkeypatch.setattr(cep.requests, "get", lambda url, timeout: R(um))
    assert cep.buscar_cep("PR", "Toledo", "Rua Carlos Drummond de Andrade")[0] == "85903-430"
    dois = um + [{"cep": "85903-431", "logradouro": "Rua Carlos Drummond de Andrade", "bairro": "Jardim Gisela"}]
    monkeypatch.setattr(cep.requests, "get", lambda url, timeout: R(dois))
    assert cep.buscar_cep("PR", "Toledo", "Rua Carlos Drummond de Andrade", "Jardim Gisela")[0] == "85903-431"
    assert cep.buscar_cep("PR", "Toledo", "Rua Carlos Drummond de Andrade")[0] == ""        # duvida: não chuta
    assert cep.buscar_cep("PR", "Toledo", "Localidade de Novo Sobradinho")[0] == ""
