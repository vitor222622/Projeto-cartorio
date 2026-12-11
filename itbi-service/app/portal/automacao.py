"""Preenchimento da Declaração de Transação Imobiliária no Portal do Contribuinte (Equiplano — Toledo/PR).

Princípios:
  - Nunca "chuta" um campo: se não achar o elemento, PARA com mensagem clara (layout mudou?).
  - Confere cada campo depois de preencher (lê de volta o que ficou na tela).
  - Print de cada etapa (evidência), guardado criptografado.
  - CAPTCHA / certificado / código: PARA e pede uma pessoa (nunca contorna).
  - "Confirmar Declaração" só é clicado com enviar=True (modo real). No modo teste, para antes.
"""
import json
import logging
import re
from datetime import date
import time
from pathlib import Path

from ..config import cfg
from ..extracao.util import dinheiro_br, nomes_iguais, norm, so_digitos

log = logging.getLogger("itbi.portal")
ARQ_SELETORES = Path(__file__).with_name("seletores.json")


class ErroPortal(Exception):
    """Falha que pode ser tentada de novo (portal fora do ar, timeout...)."""
    recuperavel = True


class ElementoNaoEncontrado(ErroPortal):
    recuperavel = False


class DivergenciaPortal(ErroPortal):
    recuperavel = False


class IntervencaoNecessaria(ErroPortal):
    recuperavel = False


def carregar_seletores():
    caminho = Path(cfg.PORTAL_SELETORES) if cfg.PORTAL_SELETORES else ARQ_SELETORES
    return json.loads(caminho.read_text(encoding="utf-8"))


def _url(rota):
    base = cfg.PORTAL_URL
    if "#" in base:
        return base.split("#")[0] + "#/" + rota
    return base.rstrip("/") + "/#/" + rota


