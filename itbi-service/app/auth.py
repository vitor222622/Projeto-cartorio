"""Login: o serviço NÃO tem usuários próprios. Ele confere o mesmo login do site perguntando ao
Apps Script (ação 'quem_sou'). Assim perfis (admin/editor/leitor), desativação e troca de senha
continuam valendo aqui automaticamente."""
import threading
import time

import requests

from .config import cfg
from .seguranca import hash_token

_cache, _trava = {}, threading.Lock()
CACHE_S = 300
_contagem = {}


class NaoAutorizado(Exception):
    def __init__(self, msg, code="auth"):
        super().__init__(msg)
        self.code = code


def _perguntar_apps_script(token):
    if not cfg.APPS_SCRIPT_URL:
        raise NaoAutorizado("APPS_SCRIPT_URL não configurada no serviço.", "config")
    try:
        r = requests.post(cfg.APPS_SCRIPT_URL, data=('{"action":"quem_sou","token":%s}' % _json_str(token)).encode(),
                          headers={"Content-Type": "text/plain;charset=utf-8"}, timeout=20, allow_redirects=True)
        j = r.json()
    except Exception:
        raise NaoAutorizado("Não consegui confirmar o login com o Apps Script. Tente de novo.", "rede")
    if not j.get("ok"):
        if j.get("code") == "bad_request":
            raise NaoAutorizado("O Code.gs precisa ser atualizado (ação quem_sou) e republicado.", "config")
        raise NaoAutorizado(j.get("message") or "Sessão expirada. Entre de novo.", j.get("code") or "auth")
    return j["usuario"]


def _json_str(s):
    import json
    return json.dumps(str(s))


def usuario_do_token(token: str) -> dict:
    token = (token or "").strip()
    if not token:
        raise NaoAutorizado("Faça login no site.")
    if cfg.AUTH_MODO == "dev":       # SÓ testes locais: token "dev:<usuario>:<perfil>"
        partes = token.split(":")
        if len(partes) == 3 and partes[0] == "dev":
            return {"usuario": partes[1], "nome": partes[1].title(), "perfil": partes[2], "ativo": True}
        raise NaoAutorizado("Token de teste inválido.")
    h = hash_token(token)
    agora = time.time()
    with _trava:
        c = _cache.get(h)
        if c and c[0] > agora:
            return c[1]
    u = _perguntar_apps_script(token)
    with _trava:
        _cache[h] = (agora + CACHE_S, u)
        if len(_cache) > 2000:
            for k in [k for k, v in _cache.items() if v[0] < agora]:
                _cache.pop(k, None)
    return u


def limite_de_pedidos(usuario: str) -> bool:
    """True se ainda pode; False se passou de RATE_LIMIT_MIN pedidos no último minuto."""
    minuto = int(time.time() // 60)
    with _trava:
        k = (usuario, minuto)
        _contagem[k] = _contagem.get(k, 0) + 1
        for kk in [kk for kk in _contagem if kk[1] < minuto - 1]:
            _contagem.pop(kk, None)
        return _contagem[k] <= cfg.RATE_LIMIT_MIN
