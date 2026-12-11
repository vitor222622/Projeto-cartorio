"""Guarda os PDFs originais (criptografados) e as evidências (prints do portal). Os originais nunca são alterados."""
import re
import shutil
import tempfile
from pathlib import Path

from . import db
from .config import cfg
from .seguranca import cifrar, decifrar, sha256

TIPOS_DOC = {"matricula": "Matrícula", "escritura": "Escritura", "anexo": "Anexo adicional", "guia": "Guia de pagamento do ITBI"}


class ArquivoInvalido(Exception):
    pass


def validar_pdf(dados: bytes, nome: str):
    if not dados:
        raise ArquivoInvalido(f"O arquivo {nome} está vazio.")
    if len(dados) > cfg.MAX_ARQUIVO_MB * 1024 * 1024:
        raise ArquivoInvalido(f"O arquivo {nome} passa de {cfg.MAX_ARQUIVO_MB} MB.")
    if dados[:5] != b"%PDF-":
        raise ArquivoInvalido(f"O arquivo {nome} não é um PDF.")


def nome_seguro(nome: str) -> str:
    base = re.sub(r"[^\w.\- ]+", "_", Path(nome or "documento.pdf").name)[:120].strip() or "documento.pdf"
    return base if base.lower().endswith(".pdf") else base + ".pdf"


def salvar_documento(con, pid, tipo, nome, dados, usuario, descricao=""):
    if tipo not in TIPOS_DOC:
        raise ArquivoInvalido("Tipo de documento inválido.")
    validar_pdf(dados, nome)
    did = db.novo_id()
    pasta = cfg.DOCS_DIR / pid
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / f"{did}.bin"
    caminho.write_bytes(cifrar(dados))
    con.execute(
        "INSERT INTO documentos (id, processo_id, tipo, descricao, nome, caminho, sha256, tamanho, criado_em, criado_por) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (did, pid, tipo, descricao or TIPOS_DOC[tipo], nome_seguro(nome), str(caminho), sha256(dados), len(dados), db.agora(), usuario),
    )
    db.registrar(con, pid, usuario, None, None, f"Documento recebido: {TIPOS_DOC[tipo]} ({nome_seguro(nome)}, {len(dados) // 1024} KB)")
    return did


def ler_documento(con, pid, did) -> tuple:
    r = con.execute("SELECT * FROM documentos WHERE id=? AND processo_id=?", (did, pid)).fetchone()
    if not r:
        raise FileNotFoundError(did)
    return dict(r), decifrar(Path(r["caminho"]).read_bytes())


def copia_temporaria(con, pid, did) -> Path:
    """Arquivo decifrado temporário (para o OCR ou para anexar no portal). Apague com apagar_temporarios()."""
    meta, dados = ler_documento(con, pid, did)
    pasta = Path(tempfile.mkdtemp(prefix="itbi_"))
    destino = pasta / meta["nome"]
    destino.write_bytes(dados)
    return destino


def apagar_temporario(caminho: Path):
    try:
        shutil.rmtree(Path(caminho).parent, ignore_errors=True)
    except Exception:
        pass


def pasta_evidencias(pid) -> Path:
    p = cfg.EVID_DIR / pid
    p.mkdir(parents=True, exist_ok=True)
    return p


def salvar_evidencia(pid, nome, dados: bytes) -> str:
    nome = re.sub(r"[^\w.\-]+", "_", nome)
    (pasta_evidencias(pid) / nome).write_bytes(cifrar(dados))
    return nome


def ler_evidencia(pid, nome) -> bytes:
    nome = Path(nome).name
    return decifrar((cfg.EVID_DIR / pid / nome).read_bytes())


def listar_evidencias(pid):
    p = cfg.EVID_DIR / pid
    return sorted(x.name for x in p.iterdir()) if p.exists() else []


def apagar_evidencias(pid):
    shutil.rmtree(cfg.EVID_DIR / pid, ignore_errors=True)


def apagar_processo_arquivos(pid):
    shutil.rmtree(cfg.DOCS_DIR / pid, ignore_errors=True)
    shutil.rmtree(cfg.EVID_DIR / pid, ignore_errors=True)
