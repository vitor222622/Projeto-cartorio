"""Worker: executa as tarefas da fila em segundo plano (leitura dos documentos e preenchimento do portal).

Retomada e duplicidade:
  - tarefa cujo worker caiu volta sozinha para a fila (lease);
  - se caiu DURANTE o clique em "Confirmar Declaração", o processo vai para VERIFICAR_MANUALMENTE
    e NUNCA é repetido automaticamente (não dá para saber se a prefeitura recebeu);
  - na permuta, declaração já enviada não é enviada de novo na retomada;
  - antes de um envio real, procura outro processo já enviado com a mesma impressão digital.
"""
import logging
import threading
import time
from pathlib import Path
import traceback

from . import armazenamento, db, regras
from .config import cfg
from .extracao.extrator import ler_documentos, montar_proposta
from .portal.automacao import (DivergenciaPortal, ElementoNaoEncontrado, ErroPortal, ExecutorPortal,
                               IntervencaoNecessaria, carregar_seletores, roteiro_simulado)
from .seguranca import mascarar

log = logging.getLogger("itbi.worker")
_parar = threading.Event()


def _ultimo_doc(docs, tipo):
    xs = [d for d in docs if d["tipo"] == tipo]
    return xs[-1] if xs else None


# ───────────── leitura dos documentos ─────────────
def tarefa_extrair(job):
    pid = job["processo_id"]
    con = db.conectar()
    temps = []
    try:
        p = db.obter(con, pid)
        if p["estado"] != db.EXTRAINDO:
            db.mudar_estado(con, pid, db.EXTRAINDO, "sistema", "Lendo matrícula e escritura")
        docs = db.documentos(con, pid)
        de, dm = _ultimo_doc(docs, "escritura"), _ultimo_doc(docs, "matricula")
        ce = armazenamento.copia_temporaria(con, pid, de["id"]) if de else None
        cm = armazenamento.copia_temporaria(con, pid, dm["id"]) if dm else None
        temps = [x for x in (ce, cm) if x]
        esc, mat, info = ler_documentos(ce, cm)
        for d, n, o in ((de, info["escritura"], info["ocr_escritura"]), (dm, info["matricula"], info["ocr_matricula"])):
            if d:
                con.execute("UPDATE documentos SET paginas=?, ocr=? WHERE id=?", (n, int(o), d["id"]))
        if esc.get("erro"):
            db.mudar_estado(con, pid, db.FALHA, "sistema", esc["erro"], extraido={"escritura": esc, "matricula": mat, "paginas": info})
            return
        proposta = montar_proposta(esc, mat)
        ev = proposta.pop("_evidencias", {})
        extraido = {"escritura": esc, "matricula": mat, "paginas": info, "evidencias": ev}
        validacao = regras.validar(proposta, extraido, db.documentos(con, pid))
        tipo = proposta.get("tipo_operacao") or ""
        db.mudar_estado(con, pid, db.AGUARDANDO_REVISAO, "sistema",
                        f"Leitura concluída ({info['escritura']} pág. de escritura, {info['matricula']} pág. de matrícula"
                        f"{', com OCR' if info['ocr_escritura'] or info['ocr_matricula'] else ''}). Confira os dados.",
                        extraido=extraido, revisado=proposta, validacao=validacao, tipo_operacao=tipo, revisado_por=None, revisado_em=None)
    finally:
        con.close()
        for t in temps:
            armazenamento.apagar_temporario(t)


# ───────────── portal ─────────────
def _vendedores_esperados(dados, i):
    if dados.get("tipo_operacao") == "permuta":
        outra = dados["declaracoes"][1 - i]
        return [c["nome"] for c in outra.get("compradores", [])]
    return [v.get("nome") for v in dados.get("vendedores") or [] if v.get("nome")]


def _anexos(con, pid):
    out = []
    nomes = {"escritura": "Escritura", "matricula": "Matrícula atualizada"}
    docs = db.documentos(con, pid)
    escolhidos = [d for t in ("escritura", "matricula") for d in [_ultimo_doc(docs, t)] if d] + [d for d in docs if d["tipo"] == "anexo"]
    for d in escolhidos:
        out.append((armazenamento.copia_temporaria(con, pid, d["id"]), nomes.get(d["tipo"]) or d.get("descricao") or "Anexo"))
    return out


