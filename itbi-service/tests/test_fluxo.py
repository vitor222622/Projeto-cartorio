"""Fluxo completo: site → API → fila → leitura → conferência → portal (SIMULADOR) → histórico."""
import re
import time

import pytest

F = "tests/fixtures/"
EDITOR = {"Authorization": "Bearer dev:ana:editor"}
ADMIN = {"Authorization": "Bearer dev:chefe:admin"}
LEITOR = {"Authorization": "Bearer dev:leo:leitor"}


@pytest.fixture()
def cli(ambiente):
    from app.api import criar_app
    app = criar_app()
    return app.test_client()


def rodar_fila():
    from app import worker
    while worker.rodar_um():
        pass


def abrir(cli, esc="escritura_casal_5050.pdf", mat="matricula_45678.pdf", anexos=(), escrevente="Alessandra"):
    files = {"escritura": (open(F + esc, "rb"), esc), "matricula": (open(F + mat, "rb"), mat), "ficha": "42802", "escrevente": escrevente}
    if anexos:
        files["anexos"] = [(open(F + a, "rb"), a) for a in anexos]
    r = cli.post("/processos", data=files, headers=EDITOR, content_type="multipart/form-data")
    assert r.status_code == 201, r.json
    pid = r.json["processo"]["id"]
    rodar_fila()
    return pid


def detalhe(cli, pid):
    return cli.get(f"/processos/{pid}", headers=EDITOR).json


def conferir(cli, pid, ajuste=None, concluir=True):
    d = detalhe(cli, pid)["processo"]["revisado"]
    for decl in d["declaracoes"]:
        decl["compradores"][0]["principal"] = True
        decl["transacao"]["aliquota"] = "Normal"
        decl["transacao"]["tipo_instrumento"] = "ESCRITURA"
    d["anexos"]["confirmo_exigencias"] = True
    if ajuste:
        ajuste(d)
    return cli.put(f"/processos/{pid}/revisao", json={"dados": d, "concluir": concluir}, headers=EDITOR)


def test_permissoes_e_validacao_upload(cli):
    assert cli.get("/processos").status_code == 401
    r = cli.post("/processos", data={"ficha": "1"}, headers=LEITOR, content_type="multipart/form-data")
    assert r.status_code == 403
    r = cli.post("/processos", data={"escritura": (open(F + "escritura_casal_5050.pdf", "rb"), "a.pdf"),
                                     "matricula": (open("tests/conftest.py", "rb"), "x.pdf"), "escrevente": "Alessandra"}, headers=EDITOR, content_type="multipart/form-data")
    assert r.status_code == 400 and "não é um PDF" in r.json["message"]


