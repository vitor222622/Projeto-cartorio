"""Banco de dados (SQLite no volume persistente), estados do processo, histórico e fila de tarefas.

Um único container com um volume em /data basta para o volume de um cartório. Se um dia precisar
de vários workers em máquinas diferentes, troque por PostgreSQL mantendo estas mesmas funções.
"""
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import cfg

# ───────────── estados (guia, seção 5) ─────────────
RECEBIDO = "RECEBIDO"
EXTRAINDO = "EXTRAINDO"
AGUARDANDO_REVISAO = "AGUARDANDO_REVISAO"
VALIDADO = "VALIDADO"
PRONTO_PARA_EXECUTAR = "PRONTO_PARA_EXECUTAR"
EXECUTANDO = "EXECUTANDO"
AGUARDANDO_CONFIRMACAO = "AGUARDANDO_CONFIRMACAO"   # portal preenchido em TESTE; nada foi transmitido
ENVIADO = "ENVIADO"
FALHA = "FALHA"
CANCELADO = "CANCELADO"
AGUARDANDO_INTERVENCAO = "AGUARDANDO_INTERVENCAO"   # CAPTCHA, certificado, MFA, senha do portal: precisa de uma pessoa
VERIFICAR_MANUALMENTE = "VERIFICAR_MANUALMENTE"     # caiu durante o clique em Confirmar: NÃO repetir sem conferir no portal

ROTULOS = {
    RECEBIDO: "Recebido", EXTRAINDO: "Lendo documentos", AGUARDANDO_REVISAO: "Aguardando conferência",
    VALIDADO: "Conferido", PRONTO_PARA_EXECUTAR: "Na fila do portal", EXECUTANDO: "Preenchendo o portal",
    AGUARDANDO_CONFIRMACAO: "Preenchido (teste) — aguardando autorização", ENVIADO: "Enviado à prefeitura",
    FALHA: "Falhou", CANCELADO: "Cancelado", AGUARDANDO_INTERVENCAO: "Precisa de uma pessoa no portal",
    VERIFICAR_MANUALMENTE: "Conferir no portal se foi enviado",
}

TRANSICOES = {
    RECEBIDO: {EXTRAINDO, CANCELADO, FALHA},
    EXTRAINDO: {AGUARDANDO_REVISAO, FALHA, CANCELADO, EXTRAINDO},
    AGUARDANDO_REVISAO: {AGUARDANDO_REVISAO, VALIDADO, EXTRAINDO, CANCELADO},
    VALIDADO: {AGUARDANDO_REVISAO, VALIDADO, PRONTO_PARA_EXECUTAR, EXTRAINDO, CANCELADO, ENVIADO},
    PRONTO_PARA_EXECUTAR: {EXECUTANDO, VALIDADO, CANCELADO},
    EXECUTANDO: {AGUARDANDO_CONFIRMACAO, ENVIADO, FALHA, AGUARDANDO_INTERVENCAO, VERIFICAR_MANUALMENTE, EXECUTANDO},
    AGUARDANDO_CONFIRMACAO: {PRONTO_PARA_EXECUTAR, AGUARDANDO_REVISAO, VALIDADO, CANCELADO, ENVIADO},
    AGUARDANDO_INTERVENCAO: {PRONTO_PARA_EXECUTAR, AGUARDANDO_REVISAO, VALIDADO, CANCELADO, ENVIADO},
    FALHA: {PRONTO_PARA_EXECUTAR, AGUARDANDO_REVISAO, VALIDADO, EXTRAINDO, CANCELADO, ENVIADO},
    VERIFICAR_MANUALMENTE: {ENVIADO, FALHA},
    ENVIADO: set(),
    CANCELADO: set(),
}
ENCERRADOS = {ENVIADO, CANCELADO}

