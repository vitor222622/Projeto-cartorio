import os
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
FIX = RAIZ / "tests" / "fixtures"


class _Quieto(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope="session")
def portal_url():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quieto, directory=str(RAIZ / "tests" / "portal_simulado")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/index.html"
    srv.shutdown()


@pytest.fixture(scope="session", autouse=True)
def documentos():
    if not (FIX / "matricula_modelo_real_escaneada.pdf").exists():
        sys.path.insert(0, str(RAIZ / "tests"))
        import gerar_documentos
        gerar_documentos.gerar(FIX)
    return FIX


@pytest.fixture()
def ambiente(tmp_path, portal_url, monkeypatch):
    env = dict(DATA_DIR=str(tmp_path / "dados"), AUTH_MODO="dev", WORKER_EMBUTIDO="0", DOCS_CHAVE=Fernet.generate_key().decode(),
               PORTAL_URL=portal_url + "#/", PORTAL_USUARIO="12345678909", PORTAL_SENHA="senha-teste", PORTAL_TIMEOUT_MS="5000",
               AUTO_SUBMIT="false", MODO_PORTAL="portal", MAX_TENTATIVAS="2", SITE_ORIGEM="http://127.0.0.1:8080")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from app.config import cfg
    cfg.recarregar()
    yield cfg
    cfg.recarregar()