def _duplicada(con, pid, chave_decl):
    r = con.execute("SELECT id, estado FROM processos WHERE id<>? AND estado IN (?,?) AND chave LIKE ?",
                    (pid, db.ENVIADO, db.VERIFICAR_MANUALMENTE, f"%{chave_decl}%")).fetchone()
    return dict(r) if r else None


def tarefa_executar(job):
    pid = job["processo_id"]
    modo = job["params"].get("modo", "teste")
    enviar = modo == "real"
    con = db.conectar()
    anexos = []
    try:
        p = db.obter(con, pid)
        # retomada depois de queda
        if p["estado"] == db.EXECUTANDO:          # só acontece se a tentativa anterior foi interrompida
            if (p.get("etapa_portal") or "").endswith("confirmando"):
                db.mudar_estado(con, pid, db.VERIFICAR_MANUALMENTE, "sistema",
                                "O sistema caiu durante o envio. ABRA o portal e confira se a declaração foi registrada antes de qualquer nova tentativa.")
                return
            db.registrar(con, pid, "sistema", None, None, "Retomando a execução depois de uma interrupção (nada tinha sido confirmado).")
        elif p["estado"] != db.PRONTO_PARA_EXECUTAR:
            log.info("processo %s não está pronto (%s); tarefa ignorada", pid, p["estado"])
            return
        else:
            db.mudar_estado(con, pid, db.EXECUTANDO, "sistema", f"Iniciando no portal — modo {'REAL (envio definitivo)' if enviar else 'TESTE (sem enviar)'}")
        dados = p["revisado"]
        if enviar:
            ok, motivo = regras.pode_enviar_real(dados)
            if not ok or not p.get("autorizado_por"):
                db.mudar_estado(con, pid, db.FALHA, "sistema", motivo or "Envio real sem autorização registrada.")
                return
        resultado = p.get("resultado") or {}
        res_decls = resultado.get("declaracoes") or [{} for _ in dados["declaracoes"]]
        anexos = _anexos(con, pid)

        def etapa(i):
            return lambda nome: (db.atualizar(con, pid, etapa_portal=f"{i}:{nome}"), db.renovar_lease(job["id"]))

        def aviso(msg):
            db.registrar(con, pid, "robô", None, None, msg)

        def evid(nome, png):
            armazenamento.salvar_evidencia(pid, nome, png)

        if cfg.MODO_PORTAL == "simulacao":
            for i, d in enumerate(dados["declaracoes"]):
                res_decls[i] = roteiro_simulado(d, anexos, False)
                for passo in res_decls[i]["relatorio"]:
                    aviso("[simulação] " + passo["mensagem"])
            db.mudar_estado(con, pid, db.AGUARDANDO_CONFIRMACAO, "sistema", "Simulação concluída (nenhum navegador foi aberto).",
                            resultado={"declaracoes": res_decls, "modo": "simulacao"}, modo="teste")
            return
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            from .portal.automacao import abrir_navegador
            nav = abrir_navegador(pw, cfg.PORTAL_HEADLESS or cfg.ARQ_INVISIVEL.exists())
            ctx = nav.new_context(viewport={"width": 1400, "height": 1000}, locale="pt-BR")   # sessão isolada por processo
            page = ctx.new_page()
            logado = False
            try:
                for i, d in enumerate(dados["declaracoes"]):
                    if res_decls[i].get("enviado"):
                        aviso(f"Declaração {i + 1} já foi enviada antes (protocolo {res_decls[i].get('protocolo') or '?'}): não repito.")
                        continue
                    if enviar:
                        dup = _duplicada(con, pid, regras.chave_declaracao(d, dados["tipo_operacao"]))
                        if dup:
                            raise DivergenciaPortal(f"Já existe o processo {dup['id']} ({dup['estado']}) com esta mesma declaração. Envio bloqueado para não duplicar.")
                    ex = ExecutorPortal(page, carregar_seletores(), evidencia=evid, etapa=etapa(i), aviso=aviso)
                    r = ex.executar(d, anexos, _vendedores_esperados(dados, i), enviar=enviar, ja_logado=logado)
                    logado = True
                    res_decls[i] = {k: v for k, v in r.items() if k != "relatorio"}
                    db.atualizar(con, pid, resultado={"declaracoes": res_decls, "modo": modo})
            finally:
                ctx.close()
                nav.close()
        if enviar:
            protos = ", ".join(x.get("protocolo") or "(sem número na tela)" for x in res_decls)
            db.mudar_estado(con, pid, db.ENVIADO, "sistema", f"Enviado à prefeitura. Protocolo(s): {protos}",
                            resultado={"declaracoes": res_decls, "modo": modo}, modo="real", etapa_portal="fim")
            _protocolo_na_ficha(con, pid, p.get("ficha"), res_decls, job)
        else:
            db.mudar_estado(con, pid, db.AGUARDANDO_CONFIRMACAO, "sistema",
                            "TESTE concluído: portal preenchido e conferido, 'Confirmar Declaração' NÃO foi clicado. Veja os prints.",
                            resultado={"declaracoes": res_decls, "modo": modo}, modo="teste", etapa_portal="fim")
    except IntervencaoNecessaria as e:
        db.mudar_estado(con, pid, db.AGUARDANDO_INTERVENCAO, "sistema", str(e))
    except (DivergenciaPortal, ElementoNaoEncontrado) as e:
        db.mudar_estado(con, pid, db.FALHA, "sistema", str(e))
    except Exception as e:
        p = db.obter(con, pid)
        if (p.get("etapa_portal") or "").endswith("confirmando"):
            db.mudar_estado(con, pid, db.VERIFICAR_MANUALMENTE, "sistema",
                            f"Erro logo depois de clicar em Confirmar ({mascarar(e)}). Confira no portal se foi registrada.")
        elif isinstance(e, ErroPortal) and job["tentativas"] < cfg.MAX_TENTATIVAS:
            db.registrar(con, pid, "sistema", None, None, f"Falha temporária no portal ({mascarar(e)}). Nova tentativa automática.")
            raise   # volta para a fila
        else:
            log.error("execução falhou: %s", mascarar(traceback.format_exc()))
            db.mudar_estado(con, pid, db.FALHA, "sistema", f"Falha no portal: {mascarar(e)}")
    finally:
        con.close()
        for caminho, _ in anexos:
            armazenamento.apagar_temporario(caminho)