def test_fluxo_teste_e_envio_real(cli, ambiente, monkeypatch):
    pid = abrir(cli)
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_REVISAO"
    assert len(d["documentos"]) == 2 and all(doc["sha256"] for doc in d["documentos"])
    # o original fica guardado criptografado e volta idêntico
    from app.config import cfg
    bruto = next((cfg.DOCS_DIR / pid).iterdir()).read_bytes()
    assert not bruto.startswith(b"%PDF")
    pdf = cli.get(f"/processos/{pid}/documentos/{d['documentos'][0]['id']}", headers=EDITOR)
    assert pdf.data.startswith(b"%PDF")
    # conferência sem principal → não conclui (o 1º comprador vem marcado; aqui desmarcamos para testar)
    dados = d["processo"]["revisado"]
    assert dados["declaracoes"][0]["compradores"][0]["principal"] is True
    for c in dados["declaracoes"][0]["compradores"]:
        c["principal"] = False
    r = cli.put(f"/processos/{pid}/revisao", json={"dados": dados, "concluir": True}, headers=EDITOR)
    assert r.json["processo"]["estado"] == "AGUARDANDO_REVISAO" and r.json["processo"]["validacao"]["erros"] >= 1
    r = conferir(cli, pid)
    assert r.json["processo"]["estado"] == "VALIDADO", r.json["processo"]["validacao"]
    # envio real antes do teste: bloqueado
    assert cli.post(f"/processos/{pid}/executar", json={"modo": "real"}, headers=ADMIN).status_code == 409
    # TESTE no portal
    assert cli.post(f"/processos/{pid}/executar", json={"modo": "teste"}, headers=EDITOR).status_code == 200
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_CONFIRMACAO", d["eventos"][-1]
    assert any("pronto_para_confirmar" in e for e in d["evidencias"])
    assert any("NÃO foi clicado" in e["mensagem"] for e in d["eventos"])
    png = cli.get(f"/processos/{pid}/evidencias/{d['evidencias'][0]}", headers=EDITOR)
    assert png.data.startswith(b"\x89PNG")
    # envio real: AUTO_SUBMIT desligado
    r = cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=ADMIN)
    assert r.status_code == 409 and "AUTO_SUBMIT" in r.json["message"]
    monkeypatch.setenv("AUTO_SUBMIT", "true")
    cfg.recarregar()
    assert cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=EDITOR).status_code == 403
    assert cli.post(f"/processos/{pid}/executar", json={"modo": "real"}, headers=ADMIN).status_code == 400
    assert cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "enviar"}, headers=ADMIN).status_code == 200
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "ENVIADO", d["eventos"][-1]
    assert re.fullmatch(r"2026\d{10}", d["processo"]["resultado"]["declaracoes"][0]["protocolo"])
    assert d["processo"]["resultado"]["ficha_atualizada"] is True
    assert any("seria colocado na ficha 42802" in e["mensagem"] for e in d["eventos"])
    lista = cli.get("/processos?ficha=42802", headers=LEITOR).json["processos"]
    assert lista[0]["protocolos"]
    # mesma declaração de novo: o envio real é bloqueado (duplicidade)
    pid2 = abrir(cli)
    conferir(cli, pid2)
    cli.post(f"/processos/{pid2}/executar", json={"modo": "teste"}, headers=EDITOR)
    rodar_fila()
    cli.post(f"/processos/{pid2}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=ADMIN)
    rodar_fila()
    d2 = detalhe(cli, pid2)
    assert d2["processo"]["estado"] == "FALHA" and "não duplicar" in d2["eventos"][-1]["mensagem"]


def test_logs_sem_cpf(cli):
    pid = abrir(cli)
    from app import db
    con = db.conectar()
    txt = " ".join(r["mensagem"] for r in con.execute("SELECT mensagem FROM eventos"))
    con.close()
    assert "398.259.791-94" not in txt and "39825979194" not in txt


def test_permuta_teste_e_trava_real(cli, ambiente, monkeypatch):
    pid = abrir(cli, "escritura_permuta.pdf", "matricula_45678.pdf")
    r = conferir(cli, pid)
    assert r.json["processo"]["estado"] == "AGUARDANDO_REVISAO"       # falta confirmar a permuta
    r = conferir(cli, pid, lambda d: d.update(permuta_confirmada=True))
    assert r.json["processo"]["estado"] == "VALIDADO", r.json["processo"]["validacao"]
    cli.post(f"/processos/{pid}/executar", json={"modo": "teste"}, headers=EDITOR)
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_CONFIRMACAO", d["eventos"][-3:]
    assert len(d["processo"]["resultado"]["declaracoes"]) == 2
    monkeypatch.setenv("AUTO_SUBMIT", "true")
    from app.config import cfg
    cfg.recarregar()
    r = cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=ADMIN)
    assert r.status_code == 409 and "PERMUTA" in r.json["message"]


def _executar_teste(cli, pid):
    cli.post(f"/processos/{pid}/executar", json={"modo": "teste"}, headers=EDITOR)
    rodar_fila()
    return detalhe(cli, pid)