ESQUEMA = """
CREATE TABLE IF NOT EXISTS processos (
  id TEXT PRIMARY KEY,
  ficha TEXT,
  tipo_operacao TEXT,
  estado TEXT NOT NULL,
  criado_por TEXT, criado_em TEXT, atualizado_em TEXT,
  extraido TEXT,          -- JSON: o que a leitura automática achou (com evidências)
  revisado TEXT,          -- JSON: o que a pessoa conferiu/corrigiu (é ISTO que vai para o portal)
  validacao TEXT,         -- JSON: resultado das regras
  revisado_por TEXT, revisado_em TEXT,
  chave TEXT,             -- impressão digital da declaração (evita enviar duas vezes)
  modo TEXT,              -- teste | real
  etapa_portal TEXT,      -- última etapa concluída no portal
  resultado TEXT,         -- JSON: protocolo, mensagens, evidências
  autorizado_por TEXT, autorizado_em TEXT,
  vinculo TEXT,           -- permuta: id do grupo das duas declarações
  escrevente TEXT DEFAULT 'Alessandra'   -- de quem é o ITBI (só Alessandra vai para a planilha)
);
CREATE INDEX IF NOT EXISTS ix_proc_ficha ON processos(ficha);
CREATE INDEX IF NOT EXISTS ix_proc_chave ON processos(chave);
CREATE TABLE IF NOT EXISTS documentos (
  id TEXT PRIMARY KEY, processo_id TEXT NOT NULL, tipo TEXT NOT NULL, descricao TEXT,
  nome TEXT, caminho TEXT, sha256 TEXT, tamanho INTEGER, paginas INTEGER, ocr INTEGER DEFAULT 0, criado_em TEXT, criado_por TEXT
);
CREATE INDEX IF NOT EXISTS ix_doc_proc ON documentos(processo_id);
CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, processo_id TEXT NOT NULL, quando TEXT, usuario TEXT,
  de TEXT, para TEXT, mensagem TEXT
);
CREATE INDEX IF NOT EXISTS ix_ev_proc ON eventos(processo_id);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, processo_id TEXT NOT NULL, tipo TEXT NOT NULL, status TEXT NOT NULL,
  tentativas INTEGER DEFAULT 0, lease_ate REAL DEFAULT 0, erro TEXT, criado_em TEXT, params TEXT
);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs(status);
"""


