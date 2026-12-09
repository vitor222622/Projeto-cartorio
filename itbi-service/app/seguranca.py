"""Proteção de dados pessoais: criptografia dos arquivos guardados e logs sem CPF/CNPJ/senha."""
import hashlib
import logging
import re

from cryptography.fernet import Fernet, InvalidToken

from .config import cfg

_RE_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_RE_CNPJ = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
_RE_SENHA = re.compile(r"(senha|password|token|authorization)(\W{1,4})(\S+)", re.I)


def mascarar(texto) -> str:
    """Troca CPF/CNPJ por ***.***.***-NN e esconde senhas/tokens. Use em TODO log."""
    t = str(texto)
    t = _RE_CNPJ.sub(lambda m: "**.***.***/****-" + re.sub(r"\D", "", m.group())[-2:], t)
    t = _RE_CPF.sub(lambda m: "***.***.***-" + re.sub(r"\D", "", m.group())[-2:], t)
    t = _RE_SENHA.sub(lambda m: m.group(1) + m.group(2) + "[oculto]", t)
    return t


class FiltroMascara(logging.Filter):
    def filter(self, record):
        try:
            record.msg = mascarar(record.getMessage())
            record.args = ()
        except Exception:  # nunca derruba o log
            pass
        return True


def configurar_logs():
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    h.addFilter(FiltroMascara())
    raiz = logging.getLogger()
    raiz.handlers[:] = [h]
    raiz.setLevel(logging.INFO)


def _fernet():
    if not cfg.DOCS_CHAVE:
        return None
    return Fernet(cfg.DOCS_CHAVE.encode())


def chave_configurada() -> bool:
    return bool(cfg.DOCS_CHAVE)


def cifrar(dados: bytes) -> bytes:
    f = _fernet()
    return f.encrypt(dados) if f else dados


def decifrar(dados: bytes) -> bytes:
    f = _fernet()
    if not f:
        return dados
    try:
        return f.decrypt(dados)
    except InvalidToken:
        # arquivo gravado antes de a chave existir (modo de testes)
        if dados[:5] == b"%PDF-" or dados[:8] == b"\x89PNG\r\n\x1a\n":
            return dados
        raise


def sha256(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def hash_token(token: str) -> str:
    return hashlib.sha256(("itbi:" + token).encode()).hexdigest()[:32]