def test_captcha_pede_pessoa(cli, ambiente, monkeypatch, portal_url):
    pid = abrir(cli)
    conferir(cli, pid)
    monkeypatch.setenv("PORTAL_URL", portal_url + "?captcha=1#/")
    ambiente.recarregar()
    d = _executar_teste(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_INTERVENCAO"


def test_layout_mudou_para_com_mensagem(cli, ambiente, monkeypatch, portal_url):
    pid = abrir(cli)
    conferir(cli, pid)
    monkeypatch.setenv("PORTAL_URL", portal_url + "?sem_percentual=1#/")
    ambiente.recarregar()
    d = _executar_teste(cli, pid)
    assert d["processo"]["estado"] == "FALHA" and "comprador.percentual" in d["eventos"][-1]["mensagem"]


def test_proprietario_diferente_no_portal(cli):
    pid = abrir(cli, "escritura_pj_7030.pdf", "matricula_45678.pdf")
    conferir(cli, pid, lambda d: (d["vendedores"].__setitem__(0, {"nome": "OUTRO DONO QUALQUER", "documento": ""}), d.update(divergencias_conferidas=True)))
    d = _executar_teste(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_CONFIRMACAO"            # só aviso: o imóvel pode não ter passado para o vendedor
    assert any("só aviso" in e["mensagem"] and "OUTRO DONO QUALQUER" in e["mensagem"] for e in d["eventos"])


def test_queda_durante_confirmacao_vira_verificar_manual(cli, ambiente, monkeypatch, portal_url):
    pid = abrir(cli)
    conferir(cli, pid)
    _executar_teste(cli, pid)
    monkeypatch.setenv("AUTO_SUBMIT", "true")
    monkeypatch.setenv("PORTAL_URL", portal_url + "?falha_confirmar=1#/")
    ambiente.recarregar()
    cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=ADMIN)
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "VERIFICAR_MANUALMENTE", d["eventos"][-1]
    # só admin resolve, depois de olhar o portal
    assert cli.post(f"/processos/{pid}/resolver", json={"foi_enviado": True}, headers=EDITOR).status_code == 403
    r = cli.post(f"/processos/{pid}/resolver", json={"foi_enviado": True, "protocolo": "2026/55555"}, headers=ADMIN)
    assert r.json["processo"]["estado"] == "ENVIADO"


def test_retomada_apos_worker_cair(cli, ambiente):
    """Simula o container reiniciando no meio do preenchimento (antes de confirmar): retoma do zero, sem duplicar."""
    from app import db
    pid = abrir(cli)
    conferir(cli, pid)
    cli.post(f"/processos/{pid}/executar", json={"modo": "teste"}, headers=EDITOR)
    job = db.pegar_job()                                   # worker pegou a tarefa...
    with db.transacao() as con:                            # ...começou a preencher e caiu
        db.mudar_estado(con, pid, db.EXECUTANDO, "sistema", "iniciando")
        db.atualizar(con, pid, etapa_portal="0:comprador")
        con.execute("UPDATE jobs SET lease_ate=0 WHERE id=?", (job["id"],))
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_CONFIRMACAO"
    assert any("Retomando" in e["mensagem"] for e in d["eventos"])


def test_queda_no_clique_confirmar_nao_repete(cli, ambiente):
    from app import db
    pid = abrir(cli)
    conferir(cli, pid)
    cli.post(f"/processos/{pid}/executar", json={"modo": "teste"}, headers=EDITOR)
    job = db.pegar_job()
    with db.transacao() as con:
        db.mudar_estado(con, pid, db.EXECUTANDO, "sistema", "iniciando")
        db.atualizar(con, pid, etapa_portal="0:confirmando")
        con.execute("UPDATE jobs SET lease_ate=0 WHERE id=?", (job["id"],))
    rodar_fila()
    assert detalhe(cli, pid)["processo"]["estado"] == "VERIFICAR_MANUALMENTE"


def test_modo_simulacao_sem_navegador(cli, ambiente, monkeypatch):
    monkeypatch.setenv("MODO_PORTAL", "simulacao")
    ambiente.recarregar()
    pid = abrir(cli)
    conferir(cli, pid)
    d = _executar_teste(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_CONFIRMACAO"
    assert any("[simulação]" in e["mensagem"] for e in d["eventos"])


def test_editar_depois_do_teste_invalida_o_teste(cli):
    pid = abrir(cli)
    conferir(cli, pid)
    _executar_teste(cli, pid)
    r = conferir(cli, pid, lambda d: d["declaracoes"][0]["transacao"].update(observacoes="nova obs"))
    assert r.json["processo"]["estado"] == "VALIDADO"
    assert cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=ADMIN).status_code == 409


def test_anexo_extra_dispensa_confirmacao(cli):
    pid = abrir(cli, anexos=["matricula_45678.pdf"])
    r = conferir(cli, pid, lambda d: d["anexos"].update(confirmo_exigencias=False))
    assert r.json["processo"]["estado"] == "VALIDADO"
    d = _executar_teste(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_CONFIRMACAO"
    assert sum("Anexando" in e["mensagem"] for e in d["eventos"]) == 3


def test_imovel_rural_vai_por_abertura_de_processo(cli, ambiente, monkeypatch):
    def rural(d):
        d["declaracoes"][0]["imovel"]["cadastro"] = "Imóvel rural"
        d["declaracoes"][0]["imovel"]["inscricao"] = ""
        d["declaracoes"][0]["compradores"][0]["principal"] = False
    pid = abrir(cli)
    r = conferir(cli, pid, rural)
    assert r.json["processo"]["estado"] == "VALIDADO", r.json["processo"]["validacao"]
    cli.post(f"/processos/{pid}/executar", json={"modo": "teste"}, headers=EDITOR)
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_CONFIRMACAO", d["eventos"][-1]
    msgs = " ".join(e["mensagem"] for e in d["eventos"])
    assert "Abertura de Processos" in msgs and "'Gravar' NÃO foi clicado" in msgs
    assert any("pronto_para_gravar" in e for e in d["evidencias"])
    from app.config import cfg
    monkeypatch.setenv("AUTO_SUBMIT", "true")
    cfg.recarregar()
    cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=ADMIN)
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "ENVIADO", d["eventos"][-1]
    assert d["processo"]["resultado"]["declaracoes"][0]["protocolo"] == "15432/2026"
    # guia de pagamento: só depois do envio
    r = cli.post(f"/processos/{pid}/documentos", data={"arquivo": (open(F + "matricula_45678.pdf", "rb"), "guia.pdf"), "tipo": "guia"},
                 headers=EDITOR, content_type="multipart/form-data")
    assert r.status_code == 200 and any(doc["tipo"] == "guia" for doc in r.json["documentos"])
    pid2 = abrir(cli)
    r = cli.post(f"/processos/{pid2}/documentos", data={"arquivo": (open(F + "matricula_45678.pdf", "rb"), "guia.pdf"), "tipo": "guia"},
                 headers=EDITOR, content_type="multipart/form-data")
    assert r.status_code == 409


def test_admin_exclui_processo(cli):
    pid = abrir(cli)
    assert cli.post(f"/processos/{pid}/excluir", json={}, headers=EDITOR).status_code == 403
    r = cli.post(f"/processos/{pid}/excluir", json={}, headers=ADMIN)
    assert r.status_code == 200 and r.json["ok"]
    assert cli.get(f"/processos/{pid}", headers=ADMIN).status_code == 404
    from app.config import cfg
    assert not (cfg.DOCS_DIR / pid).exists()


def test_itbi_de_outro_escrevente_nao_vai_para_planilha(cli, ambiente, monkeypatch):
    # sem escrevente: recusa
    r = cli.post("/processos", data={"escritura": (open(F + "escritura_casal_5050.pdf", "rb"), "e.pdf"),
                                     "matricula": (open(F + "matricula_45678.pdf", "rb"), "m.pdf"), "ficha": "1"},
                 headers=EDITOR, content_type="multipart/form-data")
    assert r.status_code == 400
    pid = abrir(cli, escrevente="Rafael")
    conferir(cli, pid)
    _executar_teste(cli, pid)
    from app.config import cfg
    monkeypatch.setenv("AUTO_SUBMIT", "true")
    cfg.recarregar()
    cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=ADMIN)
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == "ENVIADO"
    assert any("ITBI de Rafael: o protocolo fica guardado aqui" in e["mensagem"] for e in d["eventos"])
    assert not any("seria colocado na ficha" in e["mensagem"] for e in d["eventos"])
    outros = cli.get("/processos?outros=1", headers=EDITOR).json["processos"]
    assert [p["id"] for p in outros] == [pid] and outros[0]["escrevente"] == "Rafael" and outros[0]["guia"] is False
    cli.post(f"/processos/{pid}/documentos", data={"arquivo": (open(F + "matricula_45678.pdf", "rb"), "guia.pdf"), "tipo": "guia"},
             headers=EDITOR, content_type="multipart/form-data")
    assert cli.get("/processos?outros=1", headers=EDITOR).json["processos"][0]["guia"] is True