def _protocolo_na_ficha(con, pid, ficha, res_decls, job):
    from . import planilha, seguranca
    esc = (db.obter(con, pid) or {}).get("escrevente") or db.ESCREVENTE_PLANILHA
    if esc != db.ESCREVENTE_PLANILHA:
        db.registrar(con, pid, "robô", None, None, f"ITBI de {esc}: o protocolo fica guardado aqui (aba 'ITBI de outros escreventes'), não vai para a planilha.")
        return
    protos = [x.get("protocolo") for x in res_decls if x.get("protocolo")]
    if len(res_decls) != 1 or len(protos) != 1:
        db.registrar(con, pid, "robô", None, None, "Mais de uma declaração (ou protocolo não lido): coloque o(s) protocolo(s) na ficha à mão.")
        return
    tk = ""
    try:
        if job["params"].get("tk"):
            tk = seguranca.decifrar(job["params"]["tk"].encode()).decode()
    except Exception:
        tk = ""
    ok, msg = planilha.gravar_protocolo(tk, ficha, protos[0])
    db.registrar(con, pid, "robô", None, None, msg)
    res = db.obter(con, pid).get("resultado") or {}
    res["ficha_atualizada"] = ok
    db.atualizar(con, pid, resultado=res)


def _protocolo_unico(p):
    protos = [x.get("protocolo") for x in (p.get("resultado") or {}).get("declaracoes") or [] if x.get("protocolo")]
    return protos[0] if len(protos) == 1 else None