class ExecutorPortal:
    def __init__(self, page, seletores=None, evidencia=None, etapa=None, aviso=None):
        self.page = page
        self.S = seletores or carregar_seletores()
        self._evidencia = evidencia or (lambda nome, png: None)
        self._etapa = etapa or (lambda nome: None)
        self._aviso = aviso or (lambda msg: log.info(msg))
        self.t = cfg.PORTAL_TIMEOUT_MS
        self.n_print = 0
        self.relatorio = []

    # ───────── utilidades ─────────
    def etapa(self, nome, msg):
        self._etapa(nome)
        self.relatorio.append({"etapa": nome, "mensagem": msg, "quando": time.strftime("%H:%M:%S")})
        self._aviso(msg)

    def foto(self, nome):
        self.n_print += 1
        try:
            png = self.page.screenshot(full_page=True)
            self._evidencia(f"{self.n_print:02d}_{nome}.png", png)
        except Exception as e:
            log.warning("print falhou: %s", e)

    def _loc(self, escopo, t):
        if "label" in t:
            return escopo.get_by_label(t["label"], exact=t.get("exact", False))
        if "role" in t:
            kw = {"name": t["name"], "exact": t.get("exact", False)} if "name" in t else {}
            return escopo.get_by_role(t["role"], **kw)
        if "placeholder" in t:
            return escopo.get_by_placeholder(t["placeholder"], exact=t.get("exact", False))
        if "xlabel" in t:      # rótulo exato e o 1º campo depois dele (o portal usa for="model", então get_by_label não serve)
            return escopo.locator(f"xpath=//label[normalize-space(.)='{t['xlabel']}']/following::{t.get('tag', 'input')}[1]")
        if "xtext" in t:       # caixa de marcar ao lado de um texto
            x = t["xtext"]
            return escopo.locator(f"xpath=//label[contains(normalize-space(.),'{x}')]//input[@type='checkbox'] | "
                                  f"//*[contains(normalize-space(text()),'{x}')]/preceding::input[@type='checkbox'][1]")
        if "text" in t:
            return escopo.get_by_text(t["text"], exact=t.get("exact", False))
        return escopo.locator(t["css"])

    def achar(self, chave, escopo=None, espera_ms=None, obrigatorio=True):
        escopo = escopo or self.page
        item = self.S.get(chave) or {}
        limite = time.time() + (espera_ms if espera_ms is not None else self.t) / 1000
        while True:
            for t in item.get("tentativas", []):
                try:
                    loc = self._loc(escopo, t)
                    n = loc.count()
                    for i in range(min(n, 5)):
                        el = loc.nth(i)
                        if el.is_visible() or (t.get("css", "").startswith("input[type=file]")):
                            return el
                except Exception:
                    continue
            if time.time() > limite:
                break
            self.page.wait_for_timeout(250)
        if not obrigatorio:
            return None
        self.foto("nao_encontrado_" + chave.replace(".", "_"))
        raise ElementoNaoEncontrado(
            f"Não encontrei '{chave}' no portal ({item.get('status', '?')}). O layout pode ter mudado: rode o mapeador e ajuste seletores.json.")

    def texto_tela(self):
        try:
            return self.page.inner_text("body", timeout=5000)
        except Exception:
            return ""

    def checar_desafio(self):
        d = self.S.get("desafio_humano", {})
        for css in d.get("css", []):
            try:
                if self.page.locator(css).first.is_visible():
                    raise IntervencaoNecessaria("O portal pediu verificação humana (CAPTCHA/certificado). Faça o acesso manualmente e depois mande executar de novo.")
            except IntervencaoNecessaria:
                raise
            except Exception:
                pass
        tela = norm(self.texto_tela())
        for txt in d.get("textos", []):
            if norm(txt) in tela:
                raise IntervencaoNecessaria(f"O portal pediu intervenção humana ('{txt}'). Faça manualmente e execute de novo.")

    def preencher(self, chave, valor, escopo=None, conferir="digitos"):
        el = self.achar(chave, escopo)
        el.click()
        el.fill("")
        el.fill(str(valor))
        el.dispatch_event("change")
        lido = el.input_value()
        if not self._igual(lido, valor, conferir):
            # campo com máscara: digita devagar só os números
            el.fill("")
            el.press_sequentially(so_digitos(valor) if conferir == "digitos" else str(valor), delay=40)
            el.dispatch_event("change")
            lido = el.input_value()
        if not self._igual(lido, valor, conferir):
            self.foto("conferencia_" + chave.replace(".", "_"))
            raise DivergenciaPortal(f"O campo '{chave}' ficou com '{lido}' em vez de '{valor}'.")
        return lido

    @staticmethod
    def _igual(lido, esperado, modo):
        if modo == "digitos":
            return so_digitos(lido).lstrip("0") == so_digitos(esperado).lstrip("0")
        if modo == "texto":
            return norm(lido) == norm(esperado)
        return True

    def escolher(self, chave, opcao, escopo=None, contem=False):
        el = self.achar(chave, escopo)
        limite = time.time() + self.t / 1000
        while True:                     # no portal real as opções chegam DEPOIS da tela (carregam do servidor)
            opcoes = [o.strip() for o in el.locator("option").all_inner_texts()]
            alvo = next((o for o in opcoes if norm(o) == norm(opcao)), None)
            if alvo is None and contem:     # ex.: "Solicitação Depto da Receita - Versão: 6" (a versão pode mudar)
                alvo = next((o for o in opcoes if norm(opcao) in norm(o)), None)
            if alvo is not None or time.time() > limite:
                break
            self.page.wait_for_timeout(300)
        if alvo is None:
            self.foto("opcao_" + chave.replace(".", "_"))
            raise DivergenciaPortal(f"A opção '{opcao}' não existe em '{chave}'. Opções do portal: {', '.join(o for o in opcoes if o) or '(vazio)'}.")
        el.select_option(label=alvo)
        return opcoes

    def marcar(self, chave, valor: bool, escopo=None, obrigatorio=True):
        el = self.achar(chave, escopo, espera_ms=2000 if not obrigatorio else None, obrigatorio=obrigatorio)
        if el is None:
            return False
        if el.is_checked() != bool(valor):
            el.check() if valor else el.uncheck()
        return True

    # ───────── etapas ─────────
    def login(self, usuario, senha):
        if not usuario or not senha:
            raise IntervencaoNecessaria("Credenciais do portal não configuradas (PORTAL_USUARIO / PORTAL_SENHA no servidor).")
        self.etapa("login", "Abrindo o portal e entrando")
        try:
            self.page.goto(_url(self.S["rotas"]["login"]), wait_until="domcontentloaded", timeout=self.t)
        except Exception as e:
            if "Timeout" not in str(e):
                raise
            raise IntervencaoNecessaria("O portal não abriu em 30 segundos. Se o Chrome do robô mostrou 'Selecione um certificado', "
                                        "rode windows\\certificado_portal_ligar.reg (ou escolha o certificado na janela) e tente de novo.")
        self.checar_desafio()
        self.preencher("login.usuario", usuario, conferir="nenhum")
        el = self.achar("login.senha")
        el.fill(senha)
        antes = norm(self.texto_tela())      # o portal às vezes já mostra um aviso de erro antes do login
        self.achar("login.entrar").click()
        inicio = time.time()
        limite = inicio + self.t / 1000
        while time.time() < limite:
            self.page.wait_for_timeout(400)
            if self.S["rotas"]["login"] not in self.page.url:
                break
            self.checar_desafio()
            tela = norm(self.texto_tela())
            novos = [t for t in self.S["login.erro"]["textos"] if norm(t) in tela and (norm(t) not in antes or time.time() - inicio > 8)]
            if novos and time.time() - inicio > 2:
                self.foto("login_erro")
                raise IntervencaoNecessaria("O portal recusou o login (senha errada, bloqueio ou erro da Equiplano). Confira o acesso manualmente.")
        else:
            self.foto("login_sem_resposta")
            raise ErroPortal("O login não terminou dentro do tempo.")
        self.foto("logado")

    def abrir_declaracao(self):
        self.etapa("abrir", "Abrindo ITBI Online › Declaração")
        destino = _url(self.S["rotas"]["declaracao"])
        mesma = self.page.url.split("#")[-1].strip("/") == destino.split("#")[-1].strip("/")
        self.page.goto(destino, wait_until="domcontentloaded", timeout=self.t)
        if mesma:   # 2ª declaração (permuta): mesmo endereço não recarrega a tela sozinho
            self.page.reload(wait_until="domcontentloaded", timeout=self.t)
        self.checar_desafio()
        if self.S["rotas"]["login"] in self.page.url:
            raise ErroPortal("O portal voltou para a tela de login (sessão expirou).")
        self.achar("imovel.cadastro")

    def pesquisar_imovel(self, imovel, vendedores_esperados):
        self.etapa("imovel", f"Pesquisando o imóvel pela inscrição {imovel['inscricao']}")
        self.escolher("imovel.cadastro", imovel.get("cadastro") or "Imóvel urbano")
        self.escolher("imovel.tipo_pesquisa", imovel.get("tipo_pesquisa") or "Nº Inscrição")
        self.preencher("imovel.inscricao", imovel["inscricao"])
        self.achar("imovel.pesquisar").click()
        limite = time.time() + self.t / 1000
        rot = self.S["imovel.painel"]["rotulos"]
        while time.time() < limite:
            self.page.wait_for_timeout(400)
            tela = self.texto_tela()
            if rot["inscricao"] in tela:
                break
            if any(norm(t) in norm(tela) for t in self.S["imovel.nao_encontrado"]["textos"]):
                self.foto("imovel_nao_encontrado")
                raise DivergenciaPortal(f"O portal não encontrou a inscrição {imovel['inscricao']}.")
        else:
            self.foto("imovel_sem_resposta")
            raise ErroPortal("A pesquisa do imóvel não respondeu.")
        tela = self.texto_tela()
        insc = re.search(re.escape(rot["inscricao"]) + r"\s*([\w./-]+)", tela)
        props_txt = re.search(re.escape(rot["proprietarios"]) + r"\s*(.*?)\s*(?:" + re.escape(rot["endereco"]) + r"|$)", tela, re.S)
        proprietarios = [l.strip() for l in (props_txt.group(1) if props_txt else "").splitlines() if l.strip()]
        self.foto("imovel_encontrado")
        if not insc or so_digitos(insc.group(1)).lstrip("0") != so_digitos(imovel["inscricao"]).lstrip("0"):
            raise DivergenciaPortal(f"O portal mostrou outra inscrição ({insc.group(1) if insc else '?'}) para a pesquisa {imovel['inscricao']}.")
        faltando = [v for v in vendedores_esperados if v and not any(nomes_iguais(v, p) or norm(v) in norm(p) for p in proprietarios)]
        if faltando:   # comum: o imóvel ainda não passou para o nome de quem vende (ex.: COHAPAR). Só avisa e segue.
            self.etapa("aviso_proprietario", "ATENÇÃO (só aviso): no cadastro da prefeitura o imóvel está em nome de "
                       f"{', '.join(proprietarios) or '(ninguém)'}; não aparecem {', '.join(faltando)}. Confira no print 'imovel_encontrado'.")
        return {"inscricao": insc.group(1), "proprietarios": proprietarios}

    def adicionar_comprador(self, c, venda_parcial):
        doc = so_digitos(c["documento"])
        self.etapa("comprador", f"Adicionando comprador {c['nome']} ({c['percentual']}%)")
        self.achar("comprador.adicionar").click()
        modal = self.achar("comprador.modal")
        self.preencher("comprador.documento", doc, modal)
        b = self.achar("comprador.buscar", modal, espera_ms=2000, obrigatorio=False)
        if b:
            b.click()
            self.page.wait_for_timeout(800)
        # comprador SEM cadastro na prefeitura: a janela abre o formulário de cadastro → preenche com os dados da escritura
        cad = self.S.get("comprador.cadastro_novo", {}).get("campos", {})
        campo_nome = modal.locator(cad.get("nome", "#nome")) if cad else None
        if campo_nome is not None and campo_nome.count() and campo_nome.first.is_visible() and not campo_nome.first.input_value().strip():
            self._cadastrar_comprador(modal, c, cad)
        # o portal mostra o nome do cadastro como TEXTO ("Nome: FULANO Telefone: ...") depois da lupa
        atual = ""
        rx = (self.S.get("comprador.nome_texto") or {}).get("regex")
        if rx:
            m = re.search(rx, re.sub(r"\s+", " ", modal.inner_text()))
            atual = m.group(1).strip() if m else ""
        if not atual:
            nome_el = self.achar("comprador.nome", modal, espera_ms=1500, obrigatorio=False)
            atual = nome_el.input_value().strip() if nome_el else ""
        if atual and not (nomes_iguais(atual, c["nome"]) or norm(c["nome"]) in norm(atual) or norm(atual) in norm(c["nome"])):
            self.foto("comprador_nome_diferente")
            raise DivergenciaPortal(f"Para o documento informado, o portal trouxe o nome '{atual}', mas a escritura diz '{c['nome']}'.")
        if not atual:
            self._aviso(f"O portal não mostrou o nome do cadastro para {c['nome']} (confira no print).")
        pct = str(c["percentual"])
        el_pct = self.achar("comprador.percentual", modal)
        el_pct.click()
        el_pct.fill("")                     # o campo já vem com "1" (ligado à régua)
        el_pct.fill(pct)
        el_pct.dispatch_event("input")
        el_pct.dispatch_event("change")
        lido = el_pct.input_value().replace("%", "").replace(",", ".").strip()
        try:
            ok_pct = abs(float(lido) - float(pct)) < 0.05
        except ValueError:
            ok_pct = False
        if not ok_pct:
            self.foto("percentual_" + doc[-4:])
            raise DivergenciaPortal(f"A porcentagem de {c['nome']} ficou '{lido}' em vez de {pct}.")
        self.marcar("comprador.principal", bool(c.get("principal")), modal, obrigatorio=bool(c.get("principal")))
        if venda_parcial:
            if not self.marcar("comprador.venda_parcial", True, modal, obrigatorio=False):
                self._aviso("Campo 'venda parcial' não encontrado no modal — conferir.")
        self.foto("comprador_preenchido_" + doc[-4:])
        self.achar("comprador.salvar", modal).click()
        try:
            modal.wait_for(state="hidden", timeout=self.t)
        except Exception:
            self.foto("comprador_modal_nao_fechou")
            raise DivergenciaPortal(f"O portal não aceitou o comprador {c['nome']} (o formulário não fechou).")
        # confere a linha na tabela (a tabela do portal se atualiza um pouco DEPOIS que a janela fecha)
        limite = time.time() + self.t / 1000
        while True:
            tabela = self.achar("comprador.tabela")
            linhas = [norm(t) for t in tabela.locator("tr").all_inner_texts()]
            if any(doc in so_digitos(l) or doc.lstrip("0") in so_digitos(l) or norm(c["nome"]) in l for l in linhas):
                break
            if time.time() > limite:
                self.foto("comprador_fora_da_tabela")
                raise DivergenciaPortal(f"O comprador {c['nome']} não apareceu na tabela de compradores.")
            self.page.wait_for_timeout(500)

    def _cadastrar_comprador(self, modal, c, cad):
        from ..extracao.parsers import UFS
        e = c.get("endereco") or {}
        falta = [n for k, n in (("logradouro", "rua"), ("numero", "número"), ("bairro", "bairro"), ("cep", "CEP"), ("cidade", "cidade"), ("uf", "estado")) if not str(e.get(k) or "").strip()]
        if falta:
            self.foto("comprador_sem_cadastro")
            raise DivergenciaPortal(f"{c['nome']} não tem cadastro na prefeitura e o portal pede o endereço. Falta: {', '.join(falta)}. "
                                    "Preencha o endereço desse comprador na conferência e teste de novo.")
        self.etapa("comprador_cadastro", f"{c['nome']} não tem cadastro na prefeitura: cadastrando com os dados da escritura")
        def pre(k, v):
            if v:
                el = modal.locator(cad[k]).first
                el.fill("")
                el.fill(str(v))
                el.dispatch_event("input")
                el.dispatch_event("blur")
        pre("nome", c["nome"])
        pre("telefone", e.get("telefone"))
        pre("email", e.get("email") or cfg.RURAL_CONTATO_EMAIL)     # escritura quase nunca tem e-mail: vai o do cartório
        pre("logradouro", e.get("logradouro"))
        pre("numero", e.get("numero"))
        pre("bairro", e.get("bairro"))
        pre("complemento", e.get("complemento") or "-")
        pre("cep", e.get("cep"))
        uf_nome = UFS.get(str(e.get("uf")).upper(), str(e.get("uf")))
        uf = modal.locator(cad["uf"]).first
        op = next((o for o in uf.locator("option").all_inner_texts() if norm(o) == norm(uf_nome)), None)
        if not op:
            raise DivergenciaPortal(f"Estado '{uf_nome}' não existe na lista do portal.")
        uf.select_option(label=op)
        mun = modal.locator(cad["municipio"]).first
        limite = time.time() + self.t / 1000
        alvo = None
        while time.time() < limite and alvo is None:
            self.page.wait_for_timeout(400)
            if mun.is_enabled():
                alvo = next((o for o in mun.locator("option").all_inner_texts() if norm(o) == norm(e.get("cidade"))), None)
        if not alvo:
            self.foto("comprador_municipio")
            raise DivergenciaPortal(f"Município '{e.get('cidade')}' não apareceu na lista do portal para {uf_nome}.")
        mun.select_option(label=alvo)
        self.foto("comprador_cadastro_" + so_digitos(c["documento"])[-4:])

    def preencher_transacao(self, tr):
        self.etapa("transacao", "Preenchendo os dados da transação")
        self.escolher("transacao.aliquota", tr["aliquota"])
        self.preencher("transacao.data", tr["data"])
        if tr.get("tipo_instrumento"):
            self.preencher("transacao.tipo_instrumento", tr["tipo_instrumento"], conferir="texto")
        self.preencher("transacao.valor", dinheiro_br(tr["valor"]))
        if tr.get("observacoes"):
            self.preencher("transacao.observacoes", tr["observacoes"], conferir="texto")
        self.foto("transacao")

    def anexar(self, caminho, descricao):
        self.etapa("anexo", f"Anexando {descricao}")
        antes = self.texto_tela().count(".pdf")
        self.achar("anexo.adicionar").click()
        modal = self.achar("anexo.modal")
        self.achar("anexo.arquivo", modal).set_input_files(str(caminho))
        limite = time.time() + max(self.t, 60000) / 1000
        cfg_ok = self.S["anexo.upload_ok"]
        ok_txt = [norm(t) for t in cfg_ok.get("textos", [])]
        while time.time() < limite:
            self.page.wait_for_timeout(500)
            nome_ok = False
            if cfg_ok.get("css"):
                try:
                    nome_ok = bool(modal.locator(cfg_ok["css"]).first.inner_text(timeout=500).strip())
                except Exception:
                    nome_ok = False
            if nome_ok or any(t in norm(modal.inner_text()) for t in ok_txt):
                break
        else:
            self.foto("upload_sem_confirmacao")
            raise ErroPortal(f"O upload de {descricao} não confirmou.")
        self.preencher("anexo.descricao", descricao[:80], modal, conferir="texto")
        botao = self.achar("anexo.selecionar", modal)
        for _ in range(40):                 # o botão só habilita depois do arquivo e da descrição
            if botao.is_enabled():
                break
            self.page.wait_for_timeout(250)
        botao.click()
        try:
            modal.wait_for(state="hidden", timeout=self.t)
        except Exception:
            raise ErroPortal(f"A janela de anexo não fechou ({descricao}).")
        self.page.wait_for_timeout(500)
        if self.texto_tela().count(".pdf") <= antes and Path(caminho).name[:8].lower() not in self.texto_tela().lower():
            self._aviso(f"Não consegui confirmar visualmente o anexo {descricao} na lista — conferir no print.")

    def conferir_tela(self, decl):
        """Lê de volta os campos principais antes de confirmar."""
        tr = decl["transacao"]
        for chave, esperado, modo in (("transacao.data", tr["data"], "digitos"), ("transacao.valor", dinheiro_br(tr["valor"]), "digitos")):
            lido = self.achar(chave).input_value()
            if not self._igual(lido, esperado, modo):
                raise DivergenciaPortal(f"Conferência final: '{chave}' está '{lido}', esperado '{esperado}'.")
        self.foto("pronto_para_confirmar")

    def confirmar(self):
        self.etapa("confirmando", "Clicando em Confirmar Declaração (envio definitivo)")
        sucesso = [norm(t) for t in self.S["confirmacao.sucesso"]["textos"]]
        antes = norm(self.texto_tela())
        self.achar("confirmar").click()
        # 2º passo do portal: "Confirmação de valores declarados" — confere o valor total antes de "Confirmar envio"
        modal = self.achar("confirmacao.valores_modal", espera_ms=max(self.t, 30000))
        txt = re.sub(r"\s+", " ", modal.inner_text())
        mv = re.search(r"Valor total:?\s*R?\$?\s*([\d.]+,\d{2})", txt)
        esperado = getattr(self, "_valor_esperado", None)
        if esperado is not None and (not mv or so_digitos(mv.group(1)).lstrip("0") != so_digitos(dinheiro_br(esperado)).lstrip("0")):
            self.foto("valor_total_diferente")
            raise DivergenciaPortal(f"O portal mostrou valor total {mv.group(1) if mv else '?'}, mas a declaração é de {dinheiro_br(esperado)}. Não confirmei o envio.")
        self.foto("confirmacao_valores")
        antes = norm(self.texto_tela())
        self.achar("confirmacao.confirmar_envio", modal).click()
        limite = time.time() + max(self.t, 60000) / 1000
        tela, achou = "", None
        while time.time() < limite:
            self.page.wait_for_timeout(700)
            tela = self.texto_tela()
            achou = next((t for t in sucesso if norm(tela).count(t) > antes.count(t)), None)   # só texto NOVO conta
            if achou:
                break
        else:
            self.foto("confirmacao_sem_resposta")
            raise ErroPortal("Sem resposta clara depois de confirmar.")   # o worker trata como VERIFICAR_MANUALMENTE
        self.foto("confirmado")
        plana = re.sub(r"\s+", " ", tela)
        i = norm(plana).find(achou)
        trecho = plana[max(0, i - 150): i + 200]
        m = re.search(self.S["confirmacao.numero_regex"], plana, re.I) or re.search(self.S["confirmacao.numero_regex"], trecho, re.I)
        self.etapa("confirmado", "Declaração confirmada no portal")
        return {"protocolo": m.group(1) if m else "", "mensagem": trecho}

    # ───────── consulta: a guia do ITBI já saiu? (ITBI Online › Pesquisa) — só lê, nunca envia nada ─────────
    def consultar_guia(self, protocolo, ja_logado=False):
        """Devolve {"situacao", "justificativa", "observacoes", "guia_pdf": bytes|None}."""
        if not ja_logado:
            self.login(cfg.PORTAL_USUARIO, cfg.PORTAL_SENHA)
        self.etapa("consulta", f"Consultando a declaração {protocolo} no portal")
        url = _url(self.S["rotas"]["pesquisa_itbi"])
        if self.page.url.split("#")[-1].strip("/") == self.S["rotas"]["pesquisa_itbi"]:
            self.page.reload(wait_until="domcontentloaded", timeout=self.t)
        else:
            self.page.goto(url, wait_until="domcontentloaded", timeout=self.t)
        self.preencher("guia.protocolo", protocolo)
        self.achar("guia.pesquisar").click()
        limite = time.time() + self.t / 1000
        linha = None
        while time.time() < limite:
            self.page.wait_for_timeout(500)
            if norm("Nenhuma declaração encontrada") in norm(self.texto_tela()):
                self.foto("consulta_nao_encontrada")
                return {"situacao": "Não encontrada", "justificativa": "", "observacoes": "", "guia_pdf": None}
            rows = self.page.locator(".dx-data-row")
            if rows.count():
                linha = rows.first
                break
        if linha is None:
            self.foto("consulta_sem_resposta")
            raise ErroPortal("A pesquisa da declaração não respondeu.")
        cab = [c.strip() for c in self.page.locator(".dx-header-row td").all_inner_texts()]
        cel = [c.strip() for c in linha.locator("td").all_inner_texts()]
        col = lambda nome: next((cel[i] for i, c in enumerate(cab) if norm(c) == norm(nome) and i < len(cel)), "")
        if so_digitos(col("Protocolo DTI")) != so_digitos(protocolo):
            self.foto("consulta_outro_protocolo")
            raise DivergenciaPortal(f"A pesquisa mostrou outra declaração ({col('Protocolo DTI')}).")
        res = {"situacao": col("Situação"), "justificativa": re.sub(r"\s+", " ", col("Justificativa")),
               "observacoes": re.sub(r"\s+", " ", col("Observações")), "guia_pdf": None}
        self.foto("consulta_resultado")
        botao = self.achar("guia.download", linha, espera_ms=1500, obrigatorio=False)
        if botao is not None:
            res["guia_pdf"] = self._baixar_pdf(botao)
        return res

    def consultar_debitos(self, inscricao):
        """Certidões › Certidão Negativa De Débito (não precisa de login): gera uma certidão NOVA (a situação muda todo dia)
        e devolve a 1ª linha do histórico: {"certidao","situacao","emissao","validade","contribuinte"}."""
        insc = so_digitos(inscricao)
        if not insc:
            raise DivergenciaPortal("Informe a inscrição municipal (cadastro do imóvel).")
        self.etapa("cnd", f"Gerando certidão de débitos da inscrição {insc}")
        self.page.goto(_url(self.S["rotas"]["certidao_negativa"]), wait_until="domcontentloaded", timeout=self.t)
        self.escolher("cnd.cadastro", "Imóvel urbano")
        self.preencher("cnd.inscricao", insc)
        self.page.keyboard.press("Tab")
        self.achar("cnd.finalidade", espera_ms=self.t)        # aparece quando o portal acha o imóvel
        tela = self.texto_tela()
        mc = re.search(r"Contribuinte:\s*([^\n]+)", tela)
        antes = self._linhas_cnd()
        self.escolher("cnd.finalidade", cfg.CND_FINALIDADE)
        self.preencher("cnd.nome", cfg.CND_REQUERENTE_NOME, conferir="texto")
        self.preencher("cnd.documento", cfg.RURAL_REQUERENTE_DOC)
        self.page.keyboard.press("Tab")
        pdf = None
        try:      # o portal baixa o PDF da certidão ao gerar (visto em 11/12/2026: abriu "Salvar como")
            with self.page.expect_download(timeout=30000) as dl:
                self.achar("cnd.gerar").click()
            pdf = Path(dl.value.path()).read_bytes()
        except Exception:
            pass
        limite = time.time() + max(self.t, 45000) / 1000
        while time.time() < limite:
            self.page.wait_for_timeout(700)
            self.checar_desafio()
            linhas = self._linhas_cnd()
            if linhas and (not antes or linhas[0][0] != antes[0][0]):
                c = linhas[0]
                self.foto("certidao_gerada")
                return {"certidao": c[0], "situacao": c[1], "emissao": c[2], "validade": c[4] if len(c) > 4 else "",
                        "contribuinte": mc.group(1).strip() if mc else "", "pdf": pdf if pdf and pdf[:5] == b"%PDF-" else None}
        self.foto("certidao_sem_resposta")
        raise ErroPortal("O portal não mostrou a certidão nova.")

    def _linhas_cnd(self):
        """Linhas do 'Histórico de certidões emitidas' (tabela simples: Certidão | Situação | Emissão | Finalidade | Validade)."""
        out = []
        for r in self.page.locator("table.table tr").all():
            cel = [c.strip() for c in r.locator("td").all_inner_texts()]
            if len(cel) >= 3 and re.match(r"\d+/\d{4}", cel[0]):
                out.append(cel)
        return out

    def checar_ja_pedido(self, inscricao, enviar):
        """Antes de declarar: o ITBI deste imóvel já foi pedido (até à mão)? Pesquisa pela inscrição em ITBI Online › Pesquisa.
        - declaração recente 'Aguardando análise' ou 'Deferido' → no envio real PARA (seria pedido em dobro); no teste só avisa;
        - só declarações 'Indeferido' → avisa e segue (pedir de novo depois de indeferido é normal)."""
        insc = so_digitos(inscricao)
        if not insc:
            return
        self.etapa("duplicada", f"Conferindo se o ITBI da inscrição {insc} já foi pedido no portal")
        self.page.goto(_url(self.S["rotas"]["pesquisa_itbi"]), wait_until="domcontentloaded", timeout=self.t)
        self.preencher("guia.inscricao", insc)
        self.achar("guia.pesquisar").click()
        limite = time.time() + self.t / 1000
        linhas = []
        while time.time() < limite:
            self.page.wait_for_timeout(500)
            if norm("Nenhuma declaração encontrada") in norm(self.texto_tela()):
                return
            if self.page.locator(".dx-data-row").count():
                self.page.wait_for_timeout(500)
                cab = [c.strip() for c in self.page.locator(".dx-header-row td").all_inner_texts()]
                for r in self.page.locator(".dx-data-row").all():
                    cel = [c.strip() for c in r.locator("td").all_inner_texts()]
                    linhas.append({c: cel[i] for i, c in enumerate(cab) if c and i < len(cel)})
                break
        if not linhas:
            return
        hoje = date.today()
        recentes = []
        for l in linhas:
            m = re.match(r"(\d{4})(\d{2})(\d{2})", so_digitos(l.get("Protocolo DTI")))
            try:
                d = date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
            except ValueError:
                d = None
            if d and (hoje - d).days <= cfg.DUPLICADA_DIAS:
                recentes.append((l.get("Protocolo DTI"), (l.get("Situação") or "").strip(), d.strftime("%d/%m/%Y")))
        if not recentes:
            return
        self.foto("ja_pedido")
        ativos = [r for r in recentes if norm(r[1]) != norm("Indeferido")]
        lista = "; ".join(f"{p} ({s or '?'}, {d})" for p, s, d in recentes)
        if ativos and enviar:
            raise DivergenciaPortal(f"O ITBI desta inscrição já foi pedido: {lista}. Não enviei para não pedir em dobro. "
                                    "Se for o mesmo pedido, use 'Já enviei à mão: informar protocolo'.")
        if ativos:
            self.etapa("aviso_duplicada", f"ATENÇÃO: já existe declaração para esta inscrição: {lista}. No envio de verdade o robô vai PARAR.")
        else:
            self.etapa("aviso_duplicada", f"Aviso: esta inscrição já teve declaração INDEFERIDA: {lista}. Pode pedir de novo.")

    def consultar_processo_rural(self, processo, documentos):
        """Protocolo › Pesquisa de Processos (não precisa de login). processo = '50370/2026'.
        documentos = CNPJ do cartório e, se não achar, o CPF da tabeliã."""
        m = re.match(r"\s*(\d+)\s*/\s*(\d{4})", processo or "")
        if not m:
            raise DivergenciaPortal(f"Número de processo inválido: {processo}")
        num, ano = m.groups()
        url = _url(self.S["rotas"]["pesquisa_processo"])
        for doc in [d for d in documentos if d]:
            self.etapa("consulta", f"Consultando o processo {num}/{ano} no portal")
            if self.page.url.split("#")[-1].strip("/") == self.S["rotas"]["pesquisa_processo"]:
                self.page.reload(wait_until="domcontentloaded", timeout=self.t)
            else:
                self.page.goto(url, wait_until="domcontentloaded", timeout=self.t)
            self.preencher("rural_pesq.numero", num)
            self.preencher("rural_pesq.exercicio", ano)
            self.preencher("rural_pesq.documento", doc)
            self.achar("rural_pesq.buscar").click()
            limite = time.time() + self.t / 1000
            tela = ""
            while time.time() < limite:
                self.page.wait_for_timeout(500)
                self.checar_desafio()
                tela = self.texto_tela()
                if "Situação do processo:" in tela or norm("não encontrado") in norm(tela) or norm("nenhum processo") in norm(tela):
                    break
            ms = re.search(r"Situação do processo:\s*([^\n]+)", tela)
            if not ms:
                continue      # tenta o outro documento (exceção: processo aberto com o CPF da tabeliã)
            ocorr = []
            for r in self.page.locator(".dx-data-row").all():
                cel = [c.strip() for c in r.locator("td").all_inner_texts()]
                tem_anexo = r.locator("i.fa-paperclip").count() > 0
                txt = " | ".join(c for c in cel if c)
                ocorr.append({"texto": re.sub(r"\s+", " ", txt)[:400], "anexo": tem_anexo})
            self.foto("consulta_processo")
            res = {"situacao": ms.group(1).strip(), "justificativa": "", "observacoes": "", "guia_pdf": None, "ocorrencias": ocorr[:10]}
            guia = next((i for i, o in enumerate(ocorr) if o["anexo"] and "GUIA" in norm(o["texto"])), None)
            if guia is not None:
                res["guia_no_portal"] = ocorr[guia]["texto"]
                clipe = self.page.locator(".dx-data-row").nth(guia).locator("i.fa-paperclip").first
                res["guia_pdf"] = self._baixar_pdf(clipe)
                if res["guia_pdf"] is None:
                    self.foto("guia_rural_depois_do_clique")
            return res
        self.foto("processo_nao_encontrado")
        return {"situacao": "Não encontrado", "justificativa": "", "observacoes": "", "guia_pdf": None}

    def _baixar_pdf(self, botao):
        """O botão pode baixar o arquivo ou abrir o PDF numa aba nova: trata os dois."""
        try:
            with self.page.expect_download(timeout=20000) as dl:
                botao.click()
            caminho = dl.value.path()
            return Path(caminho).read_bytes()
        except Exception:
            pass
        try:
            with self.page.context.expect_page(timeout=15000) as nova:
                botao.click()
            aba = nova.value
            aba.wait_for_load_state("load", timeout=self.t)
            r = self.page.context.request.get(aba.url)
            aba.close()
            if r.ok and r.body()[:5] == b"%PDF-":
                return r.body()
        except Exception as e:
            log.warning("não consegui baixar a guia: %s", e)
        return None

    # ───────── imóvel RURAL: Protocolo › Abertura de Processos ─────────
    def executar_rural(self, anexos, enviar=False, ja_logado=False):
        if not ja_logado:
            self.login(cfg.PORTAL_USUARIO, cfg.PORTAL_SENHA)
        self.etapa("abrir", "Imóvel RURAL: abrindo Protocolo › Abertura de Processos")
        self.page.goto(_url(self.S["rotas"]["abertura_processo"]), wait_until="domcontentloaded", timeout=self.t)
        self.checar_desafio()
        if self.S["rotas"]["login"] in self.page.url:
            raise ErroPortal("O portal voltou para a tela de login (sessão expirou).")
        self.etapa("processo", "Preenchendo assunto e descrição")
        ent = self.achar("rural.entidade", espera_ms=4000, obrigatorio=False)
        if ent is not None:
            self.escolher("rural.entidade", "Município de Toledo", contem=True)
        self.escolher("rural.assunto", cfg.RURAL_ASSUNTO, contem=True)
        self.page.wait_for_timeout(800)           # as instruções aparecem depois de escolher o assunto
        self.marcar("rural.aceito", True)
        self.preencher("rural.descricao", cfg.RURAL_DESCRICAO, conferir="texto")
        self.etapa("requerente", "Preenchendo o requerente (cartório)")
        sig = self.achar("rural.sigilo", espera_ms=2000, obrigatorio=False)
        if sig is not None:
            self.escolher("rural.sigilo", "Não")
        self.preencher("rural.requerente_doc", cfg.RURAL_REQUERENTE_DOC)
        self.page.keyboard.press("Tab")           # o portal busca o cadastro ao sair do campo
        razao = ""
        limite = time.time() + self.t / 1000
        while time.time() < limite:
            self.page.wait_for_timeout(500)
            el = self.achar("rural.razao_social", espera_ms=500, obrigatorio=False)
            razao = el.input_value().strip() if el is not None else ""
            if razao:
                break
        if "TABELION" not in norm(razao).upper():   # o portal escreve "TABELIONADO"
            self.foto("requerente_nao_carregou")
            raise DivergenciaPortal(f"O portal não trouxe o cadastro do cartório para o CNPJ {cfg.RURAL_REQUERENTE_DOC} (razão social: '{razao or 'vazio'}').")
        self.marcar("rural.endereco_mesmo", True)
        self.etapa("contato", "Preenchendo os dados de contato")
        self.preencher("rural.contato_nome", cfg.RURAL_CONTATO_NOME, conferir="texto")
        self.preencher("rural.contato_telefone", cfg.RURAL_CONTATO_TELEFONE)
        self.preencher("rural.contato_email", cfg.RURAL_CONTATO_EMAIL, conferir="texto")
        self.preencher("rural.contato_celular", cfg.RURAL_CONTATO_CELULAR)
        self.foto("rural_preenchido")
        for caminho, descricao in anexos:
            self.anexar(caminho, descricao)
        self.foto("pronto_para_gravar")
        res = {"rural": True, "enviado": False}
        if enviar:
            self.etapa("confirmando", "Clicando em Gravar (abertura definitiva do processo)")
            antes = norm(self.texto_tela())
            self.achar("rural.gravar").click()
            sucesso = [norm(t) for t in self.S["rural.sucesso"]["textos"]]
            limite = time.time() + max(self.t, 60000) / 1000
            tela, achou = "", None
            while time.time() < limite:
                self.page.wait_for_timeout(700)
                self.checar_desafio()
                tela = self.texto_tela()
                achou = next((t for t in sucesso if norm(tela).count(t) > antes.count(t)), None)
                if achou:
                    break
            else:
                self.foto("gravar_sem_resposta")
                raise ErroPortal("Sem resposta clara depois de Gravar.")   # o worker trata como VERIFICAR_MANUALMENTE
            self.foto("processo_gravado")
            plana = re.sub(r"\s+", " ", tela)
            i = norm(plana).find(achou)
            trecho = plana[max(0, i - 150): i + 200]
            m = re.search(r"(\d{1,7}\s*/\s*\d{4}|\d{5,})", trecho)
            res.update({"protocolo": m.group(1) if m else "", "mensagem": trecho, "enviado": True})
            self.etapa("confirmado", "Processo aberto no portal")
        else:
            self.etapa("teste_concluido", "MODO TESTE (rural): processo preenchido e anexado; 'Gravar' NÃO foi clicado.")
        res["relatorio"] = self.relatorio
        return res

    # ───────── roteiro completo de UMA declaração ─────────
    def executar(self, decl, anexos, vendedores_esperados, enviar=False, ja_logado=False):
        if eh_rural(decl):
            return self.executar_rural(anexos, enviar=enviar, ja_logado=ja_logado)
        if not ja_logado:
            self.login(cfg.PORTAL_USUARIO, cfg.PORTAL_SENHA)
        if cfg.DUPLICADA_DIAS:
            self.checar_ja_pedido(decl["imovel"].get("inscricao"), enviar)
        self.abrir_declaracao()
        portal_imovel = self.pesquisar_imovel(decl["imovel"], vendedores_esperados)
        parcial = float(str(decl.get("fracao_transmitida") or 100)) < 100
        for c in decl["compradores"]:
            self.adicionar_comprador(c, parcial)
        self.preencher_transacao(decl["transacao"])
        for caminho, descricao in anexos:
            self.anexar(caminho, descricao)
        self.conferir_tela(decl)
        self._valor_esperado = decl["transacao"]["valor"]
        res = {"imovel_portal": portal_imovel, "enviado": False}
        if enviar:
            res.update(self.confirmar())
            res["enviado"] = True
        else:
            self.etapa("teste_concluido", "MODO TESTE: tudo preenchido e conferido; 'Confirmar Declaração' NÃO foi clicado.")
        res["relatorio"] = self.relatorio
        return res