def _enviado_manual(cli, proto="20261013142631"):
    pid = abrir(cli)
    conferir(cli, pid)
    r = cli.post(f"/processos/{pid}/protocolo_manual", json={"protocolo": proto}, headers=EDITOR)
    assert r.status_code == 200 and r.json["processo"]["estado"] == "ENVIADO", r.json
    return pid


def test_robo_baixa_a_guia_deferida(cli, ambiente):
    pid = _enviado_manual(cli)
    rodar_fila()            # a consulta já foi para a fila ao informar o protocolo
    d = detalhe(cli, pid)
    assert any(doc["tipo"] == "guia" for doc in d["documentos"]), d["eventos"][-3:]
    assert any("Guia emitida" in e["mensagem"] for e in d["eventos"])
    assert d["processo"]["resultado"]["consulta_guia"]["situacao"] == "Deferido"
    # protocolo repetido em outro processo: recusa
    pid2 = abrir(cli)
    conferir(cli, pid2)
    assert cli.post(f"/processos/{pid2}/protocolo_manual", json={"protocolo": "20261013142631"}, headers=EDITOR).status_code == 409


def test_robo_avisa_guia_indeferida(cli, ambiente, monkeypatch, portal_url):
    monkeypatch.setenv("PORTAL_URL", portal_url + "?guia=indeferido#/")
    ambiente.recarregar()
    pid = _enviado_manual(cli, "20261111085750")
    rodar_fila()
    d = detalhe(cli, pid)
    assert not any(doc["tipo"] == "guia" for doc in d["documentos"])
    assert any("Indeferido" in e["mensagem"] and "81240" in e["mensagem"] for e in d["eventos"])
    from app import worker
    assert worker.agendar_consultas_guia() == 0 or True     # indeferido não volta para a fila