def _eh_rural(p):
    decls = (p.get("revisado") or {}).get("declaracoes") or []
    return any((d.get("imovel") or {}).get("cadastro") == "Imóvel rural" for d in decls)


def tarefa_consultar_guia(job):
    """Olha no portal se a guia saiu. Se saiu, baixa e anexa no processo. Só LÊ o portal."""
    pid = job["processo_id"]
    con = db.conectar()
    try:
        p = db.obter(con, pid)
        proto = _protocolo_unico(p) if p else None
        if not p or p["estado"] != db.ENVIADO or not proto:
            return
        rural = _eh_rural(p)
        if any(d["tipo"] == "guia" for d in db.documentos(con, pid)):
            return
        if cfg.MODO_PORTAL == "simulacao":
            return
        from playwright.sync_api import sync_playwright
        from .portal.automacao import abrir_navegador
        evid = lambda nome, png: armazenamento.salvar_evidencia(pid, "guia_" + nome, png)
        with sync_playwright() as pw:
            nav = abrir_navegador(pw, cfg.PORTAL_HEADLESS or cfg.ARQ_INVISIVEL.exists())
            ctx = nav.new_context(viewport={"width": 1400, "height": 1000}, locale="pt-BR", accept_downloads=True)
            try:
                ex = ExecutorPortal(ctx.new_page(), carregar_seletores(), evidencia=evid, aviso=lambda m: None)
                r = (ex.consultar_processo_rural(proto, [cfg.RURAL_REQUERENTE_DOC, cfg.PORTAL_USUARIO]) if rural else ex.consultar_guia(proto))
            finally:
                ctx.close()
                nav.close()
        res = p.get("resultado") or {}
        antes = (res.get("consulta_guia") or {}).get("situacao")
        res["consulta_guia"] = {"situacao": r["situacao"], "justificativa": r["justificativa"], "observacoes": r["observacoes"], "quando": db.agora()}
        db.atualizar(con, pid, resultado=res)
        if r.get("guia_pdf"):
            with db.transacao() as c2:
                armazenamento.salvar_documento(c2, pid, "guia", f"guia_itbi_{proto}.pdf", r["guia_pdf"], "robô", "Guia de pagamento do ITBI (baixada do portal)")
                db.registrar(c2, pid, "robô", None, None, f"Guia emitida ({r['situacao'] or 'Deferido'}): baixei do portal e anexei aqui.")
        elif norm_situacao(r["situacao"]) == "DEFERIDO" or r.get("guia_no_portal"):
            onde = "Protocolo › Pesquisa de Processos" if rural else "ITBI Online › Pesquisa"
            if not (res.get("consulta_guia") or {}).get("avisou_baixar"):
                db.registrar(con, pid, "robô", None, None, f"A guia saiu, mas não consegui baixar sozinho. Baixe no portal ({onde}) e anexe aqui.")
                res["consulta_guia"]["avisou_baixar"] = True
                db.atualizar(con, pid, resultado=res)
        elif r["situacao"] != antes:
            extra = f" Motivo: {r['justificativa']}" if r["justificativa"] else ""
            db.registrar(con, pid, "robô", None, None, f"Situação na prefeitura: {r['situacao'] or '?'}.{extra}")
    finally:
        con.close()


def norm_situacao(s):
    from .extracao.util import norm
    return norm(s or "").strip()


def agendar_consultas_guia():
    """Põe na fila a consulta dos processos enviados que ainda não têm guia (dias úteis, 8h–18h)."""
    from datetime import datetime
    agora = datetime.now()
    if agora.weekday() >= 5 or not (8 <= agora.hour < 18):
        return 0
    n = 0
    with db.transacao() as con:
        for r in con.execute("SELECT * FROM processos WHERE estado=?", (db.ENVIADO,)).fetchall():
            p = db.linha_processo(r)
            if not _protocolo_unico(p):
                continue
            cg = (p.get("resultado") or {}).get("consulta_guia") or {}
            if norm_situacao(cg.get("situacao")) in ("INDEFERIDO", "CONCLUIDO") or cg.get("avisou_baixar"):
                continue      # indeferida / concluída / guia já avisada: para de olhar até alguém resolver
            if con.execute("SELECT 1 FROM documentos WHERE processo_id=? AND tipo='guia'", (p["id"],)).fetchone():
                continue
            db.enfileirar(con, p["id"], "consultar_guia")
            n += 1
    return n


