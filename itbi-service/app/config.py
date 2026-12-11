"""Configuração do serviço ITBI — tudo vem de variáveis de ambiente (nunca do código).

Veja a lista completa e explicada em GUIA_ITBI.md (seção 3).
"""
import os
from pathlib import Path


def _bool(nome, padrao=False):
    v = os.environ.get(nome)
    if v is None:
        return padrao
    return v.strip().lower() in ("1", "true", "sim", "yes", "on")


def _int(nome, padrao):
    try:
        return int(os.environ.get(nome, padrao))
    except (TypeError, ValueError):
        return padrao


def carregar_env_arquivo(caminho=None):
    """Lê um arquivo .env (CHAVE=valor por linha) sem sobrescrever o que já está no ambiente."""
    caminho = Path(caminho or os.environ.get("ITBI_ENV") or Path(__file__).resolve().parents[1] / ".env")
    if not caminho.exists():
        return None
    for linha in caminho.read_text(encoding="utf-8-sig").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        k, v = linha.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return caminho


carregar_env_arquivo()


class Config:
    def __init__(self):
        self.recarregar()

    def recarregar(self):
        e = os.environ
        # ── onde ficam os dados (no Railway: o volume montado em /data) ──
        self.DATA_DIR = Path(e.get("DATA_DIR", "./dados")).resolve()
        self.DB_PATH = self.DATA_DIR / "itbi.sqlite3"
        self.DOCS_DIR = self.DATA_DIR / "documentos"
        self.EVID_DIR = self.DATA_DIR / "evidencias"

        # ── chave para criptografar PDFs e evidências guardados (Fernet, base64 de 32 bytes) ──
        self.DOCS_CHAVE = e.get("DOCS_CHAVE", "")

        # ── login: o serviço confere o token do site perguntando ao Apps Script (ação quem_sou) ──
        self.APPS_SCRIPT_URL = e.get("APPS_SCRIPT_URL", "")
        self.AUTH_MODO = e.get("AUTH_MODO", "apps_script")      # apps_script | dev (só para testes locais)
        self.SITE_ORIGEM = e.get("SITE_ORIGEM", "")             # ex.: https://seu-usuario.github.io  (CORS)

        # ── portal da prefeitura ──
        self.PORTAL_URL = e.get("PORTAL_URL", "https://equiplano.toledo.pr.gov.br:7443/contribuinte/#/")
        self.PORTAL_USUARIO = e.get("PORTAL_USUARIO", "")       # CPF/CNPJ de acesso ao portal
        self.PORTAL_SENHA = e.get("PORTAL_SENHA", "")
        self.PORTAL_SELETORES = e.get("PORTAL_SELETORES", "")   # caminho de um JSON que substitui app/portal/seletores.json
        self.PORTAL_TIMEOUT_MS = _int("PORTAL_TIMEOUT_MS", 30000)
        self.PORTAL_HEADLESS = _bool("PORTAL_HEADLESS", True)
        # liga/desliga sem reiniciar: o arquivo navegador_invisivel.ligado (criado pelos .bat da pasta windows)
        self.ARQ_INVISIVEL = Path(__file__).resolve().parents[1] / "navegador_invisivel.ligado"

        # ── imóvel RURAL: Protocolo › Abertura de Processos (valores fixos do cartório; mude no .env se precisar) ──
        self.RURAL_ASSUNTO = e.get("RURAL_ASSUNTO", "Solicitação Depto da Receita")
        self.RURAL_DESCRICAO = e.get("RURAL_DESCRICAO", "Solicitação de guia de ITBI")
        self.RURAL_REQUERENTE_DOC = e.get("RURAL_REQUERENTE_DOC", "78.115.458/0001-83")
        self.CND_REQUERENTE_NOME = e.get("CND_REQUERENTE_NOME", "1 TABELIONATO DE NOTAS DE TOLEDO")
        self.CND_FINALIDADE = e.get("CND_FINALIDADE", "VERIFICAÇÃO")
        self.RURAL_CONTATO_NOME = e.get("RURAL_CONTATO_NOME", "1 Tabelionato de Notas")
        self.RURAL_CONTATO_TELEFONE = e.get("RURAL_CONTATO_TELEFONE", "(45) 3 2521-902")
        self.RURAL_CONTATO_EMAIL = e.get("RURAL_CONTATO_EMAIL", "1notastoledo@gmail.com")
        self.RURAL_CONTATO_CELULAR = e.get("RURAL_CONTATO_CELULAR", "(45) 9 8415-1405")

        # ── política de envio (o padrão é SEGURO: nada é transmitido de verdade) ──
        self.AUTO_SUBMIT = _bool("AUTO_SUBMIT", False)          # sem isto, "Confirmar Declaração" NUNCA é clicado
        self.PERMUTA_ENVIO_LIBERADO = _bool("PERMUTA_ENVIO_LIBERADO", False)   # permuta real fica travada até a regra ser confirmada
        self.MODO_PORTAL = e.get("MODO_PORTAL", "portal")       # portal | simulacao (não abre navegador; só valida o roteiro)

        # ── limites ──
        self.MAX_ARQUIVO_MB = _int("MAX_ARQUIVO_MB", 25)
        self.MAX_PAGINAS_OCR = _int("MAX_PAGINAS_OCR", 40)
        self.RATE_LIMIT_MIN = _int("RATE_LIMIT_MIN", 120)       # pedidos por minuto por login
        self.WORKER_EMBUTIDO = _bool("WORKER_EMBUTIDO", True)   # o worker roda junto com a API (1 container)
        self.WORKER_INTERVALO_S = float(e.get("WORKER_INTERVALO_S", "2"))
        self.LEASE_S = _int("LEASE_S", 600)                     # job sem sinal de vida por 10 min volta para a fila
        self.MAX_TENTATIVAS = _int("MAX_TENTATIVAS", 3)
        self.CONSULTA_GUIA_HORAS = _int("CONSULTA_GUIA_HORAS", 3)
        self.DUPLICADA_DIAS = _int("DUPLICADA_DIAS", 120)   # declaração do mesmo imóvel feita há menos que isso = já pedido (0 = não confere)    # de quanto em quanto tempo o robô olha se a guia saiu (0 = desliga)
        self.RETER_DIAS = _int("RETER_DIAS", 180)               # documentos de processos encerrados são apagados depois disso

        self.MODO_LOCAL = _bool("MODO_LOCAL", False)         # rodando num computador do cartório
        self.TESSERACT_CMD = e.get("TESSERACT_CMD", "")       # Windows: caminho do tesseract.exe
        self.VERSAO = "1.1.0"

    def preparar_pastas(self):
        for p in (self.DATA_DIR, self.DOCS_DIR, self.EVID_DIR):
            p.mkdir(parents=True, exist_ok=True)


cfg = Config()