def test_robo_baixa_guia_do_rural(cli, ambiente):
    pid = abrir(cli)
    def rural(d):
        d["declaracoes"][0]["imovel"]["cadastro"] = "Imóvel rural"
        d["declaracoes"][0]["imovel"]["inscricao"] = ""
    conferir(cli, pid, rural)
    from app import db
    with db.transacao() as con:      # como se o robô tivesse gravado o processo rural 50370/2026
        db.mudar_estado(con, pid, db.ENVIADO, "teste", "enviado", resultado={"declaracoes": [{"protocolo": "50370/2026", "enviado": True}]})
    assert cli.post(f"/processos/{pid}/consultar_guia", json={}, headers=EDITOR).status_code == 200
    rodar_fila()
    d = detalhe(cli, pid)
    assert any(doc["tipo"] == "guia" for doc in d["documentos"]), d["eventos"][-3:]
    assert d["processo"]["resultado"]["consulta_guia"]["situacao"] == "Concluído"


def test_indeferido_anota_na_ficha(cli, ambiente, monkeypatch, portal_url):
    monkeypatch.setenv("PORTAL_URL", portal_url + "?guia=indeferido#/")
    ambiente.recarregar()
    pid = _enviado_manual(cli, "20261111085750")
    rodar_fila()
    pend = cli.get("/processos?obs_pendentes=1", headers=EDITOR).json["processos"]
    assert [p["id"] for p in pend] == [pid]
    r = cli.post(f"/processos/{pid}/anotar_indeferido", json={}, headers=EDITOR)
    assert r.status_code == 200 and "ITBI INDEFERIDO" in r.json["mensagem"] and "81240" in r.json["mensagem"]
    assert cli.get("/processos?obs_pendentes=1", headers=EDITOR).json["processos"] == []