def eh_rural(decl):
    return norm((decl.get("imovel") or {}).get("cadastro") or "") == norm("Imóvel rural")


def roteiro_simulado(decl, anexos, enviar):
    """MODO_PORTAL=simulacao: não abre navegador; mostra o que seria feito (útil sem credenciais)."""
    if eh_rural(decl):
        passos = ["Entrar no portal com o login do cartório", "Abrir Protocolo › Abertura de Processos",
                  f"Assunto = {cfg.RURAL_ASSUNTO}; marcar 'Li e aceito'; Descrição = {cfg.RURAL_DESCRICAO}",
                  f"Requerente = cartório ({cfg.RURAL_REQUERENTE_DOC}); endereço do assunto = mesmo do requerente",
                  f"Contato = {cfg.RURAL_CONTATO_NOME}; {cfg.RURAL_CONTATO_TELEFONE}; {cfg.RURAL_CONTATO_EMAIL}; {cfg.RURAL_CONTATO_CELULAR}"]
        passos += [f"Anexar: {d}" for _, d in anexos]
        passos.append("Clicar em Gravar" if enviar else "PARAR antes de 'Gravar' (teste)")
        return {"simulacao": True, "rural": True, "enviado": False, "relatorio": [{"etapa": "simulacao", "mensagem": p} for p in passos]}
    passos = ["Entrar no portal com o login do cartório", "Abrir ITBI Online › Declaração",
              f"Cadastro do imóvel = {decl['imovel'].get('cadastro')}; Tipo de pesquisa = Nº Inscrição; Inscrição = {decl['imovel']['inscricao']}; Pesquisar"]
    passos += [f"Adicionar comprador {c['nome']} ({c['documento']}) — {c['percentual']}%{' — principal' if c.get('principal') else ''}" for c in decl["compradores"]]
    tr = decl["transacao"]
    passos.append(f"Alíquota = {tr['aliquota']}; Data = {tr['data']}; Tipo de instrumento = {tr.get('tipo_instrumento') or '(vazio)'}; Valor = {dinheiro_br(tr['valor'])}")
    passos += [f"Anexar: {d}" for _, d in anexos]
    passos.append("Clicar em Confirmar Declaração" if enviar else "PARAR antes de 'Confirmar Declaração' (teste)")
    return {"simulacao": True, "enviado": False, "relatorio": [{"etapa": "simulacao", "mensagem": p} for p in passos]}


def abrir_navegador(pw, headless):
    """Abre o Chromium do Playwright; se ele não foi baixado (rede bloqueada),
    usa o Google Chrome ou o Edge já instalados no computador."""
    erro = None
    for canal in (None, "chrome", "msedge"):
        try:
            return pw.chromium.launch(headless=headless, channel=canal) if canal else pw.chromium.launch(headless=headless)
        except Exception as e:  # executável ausente
            erro = e
    raise erro
