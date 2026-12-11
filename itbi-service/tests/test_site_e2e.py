"""Tela do site (itbi.js) no Chromium, falando com o serviço de verdade (Flask) e com o portal SIMULADO.

Usa uma página de teste com os mesmos IDs do index.html (#userbar, #btnNova, #modalRoot, #toastRoot)
— o app.js não participa deste teste (ele não foi alterado)."""
import re
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from werkzeug.serving import make_server

SITE = Path(__file__).resolve().parents[2] / "site"
HARNESS = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><link rel="stylesheet" href="itbi.css">
<style>.hidden{display:none!important}.overlay{position:fixed;inset:0;background:rgba(0,0,0,.4);overflow:auto}.modal{background:#fff;margin:auto;padding:10px}</style></head>
<body><div id="userbar" class="userbar">Ana</div><section class="ferramentas"><button id="btnNova">Nova escritura</button></section>
<div id="modalRoot"></div><div id="toastRoot"></div><script>localStorage.setItem('tokenLogin', location.hash.slice(1) || 'dev:ana:editor')</script>
<script src="itbi.js"></script></body></html>"""


class _Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture()
def servidor(ambiente, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKER_EMBUTIDO", "1")
    monkeypatch.setenv("WORKER_INTERVALO_S", "0.3")
    ambiente.recarregar()
    from app.api import criar_app
    from app import worker
    worker._parar.clear()
    srv = make_server("127.0.0.1", 0, criar_app(), threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = f"http://127.0.0.1:{srv.server_port}"
    web = tmp_path / "web"
    web.mkdir()
    (web / "itbi.js").write_text(re.sub(r"const ITBI_API_URL = '[^']*'", "const ITBI_API_URL = " + repr(api), (SITE / "itbi.js").read_text(encoding="utf-8")), encoding="utf-8")
    (web / "itbi.css").write_text((SITE / "itbi.css").read_text(encoding="utf-8"), encoding="utf-8")
    (web / "index.html").write_text(HARNESS, encoding="utf-8")
    ws = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Q, directory=str(web)))
    threading.Thread(target=ws.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{ws.server_address[1]}/index.html"
    worker._parar.set()
    srv.shutdown()
    ws.shutdown()


def test_ids_que_o_itbi_usa_existem_no_index():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    for x in ('id="userbar"', 'id="btnNova"', 'id="modalRoot"', 'id="toastRoot"', 'src="itbi.js"', 'href="itbi.css"', "blob:", "up.railway.app"):
        assert x in html, x


def test_tela_completa_teste_no_portal(servidor):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        erros = []
        pg.on("pageerror", lambda e: erros.append(str(e)))
        pg.goto(servidor + "#dev:ana:editor")
        pg.click("#btnItbi")
        expect(pg.get_by_text("MODO TESTE (nada é transmitido)")).to_be_visible()
        pg.get_by_role("button", name=re.compile("Novo processo")).click()
        pg.fill("#itbiFicha", "42802")
        pg.select_option("#itbiEscrevente", "Alessandra")
        pg.set_input_files("#itbiEsc", "tests/fixtures/escritura_casal_5050.pdf")
        pg.set_input_files("#itbiMat", "tests/fixtures/matricula_45678.pdf")
        pg.get_by_role("button", name="Enviar e ler os documentos").click()
        expect(pg.get_by_text("Conferência dos dados lidos")).to_be_visible(timeout=30000)
        conf = pg.locator(".itbi-conf")
        conf.locator("input[type=radio]").first.check()
        assert conf.locator("select").nth(2).input_value() == "Normal"     # sugerido (escritura sem financiamento)
        conf.get_by_placeholder("Ex: Lavrado/Cartório").fill("Lavrado/Cartório")
        pg.screenshot(path="/tmp/itbi_conferencia.png", full_page=True)
        pg.get_by_role("button", name="Concluir conferência").click()
        expect(pg.get_by_text(re.compile("Conferido por ana"))).to_be_visible(timeout=10000)
        pg.get_by_role("button", name="Testar no portal (sem enviar)").click()
        expect(pg.get_by_text(re.compile("Teste concluído"))).to_be_visible(timeout=60000)
        assert pg.get_by_role("button", name="Enviar de verdade").count() == 0   # editor + AUTO_SUBMIT desligado
        pg.get_by_text(re.compile(r"Prints do portal")).click()
        expect(pg.locator(".itbi-prints img").first).to_be_visible(timeout=10000)
        pg.screenshot(path="/tmp/itbi_teste_concluido.png", full_page=True)
        # lista
        pg.get_by_role("button", name="← Lista").click()
        expect(pg.locator(".itbi-tab tbody tr")).to_have_count(1)
        assert not erros, erros
        b.close()


def test_leitor_so_consulta(servidor):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(servidor + "#dev:leo:leitor")
        pg.click("#btnItbi")
        expect(pg.get_by_text(re.compile("Nenhum processo ainda"))).to_be_visible()
        assert pg.get_by_role("button", name=re.compile("Novo processo")).count() == 0
        b.close()


def test_aba_outros_escreventes(servidor):
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        erros = []
        pg.on("pageerror", lambda e: erros.append(str(e)))
        pg.goto(servidor + "#dev:ana:editor")
        pg.click("#btnItbi")
        pg.get_by_role("button", name=re.compile("Novo processo")).click()
        pg.fill("#itbiFicha", "900")
        pg.set_input_files("#itbiEsc", "tests/fixtures/escritura_casal_5050.pdf")
        pg.set_input_files("#itbiMat", "tests/fixtures/matricula_45678.pdf")
        pg.get_by_role("button", name="Enviar e ler os documentos").click()
        expect(pg.get_by_text("Escolha de quem é o ITBI (escrevente).")).to_be_visible()   # obrigatório
        pg.select_option("#itbiEscrevente", "Rafael")
        pg.get_by_role("button", name="Enviar e ler os documentos").click()
        expect(pg.get_by_text("Conferência dos dados lidos")).to_be_visible(timeout=30000)
        pg.evaluate("window.ITBI.outros()")
        expect(pg.get_by_text("ITBI do Rafael e da Daniela")).to_be_visible()
        expect(pg.locator(".itbi-tab td", has_text="Rafael")).to_be_visible()
        pg.screenshot(path="/tmp/itbi_outros.png")
        assert erros == []
        b.close()
