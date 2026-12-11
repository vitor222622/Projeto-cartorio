"""API do serviço ITBI (o site chama estes endereços com o mesmo login da planilha)."""
import base64
import io
import logging
import threading
import re
from functools import wraps

from flask import Flask, g, jsonify, request, send_file

from . import armazenamento, auth, db, regras, seguranca
from .config import cfg
from .extracao.util import norm as norm_txt, so_digitos
from .seguranca import chave_configurada, configurar_logs, mascarar

log = logging.getLogger("itbi.api")
PODE_ESCREVER = {"admin", "editor"}
ESTADOS_EDITAVEIS = {db.AGUARDANDO_REVISAO, db.VALIDADO, db.AGUARDANDO_CONFIRMACAO, db.FALHA, db.AGUARDANDO_INTERVENCAO}


class Falha(Exception):
    def __init__(self, code, msg, status=400):
        super().__init__(msg)
        self.code, self.status = code, status


_trava_cnd = threading.Lock()   # uma certidão por vez


def criar_app():
    configurar_logs()
    db.iniciar()
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = (cfg.MAX_ARQUIVO_MB * 6 + 5) * 1024 * 1024

    origens = {o.strip().rstrip("/") for o in cfg.SITE_ORIGEM.split(",") if o.strip()}

    @app.before_request
    def preflight():
        if request.method == "OPTIONS":
            return "", 204

    @app.after_request
    def cors(resp):
        o = request.headers.get("Origin", "")
        if o and (o.rstrip("/") in origens or (cfg.AUTH_MODO == "dev" and o.startswith(("http://127.0.0.1", "http://localhost")))):
            resp.headers["Access-Control-Allow-Origin"] = o
            resp.headers["Vary"] = "Origin"
            resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, OPTIONS"
            resp.headers["Access-Control-Max-Age"] = "600"
            resp.headers["Access-Control-Allow-Private-Network"] = "true"   # site na internet falando com este computador
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    @app.errorhandler(Falha)
    def _falha(e):
        return jsonify(ok=False, code=e.code, message=str(e)), e.status

    @app.errorhandler(auth.NaoAutorizado)
    def _auth(e):
        return jsonify(ok=False, code=e.code, message=str(e)), 401 if e.code in ("auth", "must_change") else 503

    @app.errorhandler(db.TransicaoInvalida)
    def _trans(e):
        return jsonify(ok=False, code="estado", message=str(e)), 409

    @app.errorhandler(armazenamento.ArquivoInvalido)
    def _arq(e):
        return jsonify(ok=False, code="arquivo", message=str(e)), 400

    @app.errorhandler(413)
    def _grande(e):
        return jsonify(ok=False, code="arquivo", message=f"Arquivos grandes demais (máx. {cfg.MAX_ARQUIVO_MB} MB cada)."), 413

    @app.errorhandler(Exception)
    def _erro(e):
        if hasattr(e, "code") and isinstance(getattr(e, "code"), int) and e.code < 500:
            return jsonify(ok=False, code="http", message=str(e)), e.code
        log.exception("erro: %s", mascarar(e))
        return jsonify(ok=False, code="server_error", message="Erro no serviço ITBI. Tente de novo; se continuar, veja os logs."), 500

    def logado(perfis=None):
        def deco(fn):
            @wraps(fn)
            def w(*a, **k):
                if request.method == "OPTIONS":
                    return "", 204
                tok = request.headers.get("Authorization", "")
                tok = tok[7:] if tok.lower().startswith("bearer ") else ""
                u = auth.usuario_do_token(tok)
                if not auth.limite_de_pedidos(u["usuario"]):
                    raise Falha("limite", "Muitos pedidos em pouco tempo. Aguarde um minuto.", 429)
                if perfis and u.get("perfil") not in perfis:
                    raise Falha("forbidden", "Seu perfil não permite esta ação.", 403)
                g.u = u
                return fn(*a, **k)
            return w
        return deco

    def processo_ou_404(con, pid):
        p = db.obter(con, pid)
        if not p:
            raise Falha("not_found", "Processo não encontrado.", 404)
        return p

    def resumo(p):
        dados = p.get("revisado") or {}
        decls = dados.get("declaracoes") or []
        res = p.get("resultado") or {}
        return {
            "id": p["id"], "ficha": p["ficha"], "escrevente": p.get("escrevente") or db.ESCREVENTE_PLANILHA, "tipo_operacao": p["tipo_operacao"], "estado": p["estado"], "rotulo_estado": p["rotulo_estado"],
            "criado_por": p["criado_por"], "criado_em": p["criado_em"], "atualizado_em": p["atualizado_em"], "modo": p.get("modo"),
            "inscricoes": [d.get("imovel", {}).get("inscricao") for d in decls],
            "compradores": sum(len(d.get("compradores") or []) for d in decls),
            "protocolos": [x.get("protocolo") for x in res.get("declaracoes") or [] if x.get("protocolo")],
            "pendencias": (p.get("validacao") or {}).get("erros"),
            "guia": bool(p.get("_tem_guia")),
            "situacao_portal": (res.get("consulta_guia") or {}).get("situacao") or "",
            "justificativa_portal": (res.get("consulta_guia") or {}).get("justificativa") or "",
            "consultado_em": (res.get("consulta_guia") or {}).get("quando") or "",
            "obs_ficha": bool(res.get("obs_ficha")),
        }

    # ───────── rotas ─────────
    @app.get("/saude")
    def saude():
        con = db.conectar()
        try:
            con.execute("SELECT 1").fetchone()
            fila = con.execute("SELECT COUNT(*) n FROM jobs WHERE status IN ('pendente','rodando')").fetchone()["n"]
        finally:
            con.close()
        return jsonify(ok=True, versao=cfg.VERSAO, fila=fila, local=cfg.MODO_LOCAL)

    @app.route("/config", methods=["GET", "OPTIONS"])
    @logado()
    def config_publica():
        return jsonify(ok=True, versao=cfg.VERSAO, auto_submit=cfg.AUTO_SUBMIT, permuta_envio=cfg.PERMUTA_ENVIO_LIBERADO,
                       modo_portal=cfg.MODO_PORTAL, docs_criptografados=chave_configurada(),
                       portal_credenciais=bool(cfg.PORTAL_USUARIO and cfg.PORTAL_SENHA), significado_percentual=regras.SIGNIFICADO_PERCENTUAL,
                       max_mb=cfg.MAX_ARQUIVO_MB, eu=g.u)

    @app.route("/processos", methods=["GET", "OPTIONS"])
    @logado()
    def listar():
        con = db.conectar()
        try:
            q, args = "SELECT * FROM processos WHERE 1=1", []
            if request.args.get("ficha"):
                q += " AND ficha=?"
                args.append(request.args["ficha"].strip())
            if request.args.get("estado"):
                q += " AND estado=?"
                args.append(request.args["estado"])
            if request.args.get("escrevente"):
                q += " AND escrevente=?"
                args.append(request.args["escrevente"])
            if request.args.get("outros"):          # aba "ITBI de outros escreventes"
                q += " AND COALESCE(escrevente,'Alessandra')<>?"
                args.append(db.ESCREVENTE_PLANILHA)
            if request.args.get("obs_pendentes"):   # indeferidos da Alessandra ainda não anotados na ficha
                q += " AND estado=? AND COALESCE(escrevente,'Alessandra')=? AND ficha<>'' AND resultado LIKE '%Indeferido%'"
                args += [db.ENVIADO, db.ESCREVENTE_PLANILHA]
            q += " ORDER BY atualizado_em DESC LIMIT 300"
            guias = {r["processo_id"] for r in con.execute("SELECT DISTINCT processo_id FROM documentos WHERE tipo='guia'")}
            out = []
            for r in con.execute(q, args):
                p = db.linha_processo(r)
                p["_tem_guia"] = p["id"] in guias
                out.append(resumo(p))
            if request.args.get("obs_pendentes"):
                out = [x for x in out if x["situacao_portal"] == "Indeferido" and not x["obs_ficha"]]
            return jsonify(ok=True, processos=out, escreventes=list(db.ESCREVENTES))
        finally:
            con.close()

    @app.post("/processos")
    @logado(PODE_ESCREVER)
    def criar():
        f = request.files
        if "escritura" not in f or "matricula" not in f:
            raise Falha("validation", "Envie a matrícula e a escritura (PDF).")
        ficha = (request.form.get("ficha") or "").strip()[:20]
        if ficha and not ficha.isdigit():
            raise Falha("validation", "FICHA deve conter só números.")
        escrevente = (request.form.get("escrevente") or "").strip()
        if escrevente not in db.ESCREVENTES:
            raise Falha("validation", "Escolha de quem é o ITBI (escrevente).")
        arquivos = [("escritura", f["escritura"], ""), ("matricula", f["matricula"], "")]
        descr = request.form.getlist("descricoes")
        for i, a in enumerate(f.getlist("anexos")):
            arquivos.append(("anexo", a, (descr[i] if i < len(descr) else "") or "Anexo adicional"))
        lidos = [(t, a.filename, a.read(), d) for t, a, d in arquivos]
        for t, nome, dados, _ in lidos:
            armazenamento.validar_pdf(dados, nome)
        with db.transacao() as con:
            pid = db.criar_processo(con, ficha, "", g.u["usuario"], escrevente=escrevente)
            db.registrar(con, pid, g.u["usuario"], None, None, f"ITBI de {escrevente}" + (" (vai para a planilha)" if escrevente == db.ESCREVENTE_PLANILHA else " (fica guardado aqui; não vai para a planilha)"))
            for t, nome, dados, d in lidos:
                armazenamento.salvar_documento(con, pid, t, nome, dados, g.u["usuario"], d)
            db.enfileirar(con, pid, "extrair")
            p = db.obter(con, pid)
        return jsonify(ok=True, processo=resumo(p)), 201

    @app.route("/processos/<pid>", methods=["GET", "OPTIONS"])
    @logado()
    def detalhe(pid):
        con = db.conectar()
        try:
            p = processo_ou_404(con, pid)
            return jsonify(ok=True, processo=p, eventos=db.eventos(con, pid), documentos=db.documentos(con, pid),
                           evidencias=armazenamento.listar_evidencias(pid))
        finally:
            con.close()

    @app.route("/processos/<pid>/revisao", methods=["PUT", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def revisar(pid):
        body = request.get_json(silent=True) or {}
        dados = body.get("dados")
        if not isinstance(dados, dict) or not isinstance(dados.get("declaracoes"), list):
            raise Falha("validation", "Dados da conferência inválidos.")
        dados.pop("_evidencias", None)
        dados = regras.normalizar(dados)
        with db.transacao() as con:
            p = processo_ou_404(con, pid)
            if p["estado"] not in ESTADOS_EDITAVEIS:
                raise Falha("estado", f"Não dá para editar no estado '{p['rotulo_estado']}'.", 409)
            val = regras.validar(dados, p.get("extraido"), db.documentos(con, pid))
            concluir = bool(body.get("concluir"))
            if concluir and not val["ok"]:
                concluir = False
            novo = db.VALIDADO if concluir else db.AGUARDANDO_REVISAO
            msg = (f"Conferência concluída por {g.u['nome']}" if concluir else
                   f"Conferência salva ({val['erros']} pendência(s))") + (" — o teste anterior perdeu a validade" if p["estado"] == db.AGUARDANDO_CONFIRMACAO else "")
            campos = dict(revisado=dados, validacao=val, tipo_operacao=dados.get("tipo_operacao") or "", autorizado_por=None, autorizado_em=None)
            if concluir:
                campos.update(revisado_por=g.u["usuario"], revisado_em=db.agora(), chave=regras.chave_processo(dados))
            db.mudar_estado(con, pid, novo, g.u["usuario"], msg, **campos)
            return jsonify(ok=True, processo=db.obter(con, pid))

    @app.route("/processos/<pid>/documentos", methods=["POST", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def novo_documento(pid):
        a = request.files.get("arquivo")
        tipo = request.form.get("tipo", "anexo")
        if not a:
            raise Falha("validation", "Escolha um PDF.")
        dados = a.read()
        with db.transacao() as con:
            p = processo_ou_404(con, pid)
            if tipo == "guia":   # guia de pagamento: só depois do envio (fica guardada junto do processo)
                if p["estado"] != db.ENVIADO:
                    raise Falha("estado", "A guia de pagamento só pode ser anexada depois que a declaração foi enviada.", 409)
                armazenamento.salvar_documento(con, pid, "guia", a.filename, dados, g.u["usuario"], "Guia de pagamento do ITBI")
                db.registrar(con, pid, g.u["usuario"], None, None, f"Guia de pagamento anexada ({armazenamento.nome_seguro(a.filename)}).")
                return jsonify(ok=True, processo=db.obter(con, pid), documentos=db.documentos(con, pid))
            if p["estado"] in db.ENCERRADOS or p["estado"] in (db.EXECUTANDO, db.PRONTO_PARA_EXECUTAR, db.VERIFICAR_MANUALMENTE):
                raise Falha("estado", "Não dá para mudar documentos agora.", 409)
            armazenamento.salvar_documento(con, pid, tipo, a.filename, dados, g.u["usuario"], request.form.get("descricao", ""))
            if tipo in ("escritura", "matricula"):
                if p["estado"] != db.EXTRAINDO:
                    db.mudar_estado(con, pid, db.EXTRAINDO, g.u["usuario"], "Documento principal trocado: lendo de novo")
                db.enfileirar(con, pid, "extrair")
            elif p.get("revisado"):
                val = regras.validar(p["revisado"], p.get("extraido"), db.documentos(con, pid))
                db.atualizar(con, pid, validacao=val)
                if p["estado"] in (db.VALIDADO, db.AGUARDANDO_CONFIRMACAO):
                    db.mudar_estado(con, pid, db.AGUARDANDO_REVISAO, g.u["usuario"], "Anexo novo: confira e conclua a conferência de novo.")
            return jsonify(ok=True, processo=db.obter(con, pid), documentos=db.documentos(con, pid))

    @app.route("/processos/<pid>/documentos/<did>", methods=["GET", "OPTIONS"])
    @logado()
    def baixar_documento(pid, did):
        con = db.conectar()
        try:
            try:
                meta, dados = armazenamento.ler_documento(con, pid, did)
            except FileNotFoundError:
                raise Falha("not_found", "Documento não encontrado.", 404)
        finally:
            con.close()
        return send_file(io.BytesIO(dados), mimetype="application/pdf", as_attachment=False, download_name=meta["nome"])

    @app.route("/processos/<pid>/evidencias/<nome>", methods=["GET", "OPTIONS"])
    @logado()
    def evidencia(pid, nome):
        try:
            dados = armazenamento.ler_evidencia(pid, nome)
        except FileNotFoundError:
            raise Falha("not_found", "Print não encontrado.", 404)
        return send_file(io.BytesIO(dados), mimetype="image/png")

    @app.route("/processos/<pid>/reextrair", methods=["POST", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def reextrair(pid):
        with db.transacao() as con:
            p = processo_ou_404(con, pid)
            db.mudar_estado(con, pid, db.EXTRAINDO, g.u["usuario"], "Leitura pedida de novo (a conferência anterior será substituída)")
            db.enfileirar(con, pid, "extrair")
            return jsonify(ok=True, processo=db.obter(con, pid))

    @app.route("/processos/<pid>/executar", methods=["POST", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def executar(pid):
        body = request.get_json(silent=True) or {}
        modo = body.get("modo", "teste")
        if modo not in ("teste", "real"):
            raise Falha("validation", "Modo inválido.")
        with db.transacao() as con:
            p = processo_ou_404(con, pid)
            dados = p.get("revisado") or {}
            val = regras.validar(dados, p.get("extraido"), db.documentos(con, pid))
            if not val["ok"]:
                db.atualizar(con, pid, validacao=val)
                raise Falha("validation", f"Há {val['erros']} pendência(s) na conferência. Resolva antes de ir ao portal.")
            if not p.get("revisado_por"):
                raise Falha("validation", "A conferência humana ainda não foi concluída.")
            extra = {}
            if modo == "teste":
                if p["estado"] not in (db.VALIDADO, db.AGUARDANDO_CONFIRMACAO, db.FALHA, db.AGUARDANDO_INTERVENCAO):
                    raise Falha("estado", f"Não dá para executar no estado '{p['rotulo_estado']}'.", 409)
                msg = "Execução em TESTE pedida (o portal será preenchido, sem confirmar)"
            else:
                if g.u.get("perfil") != "admin":
                    raise Falha("forbidden", "Só administrador autoriza o envio definitivo.", 403)
                ok, motivo = regras.pode_enviar_real(dados)
                if not ok:
                    raise Falha("bloqueado", motivo, 409)
                if p["estado"] != db.AGUARDANDO_CONFIRMACAO or (p.get("resultado") or {}).get("modo") != "teste":
                    raise Falha("estado", "Antes do envio real, rode o TESTE deste processo e confira os prints.", 409)
                if (body.get("confirmacao") or "").strip().upper() != "ENVIAR":
                    raise Falha("validation", "Para enviar de verdade, digite ENVIAR na confirmação.")
                if regras.chave_processo(dados) != p.get("chave"):
                    raise Falha("estado", "Os dados mudaram depois da conferência. Conclua a conferência e teste de novo.", 409)
                extra = dict(autorizado_por=g.u["usuario"], autorizado_em=db.agora())
                msg = f"ENVIO DEFINITIVO autorizado por {g.u['nome']}"
            db.mudar_estado(con, pid, db.PRONTO_PARA_EXECUTAR, g.u["usuario"], msg, validacao=val, etapa_portal="", **extra)
            params = {"modo": modo}
            if modo == "real":   # para colocar o protocolo na ficha depois (apagado assim que usado)
                tok = request.headers.get("Authorization", "")[7:]
                params["tk"] = seguranca.cifrar(tok.encode()).decode()
            db.enfileirar(con, pid, "executar", params)
            return jsonify(ok=True, processo=db.obter(con, pid))

    @app.route("/processos/<pid>/cancelar", methods=["POST", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def cancelar(pid):
        with db.transacao() as con:
            processo_ou_404(con, pid)
            db.mudar_estado(con, pid, db.CANCELADO, g.u["usuario"], (request.get_json(silent=True) or {}).get("motivo") or "Cancelado")
            con.execute("UPDATE jobs SET status='cancelado' WHERE processo_id=? AND status='pendente'", (pid,))
            return jsonify(ok=True, processo=db.obter(con, pid))

    @app.route("/processos/<pid>/consultar_guia", methods=["POST", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def consultar_guia(pid):
        with db.transacao() as con:
            p = processo_ou_404(con, pid)
            if p["estado"] != db.ENVIADO:
                raise Falha("estado", "Só dá para consultar a guia depois que a declaração foi enviada.", 409)
            db.enfileirar(con, pid, "consultar_guia")
            db.registrar(con, pid, g.u["usuario"], None, None, "Consulta da guia no portal pedida.")
            return jsonify(ok=True, processo=db.obter(con, pid))

    @app.route("/processos/<pid>/protocolo_manual", methods=["POST", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def protocolo_manual(pid):
        """A declaração foi enviada À MÃO no portal: guarda o protocolo para o robô acompanhar a guia (e não enviar de novo)."""
        bruto = str((request.get_json(silent=True) or {}).get("protocolo") or "").strip()
        m = re.fullmatch(r"(\d{1,7})\s*/\s*(\d{4})", bruto)      # rural: processo 50370/2026
        proto = f"{int(m.group(1))}/{m.group(2)}" if m else so_digitos(bruto)
        if not m and not (6 <= len(proto) <= 20):
            raise Falha("validation", "Digite o protocolo como aparece no portal (ex.: 20261210140139, ou 50370/2026 no rural).")
        with db.transacao() as con:
            p = processo_ou_404(con, pid)
            if p["estado"] in (db.ENVIADO, db.CANCELADO, db.EXECUTANDO, db.PRONTO_PARA_EXECUTAR, db.EXTRAINDO, db.RECEBIDO, db.VERIFICAR_MANUALMENTE):
                raise Falha("estado", "Não dá para informar o protocolo neste momento.", 409)
            if con.execute("SELECT 1 FROM processos WHERE id<>? AND resultado LIKE ?", (pid, f'%"{proto}"%')).fetchone():
                raise Falha("duplicado", "Este protocolo já está em outro processo.", 409)
            res = {"declaracoes": [{"protocolo": proto, "enviado": True, "manual": True}], "modo": "manual"}
            db.mudar_estado(con, pid, db.ENVIADO, g.u["usuario"], f"Enviado À MÃO no portal. Protocolo informado: {proto}", resultado=res, modo="real", etapa_portal="fim")
            db.enfileirar(con, pid, "consultar_guia")
            return jsonify(ok=True, processo=db.obter(con, pid))

    @app.route("/processos/<pid>/anotar_indeferido", methods=["POST", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def anotar_indeferido(pid):
        """Escreve o motivo do indeferimento nas Observações da ficha, com o login de quem está usando o site."""
        from . import planilha
        con = db.conectar()
        try:
            p = processo_ou_404(con, pid)
        finally:
            con.close()
        cg = (p.get("resultado") or {}).get("consulta_guia") or {}
        if cg.get("situacao") != "Indeferido" or (p.get("escrevente") or db.ESCREVENTE_PLANILHA) != db.ESCREVENTE_PLANILHA or not p.get("ficha"):
            raise Falha("estado", "Nada para anotar neste processo.", 409)
        quando_ = (cg.get("quando") or "")[:10]
        data = "/".join(reversed(quando_.split("-"))) if quando_ else ""
        protos = [x.get("protocolo") for x in (p.get("resultado") or {}).get("declaracoes") or [] if x.get("protocolo")]
        texto = f"ITBI INDEFERIDO {data} (prot. {', '.join(protos)}): {(cg.get('justificativa') or 'sem motivo informado')[:300]}"
        ok, msg = planilha.anotar_observacao(request.headers.get("Authorization", "")[7:], p["ficha"], texto)
        with db.transacao() as con:
            if ok:
                res = p.get("resultado") or {}
                res["obs_ficha"] = db.agora()
                db.atualizar(con, pid, resultado=res)
            db.registrar(con, pid, g.u["usuario"], None, None, msg)
        if not ok:
            raise Falha("planilha", msg, 502)
        return jsonify(ok=True, mensagem=msg)

    @app.route("/debitos", methods=["POST", "OPTIONS"])
    @logado(PODE_ESCREVER)
    def debitos():
        """Gera uma certidão de débitos NOVA no portal (só imóvel urbano) e devolve a situação. Não guarda dados pessoais."""
        insc = so_digitos((request.get_json(silent=True) or {}).get("inscricao"))
        if not (3 <= len(insc) <= 12):
            raise Falha("validation", "Digite a inscrição municipal (cadastro do imóvel), só números.")
        if cfg.MODO_PORTAL == "simulacao":
            return jsonify(ok=True, certidao="0/0000", situacao="Negativa", emissao="", validade="", contribuinte="(simulação)", debitos="NEGATIVO")
        from playwright.sync_api import sync_playwright
        from .portal.automacao import ExecutorPortal, abrir_navegador, carregar_seletores
        with _trava_cnd:
            with sync_playwright() as pw:
                nav = abrir_navegador(pw, True)
                ctx = nav.new_context(viewport={"width": 1400, "height": 1000}, locale="pt-BR", accept_downloads=True)
                try:
                    r = ExecutorPortal(ctx.new_page(), carregar_seletores(), evidencia=lambda n, png: None, aviso=lambda m: None).consultar_debitos(insc)
                except Exception as e:
                    raise Falha("portal", f"Não consegui gerar a certidão: {str(e)[:200]}", 502)
                finally:
                    ctx.close()
                    nav.close()
        pdf = r.pop("pdf", None)
        r["pdf_base64"] = base64.b64encode(pdf).decode() if pdf else ""
        sit = norm_txt(r["situacao"])
        r["debitos"] = "POSI/NEG" if "EFEITO" in sit else "POSITIVO" if "POSITIVA" in sit else "NEGATIVO" if "NEGATIVA" in sit else ""
        log.info("certidão de débitos gerada (%s)", r["situacao"])
        return jsonify(ok=True, **r)

    @app.route("/processos/<pid>/excluir", methods=["POST", "OPTIONS"])
    @logado({"admin"})
    def excluir(pid):
        """Admin apaga o processo do robô (PDFs, prints e histórico). Não mexe na planilha nem no portal."""
        with db.transacao() as con:
            p = processo_ou_404(con, pid)
            if p["estado"] in (db.EXECUTANDO, db.PRONTO_PARA_EXECUTAR, db.EXTRAINDO):
                raise Falha("estado", "O robô está trabalhando neste processo agora. Espere terminar para excluir.", 409)
            for t in ("documentos", "eventos", "jobs"):
                con.execute(f"DELETE FROM {t} WHERE processo_id=?", (pid,))
            con.execute("DELETE FROM processos WHERE id=?", (pid,))
        armazenamento.apagar_processo_arquivos(pid)
        log.info("processo %s excluído por %s", pid, g.u["usuario"])
        return jsonify(ok=True)

    @app.route("/processos/<pid>/resolver", methods=["POST", "OPTIONS"])
    @logado({"admin"})
    def resolver(pid):
        body = request.get_json(silent=True) or {}
        with db.transacao() as con:
            p = processo_ou_404(con, pid)
            if p["estado"] != db.VERIFICAR_MANUALMENTE:
                raise Falha("estado", "Só para processos em 'Conferir no portal se foi enviado'.", 409)
            if body.get("foi_enviado"):
                res = p.get("resultado") or {}
                res["protocolo_manual"] = (body.get("protocolo") or "").strip()[:40]
                db.mudar_estado(con, pid, db.ENVIADO, g.u["usuario"], f"Conferido no portal: FOI enviado (protocolo {res['protocolo_manual'] or '?'})", resultado=res)
            else:
                db.mudar_estado(con, pid, db.FALHA, g.u["usuario"], "Conferido no portal: NÃO foi enviado. Pode testar/enviar de novo.")
            return jsonify(ok=True, processo=db.obter(con, pid))

    if cfg.WORKER_EMBUTIDO:
        from .worker import iniciar_em_segundo_plano
        iniciar_em_segundo_plano()
    return app