TAREFAS = {"extrair": tarefa_extrair, "executar": tarefa_executar, "consultar_guia": tarefa_consultar_guia}


def rodar_um():
    job = db.pegar_job()
    if not job:
        return False
    try:
        TAREFAS[job["tipo"]](job)
        db.finalizar_job(job["id"], "feito")
    except Exception as e:
        if isinstance(e, ErroPortal) and job["tentativas"] < cfg.MAX_TENTATIVAS:
            con = db.conectar()
            try:
                con.execute("UPDATE jobs SET status='pendente', lease_ate=0, erro=? WHERE id=?", (mascarar(e)[:500], job["id"]))
            finally:
                con.close()
        else:
            log.error("tarefa %s falhou: %s", job["tipo"], mascarar(traceback.format_exc()))
            db.finalizar_job(job["id"], "falhou", mascarar(e))
            if job["tipo"] == "extrair":
                with db.transacao() as con:
                    try:
                        db.mudar_estado(con, job["processo_id"], db.FALHA, "sistema", f"Não consegui ler os documentos: {mascarar(e)}")
                    except db.TransicaoInvalida:
                        pass
    return True


def limpar_antigos():
    """LGPD: apaga PDFs e prints de processos encerrados há mais de RETER_DIAS (o histórico/eventos fica)."""
    from datetime import datetime, timedelta
    corte = (datetime.now() - timedelta(days=cfg.RETER_DIAS)).isoformat()
    con = db.conectar()
    try:
        for r in con.execute("SELECT id FROM processos WHERE estado IN (?,?) AND atualizado_em < ?", (db.ENVIADO, db.CANCELADO, corte)).fetchall():
            docs = con.execute("SELECT id, caminho FROM documentos WHERE processo_id=? AND caminho<>'' AND tipo<>'guia'", (r["id"],)).fetchall()
            if docs:     # a guia de pagamento fica; o resto (escritura, matrícula, prints) sai
                for d in docs:
                    try:
                        Path(d["caminho"]).unlink(missing_ok=True)
                    except OSError:
                        pass
                armazenamento.apagar_evidencias(r["id"])
                con.execute("UPDATE documentos SET caminho='' WHERE processo_id=? AND tipo<>'guia'", (r["id"],))
                db.registrar(con, r["id"], "sistema", None, None, f"Arquivos apagados (retenção de {cfg.RETER_DIAS} dias).")
    finally:
        con.close()


def loop():
    log.info("worker iniciado")
    ultima_limpeza = 0
    ultima_consulta = 0
    while not _parar.is_set():
        if cfg.CONSULTA_GUIA_HORAS and time.time() - ultima_consulta > cfg.CONSULTA_GUIA_HORAS * 3600:
            ultima_consulta = time.time()
            try:
                agendar_consultas_guia()
            except Exception:
                log.error("agendar consultas falhou: %s", mascarar(traceback.format_exc()))
        if time.time() - ultima_limpeza > 86400:
            ultima_limpeza = time.time()
            try:
                limpar_antigos()
            except Exception:
                log.error("limpeza falhou: %s", mascarar(traceback.format_exc()))
        try:
            if not rodar_um():
                _parar.wait(cfg.WORKER_INTERVALO_S)
        except Exception:
            log.error("erro no worker: %s", mascarar(traceback.format_exc()))
            _parar.wait(5)


def iniciar_em_segundo_plano():
    t = threading.Thread(target=loop, name="worker-itbi", daemon=True)
    t.start()
    return t


if __name__ == "__main__":
    from .seguranca import configurar_logs
    configurar_logs()
    db.iniciar()
    loop()