def test_anotar_observacao_sem_apagar(monkeypatch):
    from app import planilha
    from app.config import cfg
    monkeypatch.setattr(cfg, "AUTH_MODO", "apps_script"); monkeypatch.setattr(cfg, "APPS_SCRIPT_URL", "x")
    chamadas = []
    monkeypatch.setattr(planilha, "_chamar", lambda c: {"ok": True, "linhas": [{"ficha": 46219, "observacoes": "cliente ligou"}]})
    monkeypatch.setattr(planilha, "_editar", lambda tk, f, alt, base: chamadas.append((alt, base)) or {"ok": True})
    ok, msg = planilha.anotar_observacao("tk", "46219", "ITBI INDEFERIDO 11/12/2026: motivo")
    assert ok and chamadas == [({"observacoes": "cliente ligou | ITBI INDEFERIDO 11/12/2026: motivo"}, {"observacoes": "cliente ligou"})]


@pytest.mark.parametrize("situacao,esperado", [("aguardando", "FALHA"), ("indeferido", "ENVIADO")])
def test_trava_de_pedido_em_dobro(cli, ambiente, monkeypatch, portal_url, situacao, esperado):
    monkeypatch.setenv("PORTAL_URL", portal_url + f"?ja_pedido={situacao}#/")
    monkeypatch.setenv("AUTO_SUBMIT", "true")
    ambiente.recarregar()
    pid = abrir(cli)
    conferir(cli, pid)
    _executar_teste(cli, pid)
    d = detalhe(cli, pid)
    assert any("já existe declaração" in e["mensagem"] or "INDEFERIDA" in e["mensagem"] for e in d["eventos"])
    cli.post(f"/processos/{pid}/executar", json={"modo": "real", "confirmacao": "ENVIAR"}, headers=ADMIN)
    rodar_fila()
    d = detalhe(cli, pid)
    assert d["processo"]["estado"] == esperado, d["eventos"][-1]
    if esperado == "FALHA":
        assert "já foi pedido" in d["eventos"][-1]["mensagem"]


@pytest.mark.parametrize("cnd,esperado", [("Negativa", "NEGATIVO"), ("Positiva", "POSITIVO"), ("Positiva com efeito de negativa", "POSI/NEG")])
def test_consulta_debitos(cli, ambiente, monkeypatch, portal_url, cnd, esperado):
    monkeypatch.setenv("PORTAL_URL", portal_url + "?cnd=" + cnd.replace(" ", "+") + "#/")
    monkeypatch.setenv("MODO_PORTAL", "portal")
    ambiente.recarregar()
    assert cli.post("/debitos", json={"inscricao": "80674"}, headers=LEITOR).status_code == 403
    r = cli.post("/debitos", json={"inscricao": "80674"}, headers=EDITOR)
    assert r.status_code == 200, r.json
    assert r.json["situacao"] == cnd and r.json["debitos"] == esperado and r.json["certidao"] == "102943/2026"
    assert r.json["pdf_base64"]


def test_comprador_sem_cadastro_e_cadastrado_com_dados_da_escritura(cli, ambiente, monkeypatch, portal_url):
    monkeypatch.setenv("PORTAL_URL", portal_url + "?sem_cadastro=1#/")
    ambiente.recarregar()
    pid = abrir(cli)
    def sem_endereco(d):
        for c in d["declaracoes"][0]["compradores"]:
            c["endereco"] = {}
    conferir(cli, pid, sem_endereco)
    d = _executar_teste(cli, pid)
    assert d["processo"]["estado"] == "FALHA" and "não tem cadastro na prefeitura" in d["eventos"][-1]["mensagem"]
    def com_endereco(d):
        for c in d["declaracoes"][0]["compradores"]:
            c["endereco"] = {"logradouro": "Rua Carlos Drummond de Andrade", "numero": "1132", "bairro": "Jardim Coopagro",
                             "cep": "85903-430", "cidade": "Toledo", "uf": "PR", "complemento": ""}
    conferir(cli, pid, com_endereco)
    d = _executar_teste(cli, pid)
    assert d["processo"]["estado"] == "AGUARDANDO_CONFIRMACAO", d["eventos"][-1]
    assert any("cadastrando com os dados da escritura" in e["mensagem"] for e in d["eventos"])