def agora() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def conectar():
    con = sqlite3.connect(str(cfg.DB_PATH), timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA foreign_keys=ON")
    return con


@contextmanager
def transacao():
    con = conectar()
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def iniciar():
    cfg.preparar_pastas()
    con = conectar()
    try:
        con.executescript(ESQUEMA)
        cols = {r["name"] for r in con.execute("PRAGMA table_info(processos)")}
        if "escrevente" not in cols:   # banco antigo (antes de 11/12/2026): tudo era da Alessandra
            con.execute("ALTER TABLE processos ADD COLUMN escrevente TEXT DEFAULT 'Alessandra'")
            con.execute("UPDATE processos SET escrevente='Alessandra' WHERE escrevente IS NULL OR escrevente=''")
    finally:
        con.close()


def _j(v):
    return json.loads(v) if v else None


def linha_processo(r) -> dict:
    if r is None:
        return None
    d = dict(r)
    for k in ("extraido", "revisado", "validacao", "resultado"):
        d[k] = _j(d.get(k))
    d["rotulo_estado"] = ROTULOS.get(d["estado"], d["estado"])
    return d


class TransicaoInvalida(Exception):
    pass


def novo_id() -> str:
    return uuid.uuid4().hex[:16]


ESCREVENTES = ("Alessandra", "Rafael", "Daniela")
ESCREVENTE_PLANILHA = "Alessandra"     # só o ITBI dela vai para a planilha "Controle de escrituras"


def criar_processo(con, ficha, tipo_operacao, usuario, vinculo=None, escrevente=ESCREVENTE_PLANILHA) -> str:
    pid = novo_id()
    con.execute(
        "INSERT INTO processos (id, ficha, tipo_operacao, estado, criado_por, criado_em, atualizado_em, vinculo, escrevente) VALUES (?,?,?,?,?,?,?,?,?)",
        (pid, ficha or "", tipo_operacao or "", RECEBIDO, usuario, agora(), agora(), vinculo, escrevente),
    )
    registrar(con, pid, usuario, None, RECEBIDO, "Processo aberto")
    return pid


def registrar(con, pid, usuario, de, para, mensagem):
    from .seguranca import mascarar
    con.execute(
        "INSERT INTO eventos (processo_id, quando, usuario, de, para, mensagem) VALUES (?,?,?,?,?,?)",
        (pid, agora(), usuario or "sistema", de, para, mascarar(mensagem or "")[:2000]),
    )


def mudar_estado(con, pid, novo, usuario, mensagem, **campos):
    r = con.execute("SELECT estado FROM processos WHERE id=?", (pid,)).fetchone()
    if not r:
        raise TransicaoInvalida("Processo não encontrado.")
    atual = r["estado"]
    if novo not in TRANSICOES.get(atual, set()):
        raise TransicaoInvalida(f"Não é possível passar de {ROTULOS.get(atual, atual)} para {ROTULOS.get(novo, novo)}.")
    sets, vals = ["estado=?", "atualizado_em=?"], [novo, agora()]
    for k, v in campos.items():
        sets.append(f"{k}=?")
        vals.append(json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
    vals.append(pid)
    con.execute(f"UPDATE processos SET {', '.join(sets)} WHERE id=?", vals)
    registrar(con, pid, usuario, atual, novo, mensagem)
    return atual


def atualizar(con, pid, **campos):
    sets, vals = ["atualizado_em=?"], [agora()]
    for k, v in campos.items():
        sets.append(f"{k}=?")
        vals.append(json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
    vals.append(pid)
    con.execute(f"UPDATE processos SET {', '.join(sets)} WHERE id=?", vals)


def obter(con, pid) -> dict:
    return linha_processo(con.execute("SELECT * FROM processos WHERE id=?", (pid,)).fetchone())


def eventos(con, pid):
    return [dict(r) for r in con.execute("SELECT quando, usuario, de, para, mensagem FROM eventos WHERE processo_id=? ORDER BY id", (pid,))]


def documentos(con, pid):
    return [dict(r) for r in con.execute(
        "SELECT id, tipo, descricao, nome, sha256, tamanho, paginas, ocr, criado_em, criado_por FROM documentos WHERE processo_id=? ORDER BY criado_em",
        (pid,))]


# ───────────── fila de tarefas (com "lease": se o worker cair, a tarefa volta sozinha) ─────────────
def enfileirar(con, pid, tipo, params=None) -> str:
    ja = con.execute("SELECT id FROM jobs WHERE processo_id=? AND tipo=? AND status IN ('pendente','rodando')", (pid, tipo)).fetchone()
    if ja:
        return ja["id"]                   # não duplica tarefa igual
    jid = novo_id()
    con.execute("INSERT INTO jobs (id, processo_id, tipo, status, criado_em, params) VALUES (?,?,?,?,?,?)",
                (jid, pid, tipo, "pendente", agora(), json.dumps(params or {})))
    return jid


def pegar_job():
    """Pega a próxima tarefa pendente — ou uma 'rodando' cujo worker sumiu (lease vencido)."""
    with transacao() as con:
        r = con.execute(
            "SELECT * FROM jobs WHERE status='pendente' OR (status='rodando' AND lease_ate < ?) ORDER BY criado_em LIMIT 1",
            (time.time(),)).fetchone()
        if not r:
            return None
        retomada = r["status"] == "rodando"
        con.execute("UPDATE jobs SET status='rodando', tentativas=tentativas+1, lease_ate=? WHERE id=?",
                    (time.time() + cfg.LEASE_S, r["id"]))
        d = dict(r)
        d["tentativas"] += 1
        d["retomada"] = retomada
        d["params"] = _j(d.get("params")) or {}
        return d


def renovar_lease(jid):
    con = conectar()
    try:
        con.execute("UPDATE jobs SET lease_ate=? WHERE id=? AND status='rodando'", (time.time() + cfg.LEASE_S, jid))
    finally:
        con.close()


def finalizar_job(jid, status, erro=None):
    con = conectar()
    try:
        con.execute("UPDATE jobs SET status=?, erro=?, lease_ate=0 WHERE id=?", (status, (erro or "")[:2000], jid))
        r = con.execute("SELECT params FROM jobs WHERE id=?", (jid,)).fetchone()
        if r and r["params"] and '"tk"' in r["params"]:          # o login guardado só serve para este envio
            pr = json.loads(r["params"]); pr.pop("tk", None)
            con.execute("UPDATE jobs SET params=? WHERE id=?", (json.dumps(pr), jid))
    finally:
        con.close()
