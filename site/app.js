/* ============================================================================
 * CONTROLE DE ESCRITURAS — front-end (HTML + CSS + JavaScript puro, nada para instalar)
 * 1º Tabelionato de Notas de Toledo
 *
 * Lê, edita e adiciona escrituras direto na planilha do Google, via Apps Script (backend/Code.gs).
 * Acesso: usuário + senha (sem 2FA). O 1º administrador nasce no Apps Script (criarAdmin);
 * os demais usuários são criados aqui no site, no botão "Usuários" (só administrador).
 *
 * >>> ÚNICA COISA QUE VOCÊ PRECISA MUDAR: a linha API_URL logo abaixo. <<<
 * ========================================================================== */
(function () {
  'use strict';

  // ───────────────────────── CONFIGURAÇÃO ─────────────────────────
  // ╔══════════════════════════════════════════════════════════════════════════════════╗
  // ║  ★ CONFIGURAÇÃO OBRIGATÓRIA ★  Cole abaixo a URL da implantação do Apps Script.   ║
  // ║  Ela começa com https://script.google.com/ e termina em /exec  (veja o GUIA.md).  ║
  // ║  Só o endereço entre as aspas muda — não apague as aspas nem o ponto e vírgula.   ║
  // ╚══════════════════════════════════════════════════════════════════════════════════╝
  const API_URL = 'https://script.google.com/macros/s/AKfycbwmy2cSrdQjitr6xmurG_7y-ewsiyr_4hiDPEwule9617Q22fT_TNmmLG_bY9tGB1piMw/exec';   // termina em /exec
  // Trava de segurança: o login só é enviado para o Google (https) — ou para um teste local. Qualquer outro endereço é recusado.
  const API_CONFIGURADA = /^https:\/\/script\.google\.com\/.+\/exec$/.test(API_URL) || /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?\//.test(API_URL);
  const DEBOUNCE_BUSCA_MS = 160;                      // espera a pessoa parar de digitar antes de filtrar
  const TITULO = 'Controle de Escrituras';            // título do topo
  const ATUALIZAR_A_CADA_MS = 30000;                  // busca mudanças feitas por outras pessoas a cada 30 s
  const LINHAS_POR_PAGINA = 300;                      // quantas linhas desenhar por vez (a busca/filtro olha TODAS)

  // Colunas na MESMA ordem da planilha (A–Q). "w" = largura em pixels; "al": c = centralizado.
  const COLUNAS = [
    { key: 'ficha',             label: 'FICHA',                          w: 96,  tipo: 'num',   cls: 'num' },
    { key: 'tipo',              label: 'TIPO DE ESCRITURA',              w: 380, tipo: 'lista'  },
    { key: 'status',            label: 'STATUS',                         w: 220, tipo: 'lista', cls: 'c' },
    { key: 'custas',            label: 'CUSTAS',                         w: 190, tipo: 'lista'  },
    { key: 'funrejus',          label: 'FUNREJUS',                       w: 110, tipo: 'lista'  },
    { key: 'dataLavratura',     label: 'DATA DE LAVRATURA',              w: 118, tipo: 'data',  cls: 'dt' },
    { key: 'dataAssinatura',    label: 'DATA DE ASSINATURA',             w: 128, tipo: 'data',  cls: 'dt' },
    { key: 'video',             label: 'VÍDEO',                          w: 165, tipo: 'lista'  },
    { key: 'debitos',           label: 'DÉBITOS',                        w: 120, tipo: 'lista'  },
    { key: 'itbi',              label: 'ITBI/ITCMD',                     w: 230, tipo: 'texto'  },
    { key: 'itbiLimite',        label: 'DATA LIMITE PGTO ITBI/ITCMD',    w: 176, tipo: 'data',  cls: 'dt' },
    { key: 'itbiPagamento',     label: 'PAGAMENTO ITBI/ITCMD',           w: 130, tipo: 'lista'  },
    { key: 'registro',          label: 'REGISTRO DE IMÓVEL',             w: 150, tipo: 'texto'  },
    { key: 'registroLimite',    label: 'DATA LIMITE REGISTRO DE IMÓVEL', w: 176, tipo: 'data',  cls: 'dt' },
    { key: 'registroPagamento', label: 'PAGAMENTO REGISTRO DE IMÓVEIS',  w: 170, tipo: 'lista'  },
    { key: 'observacoes',       label: 'OBSERVAÇÕES',                    w: 400, tipo: 'longo'  },
    { key: 'protocolo',         label: 'PROTOCOLO',                      w: 160, tipo: 'proto', cls: 'mono' }   // coluna Q (nova)
  ];
  const COL = Object.fromEntries(COLUNAS.map(c => [c.key, c]));

  // Como os campos são agrupados na janela de edição.
  const GRUPOS = [
    ['Identificação',       ['ficha', 'protocolo', 'tipo']],
    ['Situação',            ['status', 'custas', 'funrejus', 'video', 'debitos']],
    ['Datas',               ['dataLavratura', 'dataAssinatura']],
    ['ITBI / ITCMD',        ['itbi', 'itbiLimite', 'itbiPagamento']],
    ['Registro de imóveis', ['registro', 'registroLimite', 'registroPagamento']],
    ['Observações',         ['observacoes']]
  ];

  // Listas padrão (usadas se a planilha não tiver a aba AUX). Se existir AUX, as listas dela substituem estas.
  const OPCOES = {
    tipo: ['ESCRITURA PÚBLICA DE COMPRA E VENDA', 'ESCRITURA PÚBLICA DE COMPRA E VENDA COM ALIENAÇÃO FIDUCIÁRIA EM GARANTIA',
      'ESCRITURA PÚBLICA DE COMPRA E VENDA COM CONDIÇÃO RESOLUTIVA', 'ESCRITURA PÚBLICA DE PERMUTA COM TORNA',
      'ESCRITURA PÚBLICA DE DAÇÃO EM PAGAMENTO', 'ESCRITURA PÚBLICA DE DOAÇÃO', 'ESCRITURA PÚBLICA DE DIVÓRCIO E PARTILHA DE BENS',
      'ESCRITURA PÚBLICA DE INVENTÁRIO E PARTILHA DE BENS', 'ESCRITURA PÚBLICA DE CONSTITUIÇÃO DE DIREITO REAL DE SERVIDÃO DE PASSAGEM'],
    status: ['AGUARDANDO ASSINATURA', 'ASSINADO', 'DILIGÊNCIA PENDENTE', 'FINALIZADO'],
    custas: ['AGUARDANDO PAGAMENTO', 'PAGAMENTO PARCIAL', 'PAGAMENTO INTEGRAL', 'PAGAMENTO CONCLUÍDO'],
    funrejus: ['QUITADO', 'PENDENTE'],
    video: ['NÃO NECESSÁRIO', 'CONCLUÍDO'],
    debitos: ['NEGATIVO', 'POSITIVO', 'POSI/NEG', 'QUITADO', 'NOTIFICADO', 'ND'],
    itbiPagamento: ['PENDENTE', 'PAGO'],
    registroPagamento: ['PRENOTADO', 'NOTA DE EXIGÊNCIA', 'REGISTRADO/AVERBADO']
  };

  // Status → cor do "chip". ASSINADO (verde) e AGUARDANDO ASSINATURA (rosa) seguem o print;
  // DILIGÊNCIA PENDENTE (âmbar) e FINALIZADO (azul) foram ASSUMIDOS — ajuste aqui e em style.css (.st-*).
  const STATUS = {
    'AGUARDANDO ASSINATURA': { cls: 'st-aguarda', rotulo: 'Aguardando assinatura' },
    'ASSINADO':              { cls: 'st-ok',      rotulo: 'Assinadas' },
    'DILIGENCIA PENDENTE':   { cls: 'st-dilig',   rotulo: 'Diligência pendente' },
    'FINALIZADO':            { cls: 'st-final',   rotulo: 'Finalizadas' }
  };

  // ───────────────────────── filtros e prazos ─────────────────────────
  // Um filtro para cada coluna de lista. O id do <select> é 'f' + chave (ex.: fStatus, fCustas, fFunrejus…).
  const VAZIO = '__vazio__';
  const FILTROS = [
    { key: 'status',            rotulo: 'Status' },
    { key: 'custas',            rotulo: 'Custas' },
    { key: 'funrejus',          rotulo: 'Funrejus' },
    { key: 'video',             rotulo: 'Vídeo' },
    { key: 'debitos',           rotulo: 'Débitos' },
    { key: 'itbiPagamento',     rotulo: 'Pgto ITBI/ITCMD' },
    { key: 'registroPagamento', rotulo: 'Registro' },
    { key: 'tipo',              rotulo: 'Tipo' },
    { key: 'prazoItbi',         rotulo: 'Prazo ITBI',   prazo: 'itbi' },
    { key: 'prazoRegistro',     rotulo: 'Prazo registro',     prazo: 'registro' }
  ];
  const arr = v => Array.isArray(v) ? v : v ? [v] : [];          // cada filtro guarda uma LISTA de valores (escolha múltipla)
  function alternar(k, v) {                                       // escolher marca/desmarca; "Todos" limpa aquele filtro
    if (!v) delete S.f[k]; else { const a = arr(S.f[k]); S.f[k] = a.includes(v) ? a.filter(x => x !== v) : a.concat(v); if (!S.f[k].length) delete S.f[k]; }
    S.mostrar = LINHAS_POR_PAGINA; montarFiltros(); desenhar(); voltarTopo();
  }
  const idFiltro = k => 'f' + k.charAt(0).toUpperCase() + k.slice(1);

  // Prazo = 1 mês até a data limite. Faltando ≥15 dias: azul · 5 a 14: amarelo · últimos 5 dias (4 a 0): laranja · passou: vermelho.
  // Se já foi pago/registrado, não alerta mais.
  const PRAZOS = {
    itbi:     { limite: 'itbiLimite',     pgto: 'itbiPagamento',     pagos: ['PAGO'] },
    registro: { limite: 'registroLimite', pgto: 'registroPagamento', pagos: ['REGISTRADO/AVERBADO'] }
  };
  const FAIXAS = { azul: 'No prazo (azul)', amarelo: 'Atenção (amarelo)', laranja: 'Últimos 5 dias (laranja)', vermelho: 'Vencido (vermelho)' };
  const DIA_MS = 86400000;
  let cachePz = new WeakMap(), diaPz = '';          // cada linha calcula seu prazo uma vez por dia (não a cada redesenho)
  function prazo(l, qual) {
    const dia = new Date().toDateString(); if (dia !== diaPz) { diaPz = dia; cachePz = new WeakMap(); }
    let m = cachePz.get(l); if (!m) cachePz.set(l, m = {});
    return qual in m ? m[qual] : (m[qual] = calcPrazo(l, qual));
  }
  function calcPrazo(l, qual) {
    const cfg = PRAZOS[qual], d = parseData(l[cfg.limite]);
    if (!d) return null;
    if (cfg.pagos.includes(norm(l[cfg.pgto]))) return { faixa: 'pago', dica: 'Já pago/registrado' };
    const t = new Date(); const rest = Math.round((d - new Date(t.getFullYear(), t.getMonth(), t.getDate())) / DIA_MS);
    const faixa = rest < 0 ? 'vermelho' : rest <= 4 ? 'laranja' : rest <= 14 ? 'amarelo' : 'azul';
    const dica = rest < 0 ? `Vencido há ${-rest} dia${rest === -1 ? '' : 's'}` : rest === 0 ? 'Vence hoje' : `Faltam ${rest} dia${rest === 1 ? '' : 's'}`;
    return { faixa, rest, dica };
  }
  // Visões rápidas (1 clique) + contadores de urgência. Combinam com a busca e com os filtros.
  const temFaixa = (l, f) => ['itbi', 'registro'].some(q => { const p = prazo(l, q); return p && p.faixa === f; });
  const VISOES = [
    { key: 'vencido',  rotulo: 'Vencidos',               cls: 'pz-vermelho', dica: 'Escrituras com algum prazo vencido (ITBI/ITCMD ou registro)', teste: l => temFaixa(l, 'vermelho') },
    { key: 'laranja',  rotulo: 'Últimos 5 dias',         cls: 'pz-laranja',  dica: 'Prazo acaba nos próximos 5 dias',                             teste: l => temFaixa(l, 'laranja') },
    { key: 'amarelo',  rotulo: 'Atenção',                cls: 'pz-amarelo',  dica: 'Entre 5 e 14 dias para o prazo',                              teste: l => temFaixa(l, 'amarelo') },
    { key: 'azul',     rotulo: 'No prazo',               cls: 'pz-azul',     dica: '15 dias ou mais para o prazo',                                teste: l => temFaixa(l, 'azul') },
    { key: 'pago',     rotulo: 'Pagos',                  cls: 'pz-pago',     dica: 'ITBI/ITCMD pago ou registro concluído',                       teste: l => temFaixa(l, 'pago') },
    { key: 'itbiPend', rotulo: 'ITBI pendente',          cls: '',            dica: 'Pagamento do ITBI/ITCMD ainda pendente',                      teste: l => norm(l.itbiPagamento) === 'PENDENTE' },
    { key: 'exigencia', rotulo: 'Exigência no registro', cls: '',            dica: 'Registro com nota de exigência',                              teste: l => norm(l.registroPagamento) === 'NOTA DE EXIGENCIA' },
    { key: 'custasAb', rotulo: 'Custas em aberto',       cls: '',            dica: 'Custas aguardando pagamento ou com pagamento parcial',        teste: l => ['AGUARDANDO PAGAMENTO', 'PAGAMENTO PARCIAL'].includes(norm(l.custas)) }
  ];
  const refsVisao = {}, refsAlerta = {};
  const cacheBusca = new WeakMap(), cacheTs = new WeakMap();
  const textoBusca = l => { let t = cacheBusca.get(l); if (t === undefined) { t = norm(COLUNAS.map(c => l[c.key]).join(' | ')); cacheBusca.set(l, t); } return t; };
  const tsData = (l, k) => { let m = cacheTs.get(l); if (!m) cacheTs.set(l, m = {}); return k in m ? m[k] : (m[k] = parseData(l[k])); };
  const addMes = d => { const r = new Date(d.getFullYear(), d.getMonth() + 1, 1); r.setDate(Math.min(d.getDate(), new Date(r.getFullYear(), r.getMonth() + 1, 0).getDate())); return r; };
  const fmtData = d => String(d.getDate()).padStart(2, '0') + '/' + String(d.getMonth() + 1).padStart(2, '0') + '/' + d.getFullYear();
  const qualPrazo = c => c.key === 'itbiLimite' ? 'itbi' : c.key === 'registroLimite' ? 'registro' : null;
  function pilulaPrazo(l, qual, texto) {
    const p = prazo(l, qual); if (!p) return null;
    const suf = p.faixa === 'pago' ? '' : p.rest < 0 ? ' · VENC.' : p.rest === 0 ? ' · HOJE' : ' · ' + p.rest + 'd';   // além da cor: quantos dias faltam
    return h('span', { class: 'pz pz-' + p.faixa, title: p.dica, 'aria-label': texto + ' — ' + p.dica, text: texto + suf });
  }

  // Preferências visuais (painel de testes dos 3 pontinhos): ficam neste aparelho.
  const PREFS_PADRAO = { densidade: 'normal', letra: 'normal', zebra: true, resumo: true, copiar: true, ocultas: [] };
  let PREFS = (() => { try { return Object.assign({}, PREFS_PADRAO, JSON.parse(localStorage.getItem('prefsVisuais') || '{}')); } catch (_) { return Object.assign({}, PREFS_PADRAO); } })();
  const colunasVis = () => COLUNAS.filter(c => c.key === 'ficha' || !PREFS.ocultas.includes(c.key));   // a ficha nunca some

  // ───────────────────────── estado ─────────────────────────
  const S = {
    linhas: [],            // escrituras vindas da planilha
    busca: '', f: {}, obs: '', visao: '', ver: '', restaurou: false, provisoria: '', ultimaSync: 0, sigOpcoes: '', imprimindo: false, sujoFn: null,        // f = filtros ativos (chave da coluna → valor escolhido)
    ordem: null, dir: 1,   // ordenação clicando no título da coluna
    mostrar: LINHAS_POR_PAGINA,
    token: '', eu: null,   // login atual (token assinado pelo servidor) e dados da pessoa
    carregando: false, primeiraCarga: true, modalAberto: false,
    destaque: '',          // ficha que acabou de ser salva (pisca na lista)
    celular: window.matchMedia('(max-width: 760px)')
  };

  // ───────────────────────── utilidades ─────────────────────────
  const $ = id => document.getElementById(id);
  const norm = s => String(s == null ? '' : s).normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase().trim();

  function h(tag, props, ...filhos) {            // cria elementos SEM innerHTML (nada de HTML injetado)
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'value') el.value = v;
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, '');
      else el.setAttribute(k, v);
    }
    for (const f of filhos.flat(Infinity)) {
      if (f == null || f === false) continue;
      el.append(f.nodeType ? f : document.createTextNode(String(f)));
    }
    return el;
  }
  const NS = 'http://www.w3.org/2000/svg';
  const ICONES = { ok: 'M5 12.5l4.5 4.5L19 7.5', alerta: 'M12 7v6M12 17h.01M10.3 3.9 2.6 17.2A2 2 0 0 0 4.3 20h15.4a2 2 0 0 0 1.7-2.8L13.7 3.9a2 2 0 0 0-3.4 0Z' };
  function icone(nome) {
    const s = document.createElementNS(NS, 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true');
    const p = document.createElementNS(NS, 'path'); p.setAttribute('d', ICONES[nome]); s.append(p); return s;
  }
  function toast(msg, erro) {
    const t = h('div', { class: 'toast' + (erro ? ' err' : ''), role: 'status' }, icone(erro ? 'alerta' : 'ok'), h('span', { text: msg }));
    $('toastRoot').append(t); setTimeout(() => t.remove(), erro ? 6000 : 4200);
  }
  function lsGet(k) { try { return localStorage.getItem(k) || sessionStorage.getItem(k); } catch (_) { return null; } }
  function lsSet(k, v, lembrar) { try { (lembrar ? localStorage : sessionStorage).setItem(k, v); (lembrar ? sessionStorage : localStorage).removeItem(k); } catch (_) { /* ok */ } }
  function lembrado() { try { return !!localStorage.getItem('tokenLogin'); } catch (_) { return false; } }
  function lsDel(k) { try { localStorage.removeItem(k); sessionStorage.removeItem(k); } catch (_) { /* ok */ } }
  const parseData = s => {
    const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(String(s || '').trim());
    if (!m) return null;
    const d = new Date(+m[3], +m[2] - 1, +m[1]);
    return d.getFullYear() === +m[3] && d.getMonth() === +m[2] - 1 && d.getDate() === +m[1] ? d : null;
  };
  const hora = t => new Date(t || Date.now()).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  const metaStatus = v => STATUS[norm(v)];
  function chip(valor) {
    if (!valor) return null;
    const m = metaStatus(valor);
    return h('span', { class: 'chip ' + (m ? m.cls : 'st-outro'), text: valor });
  }

  // ───────────────────────── comunicação com o Apps Script ─────────────────────────
  class ApiErro extends Error { constructor(code, msg, atual) { super(msg); this.code = code; this.atual = atual; } }

  async function api(acao, dados) {
    if (!API_CONFIGURADA) throw new ApiErro('config', API_URL.indexOf('COLE_AQUI') === 0 ? 'Falta colar a URL do Apps Script no topo do app.js (veja o GUIA.md).' : 'A API_URL do app.js parece errada: ela precisa começar com https://script.google.com/ e terminar em /exec (veja o GUIA.md).');
    const ctl = new AbortController(); const to = setTimeout(() => ctl.abort(), 45000);
    let r;
    try {
      // "text/plain" evita a pré-verificação (preflight) de CORS, que o Apps Script não responde.
      r = await fetch(API_URL, {
        method: 'POST', redirect: 'follow', credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer', signal: ctl.signal,
        headers: { 'Content-Type': 'text/plain;charset=utf-8' },
        body: JSON.stringify(Object.assign({ action: acao, token: S.token }, dados || {}))
      });
    } catch (e) { throw new ApiErro('rede', 'Sem conexão com o servidor. Verifique a internet e a URL do app.js.'); }
    finally { clearTimeout(to); }
    let j;
    try { j = await r.json(); } catch (_) { throw new ApiErro('resposta', 'O servidor respondeu algo que não é JSON. Confira se a implantação está como "Qualquer pessoa" e se a URL termina em /exec.'); }
    if (j && j.ok) return j;
    if (j && j.code === 'auth') sair(j.message);                              // login vencido: volta para a tela de entrada
    throw new ApiErro((j && j.code) || 'erro', (j && j.message) || 'Erro desconhecido.', j && j.atual);
  }

  // ───────────────────────── carregar e desenhar ─────────────────────────
  function marcarSync(estado, texto, dica) { const s = $('sync'); s.className = 'sync' + (estado ? ' ' + estado : ''); s.textContent = texto || ''; s.title = dica || ''; }

  // Reaproveita o MESMO objeto das linhas que não mudaram: os caches (busca, prazo, linhas já montadas) continuam valendo.
  function reconciliar(novas) {
    const antigas = new Map(S.linhas.map(l => [String(l.ficha), l]));
    return novas.map(n => { const o = antigas.get(String(n.ficha)); return o && JSON.stringify(o) === JSON.stringify(n) ? o : n; });
  }

  async function carregar(silencioso) {
    if (S.carregando || !S.token) return;
    S.carregando = true;
    if (S.primeiraCarga) mostrarSkel(true); else marcarSync('ocupado', 'Sincronizando…');
    try {
      const r = await api('listar', { ver: S.ver });
      if (r.igual) {                                                           // nada mudou na planilha: não baixa, não redesenha
        if (r.eu) { S.eu = r.eu; mostrarUsuario(); }
        atualizaVisoes(r);
        S.ultimaSync = Date.now(); $('aviso').classList.add('hidden'); marcarSync('', 'Atualizado às ' + hora(S.ultimaSync)); return;
      }
      S.ver = r.ver || ''; atualizaVisoes(r);
      const novas = reconciliar(r.linhas || []), sigOp = JSON.stringify(r.opcoes || {});
      const mudou = S.primeiraCarga || sigOp !== S.sigOpcoes || novas.length !== S.linhas.length || novas.some((l, i) => l !== S.linhas[i]);
      S.linhas = novas; S.sigOpcoes = sigOp; S.primeiraCarga = false; S.ultimaSync = Date.now();
      if (r.eu) { S.eu = r.eu; mostrarUsuario(); }
      for (const [k, v] of Object.entries(r.opcoes || {})) if (OPCOES[k] && v.length) OPCOES[k] = v;
      $('abaNome').textContent = r.aba || 'Controle de escrituras';
      $('aviso').classList.add('hidden');
      marcarSync('', 'Atualizado às ' + hora(S.ultimaSync));
      if (mudou) { const sc = $('tabelaScroll'), topo = sc.scrollTop, wy = window.scrollY; montarFiltros(); desenhar(); sc.scrollTop = topo; window.scrollTo(0, wy); }   // dados iguais = nenhum redesenho
      restaurarUltima();
    } catch (e) {
      if (e.code === 'auth') return;
      if (e.code === 'must_change') { abrirTrocarSenha(true); return; }
      marcarSync('erro', S.ultimaSync ? 'Sem sincronizar · dados das ' + hora(S.ultimaSync) : 'Sem sincronizar', e.message);
      if (!silencioso || !S.linhas.length) { $('avisoTxt').textContent = e.message; $('aviso').classList.remove('hidden'); }
      if (!S.linhas.length) $('contador').textContent = 'Sem dados';
    } finally { S.carregando = false; mostrarSkel(false); }
  }

  function mostrarSkel(on) {
    const sk = $('skel');
    if (on && !sk.firstChild) sk.append(...Array.from({ length: 9 }, () => h('i')));
    sk.classList.toggle('hidden', !on);
  }

  function montarCabecalho() {
    $('colgroup').replaceChildren(...colunasVis().map(c => h('col', { style: 'width:' + c.w + 'px' })));
    const ordenar = c => { if (S.ordem === c.key) { if (S.dir > 0) S.dir = -1; else { S.ordem = null; S.dir = 1; } } else { S.ordem = c.key; S.dir = 1; } montarCabecalho(); desenhar(); };
    $('cabecalho').replaceChildren(...colunasVis().map(c => h('th', { scope: 'col', tabindex: '0', title: 'Clique para ordenar', 'aria-sort': S.ordem === c.key ? (S.dir > 0 ? 'ascending' : 'descending') : 'none',
      onclick: () => ordenar(c), onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ordenar(c); } } },
      h('span', { class: 'seta', text: S.ordem === c.key ? (S.dir > 0 ? '▲' : '▼') : '' }), c.label)));
  }

  function montarFiltros() {
    for (const f of FILTROS) {
      const sel = $(idFiltro(f.key)); if (!sel) continue;
      const marcados = arr(S.f[f.key]), rot = v => v === VAZIO ? '(em branco)' : f.prazo ? FAIXAS[v] : v;
      let valores;
      if (f.prazo) valores = Object.keys(FAIXAS);
      else { const vistos = new Set((OPCOES[f.key] || []).concat(S.linhas.map(l => l[f.key]).filter(Boolean))); valores = [...vistos].sort((a, b) => a.localeCompare(b, 'pt-BR')).concat(VAZIO); }
      sel.replaceChildren(h('option', { value: '', text: marcados.length ? marcados.length + ' escolhido' + (marcados.length > 1 ? 's' : '') + ' · limpar' : 'Todos' }),
        ...valores.map(v => h('option', { value: v, text: (marcados.includes(v) ? '✓ ' : '') + rot(v) })));
      sel.value = '';
    }
    if ($('fObs')) $('fObs').value = S.obs || '';
  }

  // Faixa de numerais no alto: total + um número por status. Clicar filtra a lista.
  function desenharResumo() {
    const cont = {}; for (const l of S.linhas) { const k = norm(l.status); cont[k] = (cont[k] || 0) + 1; }
    const itens = [{ chave: '', rotulo: 'Total de escrituras', n: S.linhas.length, cls: '' }].concat(Object.keys(STATUS).map(k => ({ chave: k, rotulo: STATUS[k].rotulo, n: cont[k] || 0, cls: STATUS[k].cls })));
    $('resumo').replaceChildren(...itens.map(i => {
      const alvo = i.chave ? (S.linhas.find(l => norm(l.status) === i.chave) || {}).status || OPCOES.status.find(o => norm(o) === i.chave) || '' : '';
      const ativo = i.chave ? (arr(S.f.status).length === 1 && norm(arr(S.f.status)[0]) === i.chave) : !arr(S.f.status).length;
      return h('button', { class: 'seg', type: 'button', 'aria-pressed': ativo ? 'true' : 'false', title: i.chave ? 'Filtrar: ' + i.rotulo : 'Mostrar todas',
        onclick: () => { if (ativo || !alvo) delete S.f.status; else S.f.status = [alvo]; S.mostrar = LINHAS_POR_PAGINA; montarFiltros(); desenhar(); } },
        h('span', { class: 'seg-num', text: String(i.n) }),
        h('span', { class: 'seg-rot' }, i.cls ? h('span', { class: 'pt chip ' + i.cls, style: 'padding:0;border:0;width:9px;height:9px;min-width:9px' }) : null, i.rotulo));
    }));
  }

  function filtradas() {
    const q = norm(S.busca), visao = VISOES.find(v => v.key === S.visao), obsQ = norm(S.obs).split(/\s+/).filter(Boolean);
    let lista = S.linhas.filter(l => {
      for (const f of FILTROS) {
        const vs = arr(S.f[f.key]); if (!vs.length) continue;
        if (f.prazo) { const p = prazo(l, f.prazo); if (!p || !vs.includes(p.faixa)) return false; }
        else if (!vs.some(v => v === VAZIO ? !l[f.key] : l[f.key] === v)) return false;
      }
      if (obsQ.length) { const o = norm(l.observacoes); if (!obsQ.every(w => o.includes(w))) return false; }
      if (visao && !visao.teste(l)) return false;
      return !q || textoBusca(l).includes(q);
    });
    if (S.ordem) {
      const c = COL[S.ordem];
      const cmp = (a, b) => {
        const x = a[c.key], y = b[c.key];
        if (x === y) return 0; if (x === '') return 1; if (y === '') return -1;     // vazios sempre no fim
        if (c.tipo === 'num') return Number(x) - Number(y);
        if (c.tipo === 'data') { const dx = tsData(a, c.key), dy = tsData(b, c.key); if (dx && dy) return dx - dy; }
        return String(x).localeCompare(String(y), 'pt-BR', { sensitivity: 'base', numeric: true });
      };
      lista = lista.slice().sort((a, b) => S.dir * cmp(a, b));
    }
    return lista;
  }

  function celula(c, l) {
    const v = l[c.key] || '';
    const td = h('td', { class: [c.cls, v ? '' : 'vazio-cel'].filter(Boolean).join(' '), title: v, 'data-v': v });
    const qp = qualPrazo(c);
    if (c.key === 'status') { const ch = chip(v); if (ch) td.append(ch); else td.textContent = ''; }
    else if (qp && v) { const pz = pilulaPrazo(l, qp, v); if (pz) td.append(pz); else td.textContent = v; }
    else td.textContent = v;
    return td;
  }

  function miniCopiar(valor, rotulo) {                  // no cartão do celular o ícone fica sempre à vista
    const go = e => { e.stopPropagation(); e.preventDefault(); copiarValor(valor); };
    return h('span', { class: 'cp cp-mini', role: 'button', tabindex: '0', title: 'Copiar ' + rotulo, 'aria-label': 'Copiar ' + rotulo, onclick: go, onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') go(e); } }, iconeCopiar());
  }
  function cartao(l) {
    return h('button', { class: 'cartao' + (S.destaque === l.ficha ? ' flash' : ''), type: 'button', 'data-ficha': l.ficha, onclick: () => abrirModal(l) },
      h('div', { class: 'cartao-topo' }, h('span', { class: 'cartao-ficha', text: 'Ficha ' + l.ficha }), miniCopiar(l.ficha, 'ficha'), l.protocolo ? h('span', { class: 'cartao-proto', text: l.protocolo }) : null, l.protocolo ? miniCopiar(l.protocolo, 'protocolo') : null),
      h('p', { class: 'cartao-tipo', text: l.tipo || '—' }),
      chip(l.status),
      h('div', { class: 'cartao-meta' },
        h('span', {}, 'Lavratura ', h('b', { text: l.dataLavratura || '—' })),
        h('span', {}, 'Assinatura ', h('b', { text: l.dataAssinatura || '—' }))),
      (l.itbiLimite || l.registroLimite) ? h('div', { class: 'cartao-meta' },
        l.itbiLimite ? h('span', {}, 'Limite ITBI ', pilulaPrazo(l, 'itbi', l.itbiLimite) || h('b', { text: l.itbiLimite })) : null,
        l.registroLimite ? h('span', {}, 'Limite registro ', pilulaPrazo(l, 'registro', l.registroLimite) || h('b', { text: l.registroLimite })) : null) : null,
      l.observacoes ? h('p', { class: 'cartao-obs', text: l.observacoes }) : null);
  }

  let cacheTr = new WeakMap(), cacheCart = new WeakMap(), diaTr = '';   // linhas já montadas: redesenhar vira só reordenar/mostrar
  function linhaTr(l) {
    let tr = cacheTr.get(l);
    if (!tr) { tr = h('tr', { tabindex: '0', 'data-ficha': l.ficha, onclick: () => abrirModal(l), onkeydown: e => { if (e.key === 'Enter') abrirModal(l); } }, colunasVis().map(c => celula(c, l))); cacheTr.set(l, tr); }
    tr.className = S.destaque === l.ficha ? 'flash' : ''; return tr;
  }
  function cartaoCache(l) {
    let c = cacheCart.get(l); if (!c) { c = cartao(l); cacheCart.set(l, c); }
    c.classList.toggle('flash', S.destaque === l.ficha); return c;
  }
  function desenharVisoes() {
    const cont = {}; for (const v of VISOES) cont[v.key] = 0;
    for (const l of S.linhas) for (const v of VISOES) if (v.teste(l)) cont[v.key]++;
    for (const v of VISOES) { const r = refsVisao[v.key]; if (!r) continue; r.num.textContent = String(cont[v.key]); r.b.setAttribute('aria-pressed', S.visao === v.key ? 'true' : 'false'); r.b.classList.toggle('zero', !cont[v.key]); }
    for (const k of ['vencido', 'laranja']) { const a = refsAlerta[k]; if (!a) continue; a.b.classList.toggle('hidden', !cont[k]); a.num.textContent = String(cont[k]); a.b.setAttribute('aria-pressed', S.visao === k ? 'true' : 'false'); }
  }
  // Lembra o último filtro usado (até sair) e guarda visões favoritas — tudo neste computador, nada vai para a planilha.
  const guardLer = k => { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (_) { return null; } };
  const guardGravar = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* ok */ } };
  let ultimaGuardada = guardLer('ultimaVisao');       // lida uma vez ao abrir a página; vale só para a primeira carga
  const estadoVisao = () => JSON.parse(JSON.stringify({ f: S.f, obs: S.obs, visao: S.visao, busca: S.busca, ordem: S.ordem, dir: S.dir }));
  function aplicarVisao(v) {
    S.f = {}; for (const [k, val] of Object.entries(v.f || {})) { const a = arr(val); if (a.length) S.f[k] = a; } S.obs = v.obs || ''; S.visao = v.visao || ''; S.busca = v.busca || ''; S.ordem = v.ordem || null; S.dir = v.dir || 1; S.mostrar = LINHAS_POR_PAGINA;
    $('busca').value = S.busca; montarCabecalho(); montarFiltros(); desenhar(); voltarTopo();
  }
  function restaurarUltima() {
    if (S.restaurou) return; S.restaurou = true;
    const u = ultimaGuardada; ultimaGuardada = null;
    if (u && (Object.values(u.f || {}).some(v => arr(v).length) || u.obs || u.visao || u.busca)) { aplicarVisao(u); toast('Mantive os filtros da última vez. Use "Limpar filtros" para ver tudo.'); }
    migrarVisoesLocais();
  }
  let selVis = null, btnExcVis = null, visoesServ = {}, sigVis = '';      // visões ficam na CONTA (servidor): valem em qualquer aparelho
  function montarVisoesSalvas(escolhida) {
    if (!selVis) return;
    const nomes = Object.keys(visoesServ).sort((a, b) => a.localeCompare(b, 'pt-BR'));
    selVis.replaceChildren(h('option', { value: '', text: 'Minhas visões…' }), ...nomes.map(n => h('option', { value: n, text: n })));
    selVis.value = escolhida && visoesServ[escolhida] ? escolhida : ''; btnExcVis.classList.toggle('hidden', !selVis.value);
    $('minhasVisoes').classList.toggle('hidden', !nomes.length);                  // só aparece quando existe alguma visão salva
  }
  function atualizaVisoes(r) { if (!r.visoes) return; const sig = JSON.stringify(r.visoes); if (sig === sigVis) return; sigVis = sig; visoesServ = r.visoes; montarVisoesSalvas(selVis ? selVis.value : ''); }
  async function migrarVisoesLocais() {               // visões antigas, guardadas só neste computador, sobem para a conta (uma vez)
    const locais = guardLer('visoesSalvas'); if (!locais || !Object.keys(locais).length) return;
    try {
      let n = 0;
      for (const [nome, est] of Object.entries(locais)) if (!visoesServ[nome]) { const r = await api('visao_salvar', { nome, estado: est }); visoesServ = r.visoes; n++; }
      try { localStorage.removeItem('visoesSalvas'); } catch (_) { /* ok */ }
      sigVis = JSON.stringify(visoesServ); montarVisoesSalvas(); if (n) toast('Suas visões deste computador agora ficam na sua conta e valem em qualquer aparelho.');
    } catch (_) { /* tenta de novo no próximo acesso */ }
  }
  function pedirNomeVisao() {
    if (S.modalAberto) return;
    const ctl = abrirOverlay('', 'Salvar visão', c => {
      const inp = h('input', { id: 'vs_nome', type: 'text', maxlength: '40', placeholder: 'ex.: Vencidos do ITBI', autocomplete: 'off' }), erro = h('p', { class: 'erro', role: 'alert' });
      const salvar = async () => {
        const n = inp.value.trim(); if (!n) { erro.textContent = 'Dê um nome para a visão.'; return; }
        try { const r = await api('visao_salvar', { nome: n, estado: estadoVisao() }); visoesServ = r.visoes; sigVis = JSON.stringify(visoesServ); c.fechar(); montarVisoesSalvas(n); toast('Visão "' + n + '" salva na sua conta (vale em qualquer aparelho).'); }
        catch (e) { if (e.code !== 'auth') erro.textContent = e.message; }
      };
      inp.addEventListener('keydown', e => { if (e.key === 'Enter') salvar(); });
      return [cabecalhoJanela('Visões', 'Salvar visão atual', h('div', { class: 'sub', text: resumoFiltros() }), c.fechar),
        h('div', { class: 'usr-corpo' }, h('div', { class: 'campo' }, h('label', { for: 'vs_nome', text: 'Nome da visão' }), inp), erro),
        h('div', { class: 'modal-f' }, h('button', { class: 'btn', type: 'button', text: 'Cancelar', onclick: c.fechar }), h('button', { class: 'btn primary', type: 'button', text: 'Salvar', onclick: salvar }))];
    });
    ctl.ov.querySelector('.modal').style.maxWidth = '480px'; ctl.ov.querySelector('input').focus();
  }
  function desenharAtivos() {                         // faixa com os filtros em uso, cada um com × (aparece mesmo com o painel fechado)
    const chip = (txt, fn) => h('button', { class: 'chip-ativo', type: 'button', title: 'Tirar este filtro', onclick: fn }, txt + ' ', h('b', { text: '×' }));
    const chips = [];
    for (const f of FILTROS) for (const v of arr(S.f[f.key])) chips.push(chip(f.rotulo + ': ' + (v === VAZIO ? '(em branco)' : f.prazo ? FAIXAS[v] : v), () => alternar(f.key, v)));
    if (S.obs.trim()) chips.push(chip('Observações: "' + S.obs.trim() + '"', () => { S.obs = ''; S.mostrar = LINHAS_POR_PAGINA; montarFiltros(); desenhar(); }));
    const vz = VISOES.find(x => x.key === S.visao); if (vz) chips.push(chip('Visão: ' + vz.rotulo, () => { S.visao = ''; S.mostrar = LINHAS_POR_PAGINA; desenhar(); }));
    if (chips.length) chips.push(h('button', { class: 'btn small', type: 'button', text: 'Salvar visão atual', title: 'Guarda a busca, os filtros e a ordem com um nome, na sua conta', onclick: pedirNomeVisao }));
    $('ativos').replaceChildren(...chips); $('ativos').classList.toggle('hidden', !chips.length);
  }
  const voltarTopo = () => { const sc = $('tabelaScroll'); if (sc) sc.scrollTop = 0; };

  function desenhar() {
    const emFoco = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.ficha : '';   // para não perder o foco do teclado ao redesenhar
    const dia = new Date().toDateString(); if (dia !== diaTr) { diaTr = dia; cacheTr = new WeakMap(); cacheCart = new WeakMap(); }
    desenharResumo(); desenharVisoes();
    for (const f of FILTROS) { const el = $(idFiltro(f.key)); if (el) el.classList.toggle('ativo', arr(S.f[f.key]).length > 0); }
    $('fObs').classList.toggle('ativo', !!S.obs.trim()); desenharAtivos();
    const nAtivos = FILTROS.filter(f => arr(S.f[f.key]).length).length, nPainel = nAtivos + (S.visao ? 1 : 0) + (S.obs.trim() ? 1 : 0);
    $('filtrosQtd').textContent = nPainel ? String(nPainel) : '';
    $('btnLimpar').classList.toggle('hidden', !(S.busca.trim() || nPainel || S.ordem));     // só aparece quando há algo para limpar
    const lista = filtradas(), vis = lista.slice(0, S.mostrar);
    if (S.celular.matches && !S.imprimindo) {
      $('corpo').replaceChildren();
      $('cartoes').replaceChildren(...vis.map(cartaoCache));
    } else {
      $('cartoes').replaceChildren();
      $('corpo').replaceChildren(...vis.map(linhaTr));
    }
    if (emFoco) { const el = document.querySelector('[data-ficha="' + emFoco + '"]'); if (el && el !== document.activeElement) el.focus({ preventScroll: true }); }
    if (S.destaque) { const d = S.destaque; setTimeout(() => { if (S.destaque === d) S.destaque = ''; }, 2000); }
    const total = S.linhas.length;
    $('contador').textContent = S.token ? `${lista.length} de ${total} escrituras exibidas` : '';
    const mais = lista.length - vis.length;
    $('maisWrap').classList.toggle('hidden', mais <= 0);
    $('btnMais').textContent = `Mostrar mais ${Math.min(mais, LINHAS_POR_PAGINA)} (faltam ${mais})`;
    const v = $('vazio');
    if (S.token && !S.primeiraCarga && !lista.length) {
      v.replaceChildren(h('strong', { text: total ? 'Nenhuma escritura com esses filtros' : 'Nenhuma escritura na planilha' }),
        total ? 'Tente outra busca ou clique em "Limpar filtros".' : 'Use "Nova escritura" para cadastrar a primeira.');
      v.classList.remove('hidden');
    } else v.classList.add('hidden');
    if (S.restaurou && S.token) guardGravar('ultimaVisao', estadoVisao());
  }

  // ───────────────────────── janelas (base comum) ─────────────────────────
  const FOCAVEIS = 'button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex="0"]';
  /** Abre uma janela; devolve o controle {fechar, pedir}. "pedir" é o que Esc faz (pode ser trocado, ex.: confirmar descarte). */
  function abrirOverlay(classe, aria, construir) {
    S.modalAberto = true;
    const abridor = document.activeElement;
    const ctl = { fechar: () => { S.modalAberto = false; S.sujoFn = null; ov.remove(); if (abridor && abridor.isConnected) try { abridor.focus(); } catch (_) { /* ok */ } } };
    ctl.pedir = ctl.fechar;
    const conteudo = construir(ctl);
    const ov = h('div', { class: 'overlay ' + classe },
      h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': aria }, conteudo));
    ov.addEventListener('keydown', e => {
      if (e.key === 'Escape') { e.stopPropagation(); ctl.pedir(); return; }
      if (e.key !== 'Tab') return;                                             // mantém o Tab dentro da janela
      const f = [...ov.querySelectorAll(FOCAVEIS)].filter(x => x.offsetParent !== null);
      if (!f.length) return;
      const a = f[0], z = f[f.length - 1];
      if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
      else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
    });
    $('modalRoot').append(ov);
    ctl.ov = ov;
    return ctl;
  }
  const cabecalhoJanela = (eyebrow, titulo, extra, aoFechar) => h('div', { class: 'modal-h' },
    h('div', { class: 'tit' }, eyebrow ? h('p', { class: 'eyebrow', text: eyebrow }) : null, h('h2', { text: titulo }), extra || null),
    h('button', { class: 'btn modal-x', type: 'button', 'aria-label': 'Fechar', text: '✕', onclick: aoFechar }));

  function iconeCopiar() {                              // ícone de "copiar" (duas folhas), desenhado em SVG
    const NS = 'http://www.w3.org/2000/svg', sv = document.createElementNS(NS, 'svg'), pa = document.createElementNS(NS, 'path');
    sv.setAttribute('viewBox', '0 0 24 24'); sv.setAttribute('aria-hidden', 'true'); pa.setAttribute('d', 'M9 9h11v11H9zM5 15V4h11'); sv.append(pa); return sv;
  }
  async function copiarValor(v) {
    v = String(v == null ? '' : v); if (!v) { toast('Nada para copiar.'); return; }
    toast((await copiar(v)) ? 'Copiado: ' + (v.length > 40 ? v.slice(0, 40) + '…' : v) : 'Não consegui copiar — selecione e copie na mão.');
  }
  async function copiar(txt) {
    try { await navigator.clipboard.writeText(txt); return true; } catch (_) { /* tenta o jeito antigo */ }
    try { const t = h('textarea', { style: 'position:fixed;opacity:0' }); t.value = txt; document.body.append(t); t.select(); const ok = document.execCommand('copy'); t.remove(); return ok; } catch (_) { return false; }
  }

  // ───────────────────────── histórico (aba LOG) ─────────────────────────
  const avisoLog = e => e.code === 'bad_request' ? 'O histórico precisa da versão nova do Code.gs: cole o código atualizado no Apps Script e republique a implantação (veja o GUIA.md).' : e.message;
  function itemHistorico(i, restaurar) {
    const partes = String(i.detalhe || '').split(' | ').filter(Boolean);
    return h('li', {}, h('div', { class: 'hist-topo' }, h('b', { text: i.quando }), h('span', { text: i.usuario }), h('span', { class: 'hist-acao', text: i.acao + (i.ficha ? ' · ficha ' + i.ficha : '') })),
      partes.length ? h('ul', { class: 'hist-det' }, partes.map(t => {
        const m = /^(\w+): (.*?) → (.*)$/.exec(t), k = m && m[1], antigo = m ? (m[2] === '—' ? '' : m[2]) : '';
        const pode = typeof restaurar === 'function' && i.acao === 'ALTEROU' && m && COL[k] && k !== 'ficha';
        return h('li', {}, t, pode ? h('button', { class: 'btn small hist-desfazer', type: 'button', text: 'Restaurar valor antigo', title: 'Coloca o valor antigo no campo (você ainda precisa salvar)', onclick: () => restaurar(k, antigo) }) : null);
      })) : null);
  }
  function blocoHistorico(ficha, restaurar) {                      // dentro da janela de edição, só carrega quando a pessoa abre
    const lista = h('div', { class: 'hist-corpo' }); let carregado = false;
    const det = h('details', { class: 'hist', ontoggle: async () => {
      if (!det.open || carregado) return; carregado = true; lista.textContent = 'Carregando histórico…';
      try { const r = await api('log_listar', { ficha: String(ficha) }); lista.replaceChildren(r.itens.length ? h('ul', { class: 'hist-lista' }, r.itens.map(i => itemHistorico(i, restaurar))) : 'Nenhum registro no histórico desta ficha.'); }
      catch (e) { carregado = false; if (e.code !== 'auth') lista.textContent = avisoLog(e); }
    } }, h('summary', { text: 'Histórico desta ficha' }), lista);
    return det;
  }
  function abrirHistorico() {                           // administrador: últimos registros de tudo
    if (S.modalAberto) return;
    const ctl = abrirOverlay('', 'Histórico de alterações', c => {
      const lista = h('div', { class: 'hist-corpo' }, 'Carregando…'), erro = h('p', { class: 'erro', role: 'alert' });
      let itens = [];
      const filtro = h('input', { type: 'search', placeholder: 'Filtrar por ficha, usuário ou texto…', 'aria-label': 'Filtrar histórico', autocomplete: 'off', oninput: () => pintar() });
      const pintar = () => {
        const q = norm(filtro.value), vis = itens.filter(i => !q || norm([i.quando, i.usuario, i.acao, i.ficha, i.detalhe].join(' ')).includes(q));
        lista.replaceChildren(vis.length ? h('ul', { class: 'hist-lista' }, vis.map(i => itemHistorico(i))) : 'Nada encontrado.');
      };
      const ler = async () => { erro.textContent = ''; try { const r = await api('log_listar'); itens = r.itens || []; pintar(); } catch (e) { if (e.code !== 'auth') { lista.textContent = ''; erro.textContent = avisoLog(e); } } };
      ler();
      return [cabecalhoJanela('Administração', 'Histórico de alterações', h('div', { class: 'sub', text: 'Últimos 200 registros da aba LOG' }), c.fechar),
        h('div', { class: 'usr-corpo' }, filtro, lista, erro),
        h('div', { class: 'modal-f' }, h('button', { class: 'btn', type: 'button', text: 'Atualizar', onclick: ler }), h('button', { class: 'btn primary', type: 'button', text: 'Fechar', onclick: c.fechar }))];
    });
    ctl.ov.querySelector('.modal').style.maxWidth = '760px';
  }

  // ───────────────────────── janela de edição / nova escritura (painel lateral) ─────────────────────────
  function abrirModal(linha) {                       // linha == null => nova escritura
    if (S.modalAberto) return;
    const novo = !linha;
    const leitor = !!S.eu && S.eu.perfil === 'leitor';
    const campos = {}, caixas = {}, msgs = {};
    let original = Object.assign({}, linha || {});   // o que a pessoa VIU ao abrir (base para detectar conflito)
    let confirmaDescarte = false, ultima = null;
    const aviso = h('div', { class: 'conflito hidden', role: 'alert' });
    const erro = h('p', { class: 'erro', role: 'alert' });
    const chipLive = h('span');

    const sujo = () => COLUNAS.some(c => campos[c.key].value.trim() !== (novo ? '' : (original[c.key] || '')));
    S.sujoFn = () => !leitor && sujo();                 // usado pelo aviso do navegador ao fechar a aba com alterações
    const atualizaChip = () => { chipLive.replaceChildren(chip(campos.status.value) || ''); };

    const tocados = new Set(); let sugeridoItbi = '';
    const baseLimite = () => new Date();           // o prazo conta a partir do pedido do ITBI (quando o protocolo é colocado) = hoje
    function avisoData(k) {                             // valida enquanto digita (dd/mm/aaaa)
      const v = campos[k].value.trim(), ruim = v.length === 10 && !/[A-Za-z]/.test(v) && !parseData(v);
      caixas[k].classList.toggle('err', ruim); msgs[k].textContent = ruim ? 'Data inválida (dd/mm/aaaa)' : '';
    }
    function sugerirLimite() {                          // protocolo colocado = ITBI pedido hoje → data limite = 1 mês depois (só se vazia ou ainda for a sugestão)
      const k = 'itbiLimite'; if (leitor || tocados.has(k) || !campos.protocolo.value.trim()) return;
      if (!campos[k].value.trim() || campos[k].value === sugeridoItbi) { sugeridoItbi = campos[k].value = fmtData(addMes(new Date())); msgs[k].textContent = 'Sugerida: 1 mês após o pedido do ITBI (hoje) — pode alterar'; }
    }
    function botaoData(c) {
      if (leitor || c.tipo !== 'data') return null;
      const limite = c.key === 'itbiLimite' || c.key === 'registroLimite';
      return h('button', { class: 'btn small ajuda-data', type: 'button', text: limite ? '+1 mês' : 'Hoje',
        title: limite ? 'Preenche com 1 mês depois de hoje (o prazo conta a partir do pedido do ITBI)' : 'Preenche com a data de hoje',
        onclick: () => { const el = campos[c.key]; el.value = limite ? fmtData(addMes(baseLimite())) : fmtData(new Date()); el.dispatchEvent(new Event('input', { bubbles: true })); el.focus(); } });
    }

    const btnCopiarCampo = k => h('button', { class: 'cp', type: 'button', tabindex: '-1', title: 'Copiar ' + COL[k].label.toLowerCase(), 'aria-label': 'Copiar ' + COL[k].label, onclick: () => copiarValor(campos[k].value) }, iconeCopiar());
    function restaurar(k, v) {                          // "desfazer": devolve o valor antigo ao campo; quem salva é você
      const el = campos[k]; if (!el || leitor) return;
      if (el.tagName === 'SELECT' && v && ![...el.options].some(o => o.value === v)) el.append(h('option', { value: v, text: v }));
      el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true }));
      el.scrollIntoView({ block: 'center', behavior: 'smooth' }); toast('Valor antigo colocado em "' + COL[k].label + '". Confira e clique em Salvar alterações.');
    }

    function campo(c) {
      const atual = novo ? '' : (original[c.key] || '');
      let el;
      if (c.tipo === 'lista') {
        const itens = OPCOES[c.key].slice(); if (atual && !itens.includes(atual)) itens.unshift(atual);     // valor antigo da planilha continua visível
        el = h('select', { id: 'f_' + c.key }, h('option', { value: '', text: '—' }), itens.map(o => h('option', { value: o, text: o })));
        el.value = atual;
      } else if (c.tipo === 'longo') {
        el = h('textarea', { id: 'f_' + c.key, rows: '3', value: atual });
      } else {
        el = h('input', { id: 'f_' + c.key, type: 'text', value: atual, autocomplete: 'off', class: c.tipo === 'proto' ? 'mono' : null,
          inputmode: c.tipo === 'num' || c.tipo === 'data' ? 'numeric' : null,
          placeholder: c.tipo === 'data' ? 'dd/mm/aaaa' : c.tipo === 'proto' ? 'ex.: 2026/001234' : null,
          maxlength: c.tipo === 'data' ? '10' : c.tipo === 'proto' ? '30' : null });
        if (c.key === 'ficha' && !novo) el.readOnly = true;
      }
      if (leitor) el.disabled = true;
      if (c.tipo === 'texto' || c.tipo === 'longo' || c.tipo === 'proto') el.addEventListener('input', () => { const a = el.selectionStart, b = el.selectionEnd; el.value = el.value.toUpperCase(); try { el.setSelectionRange(a, b); } catch (_) { /* ok */ } });
      if (c.tipo === 'data') el.addEventListener('input', () => {
        tocados.add(c.key);
        if (/[A-Za-z]/.test(el.value)) return;                                  // aceita texto antigo (ex.: CANCELADA)
        const d = el.value.replace(/\D/g, '').slice(0, 8);
        el.value = d.length > 4 ? `${d.slice(0, 2)}/${d.slice(2, 4)}/${d.slice(4)}` : d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d;
        avisoData(c.key);
      });
      if (c.key === 'protocolo') el.addEventListener('input', () => { if (!original.protocolo) sugerirLimite(); });
      campos[c.key] = el; msgs[c.key] = h('div', { class: 'msg', id: 'm_' + c.key });
      el.setAttribute('aria-describedby', 'm_' + c.key);
      caixas[c.key] = h('div', { class: 'campo' + (c.tipo === 'longo' || c.key === 'tipo' ? ' wide' : '') }, h('div', { class: 'rot' }, h('label', { for: 'f_' + c.key, text: c.label }), btnCopiarCampo(c.key)), botaoData(c) ? h('div', { class: 'linha' }, el, botaoData(c)) : el, msgs[c.key]);
      return caixas[c.key];
    }

    const corpo = h('div', { class: 'modal-b' }, aviso, GRUPOS.map(([titulo, chaves]) =>
      h('fieldset', { class: 'grupo' }, h('h3', { text: titulo }), h('div', { class: 'grade' }, chaves.map(k => campo(COL[k]))))),
      novo ? null : blocoHistorico(original.ficha, leitor ? null : restaurar));
    if (campos.status) campos.status.addEventListener('change', atualizaChip);
    atualizaChip();

    const valida = () => {                                  // espelha as regras do servidor (o servidor é quem manda)
      const erros = {};
      const v = k => campos[k].value.trim();
      if (novo) { if (!v('ficha')) erros.ficha = 'Informe a ficha'; else if (!/^\d{1,9}$/.test(v('ficha'))) erros.ficha = 'Só números'; else if (S.linhas.some(l => Number(l.ficha) === Number(v('ficha')))) erros.ficha = 'Esta ficha já existe'; }
      if (novo && !v('tipo')) erros.tipo = 'Escolha o tipo';
      const pr = v('protocolo').toUpperCase();
      if (pr && pr !== (original.protocolo || '')) {
        if (!/^[A-Z0-9][A-Z0-9\/.\-]{0,29}$/.test(pr)) erros.protocolo = 'Só letras, números, / . e -';
        else if (S.linhas.some(l => l.protocolo && l.protocolo.toUpperCase() === pr && String(l.ficha) !== String(original.ficha))) erros.protocolo = 'Este protocolo já existe';
      }
      for (const c of COLUNAS) if (c.tipo === 'data' && v(c.key) && !parseData(v(c.key)) && v(c.key) !== (original[c.key] || '')) erros[c.key] = 'Data inválida (dd/mm/aaaa)';
      const l = parseData(v('dataLavratura')), a = parseData(v('dataAssinatura'));
      if (l && a && a < l) erros.dataAssinatura = 'Anterior à lavratura';
      if (['ASSINADO', 'FINALIZADO'].includes(v('status')) && !v('dataAssinatura')) erros.dataAssinatura = 'Informe a data de assinatura';
      for (const c of COLUNAS) { caixas[c.key].classList.toggle('err', !!erros[c.key]); msgs[c.key].textContent = erros[c.key] || ''; campos[c.key].setAttribute('aria-invalid', erros[c.key] ? 'true' : 'false'); }
      const primeiro = COLUNAS.find(c => erros[c.key]);
      if (primeiro) { campos[primeiro.key].focus(); campos[primeiro.key].scrollIntoView({ block: 'center', behavior: 'smooth' }); }
      return !primeiro;
    };

    let ctl;
    const cancelar = h('button', { class: 'btn', type: 'button', text: leitor ? 'Fechar' : 'Cancelar' });
    const pedirFechar = () => {
      if (!leitor && sujo() && !confirmaDescarte) {
        confirmaDescarte = true; cancelar.textContent = 'Descartar alterações'; cancelar.classList.add('danger');
        erro.textContent = 'Há alterações não salvas. Aperte Esc de novo ou clique em "Descartar alterações" para sair mesmo assim.'; return;
      }
      ctl.fechar();
    };
    corpo.addEventListener('input', () => { if (confirmaDescarte) { confirmaDescarte = false; cancelar.textContent = 'Cancelar'; cancelar.classList.remove('danger'); erro.textContent = ''; } });
    cancelar.addEventListener('click', pedirFechar);

    const rotSalvar = () => { salvar.replaceChildren(novo ? 'Cadastrar escritura' : 'Salvar alterações'); };
    const salvar = h('button', { class: 'btn primary', type: 'button', onclick: async () => {
      erro.textContent = ''; if (!valida()) { erro.textContent = 'Corrija os campos destacados.'; return; }
      salvar.disabled = true; salvar.replaceChildren(h('span', { class: 'spin-i' }), 'Salvando…');
      try {
        let r;
        if (novo) {
          const dados = {}; for (const c of COLUNAS) dados[c.key] = campos[c.key].value.trim();
          r = await api('adicionar', { dados });
          S.linhas.push(r.escritura);
        } else {
          const alteracoes = {}, base = {};
          for (const c of COLUNAS) { const nv = campos[c.key].value.trim(), ov = original[c.key] || ''; if (c.key !== 'ficha' && nv !== ov) { alteracoes[c.key] = nv; base[c.key] = ov; } }
          ultima = { alteracoes, base };
          if (!Object.keys(alteracoes).length) { ctl.fechar(); toast('Nada foi alterado.'); return; }
          r = await api('editar', { ficha: original.ficha, alteracoes, base });
          const i = S.linhas.findIndex(l => String(l.ficha) === String(original.ficha)); if (i >= 0) S.linhas[i] = r.escritura;
        }
        S.destaque = r.escritura.ficha;
        ctl.fechar(); desenhar(); montarFiltros(); marcarSync('', 'Atualizado às ' + hora());
        toast(novo ? 'Escritura cadastrada na planilha.' : 'Alteração salva na planilha.');
      } catch (e) {
        salvar.disabled = false; rotSalvar();
        if (e.code === 'auth') return;
        if (e.code === 'conflict' && e.atual) {
          const atual = e.atual, meus = ultima ? ultima.alteracoes : {}, bs = ultima ? ultima.base : {};
          const dif = Object.keys(meus).filter(k => (atual[k] || '') !== (bs[k] || '')).map(k =>
            h('tr', {}, h('td', { text: COL[k].label }), h('td', { class: 'v-atual', text: atual[k] || '(vazio)' }), h('td', { class: 'v-meu', text: meus[k] || '(vazio)' })));
          aviso.classList.remove('hidden');
          aviso.replaceChildren(h('b', { text: 'Outra pessoa alterou esta escritura enquanto você editava.' }),
            dif.length ? h('table', { class: 'conf-tab' }, h('thead', {}, h('tr', {}, ['Campo', 'Valor atual na planilha', 'O que você digitou'].map(t => h('th', { text: t })))), h('tbody', {}, dif)) : null,
            h('div', { class: 'conf-acoes' },
              h('button', { class: 'btn small', type: 'button', text: 'Manter minhas alterações', title: 'Mantém só o que você mudou, sobre os valores atuais da planilha', onclick: () => {
                const feitos = new Set(COLUNAS.filter(c => c.key !== 'ficha' && campos[c.key].value.trim() !== (original[c.key] || '')).map(c => c.key));
                original = Object.assign({}, atual);
                for (const c of COLUNAS) if (!feitos.has(c.key)) campos[c.key].value = atual[c.key] || '';
                atualizaChip(); aviso.classList.add('hidden'); erro.textContent = 'Suas alterações foram mantidas sobre os valores atuais. Confira e salve de novo.';
              } }),
              h('button', { class: 'btn small', type: 'button', text: 'Carregar os valores atuais (descarta o que digitei)', onclick: () => {
                original = Object.assign({}, atual);
                for (const c of COLUNAS) campos[c.key].value = atual[c.key] || '';
                atualizaChip(); aviso.classList.add('hidden'); erro.textContent = 'Valores atualizados. Refaça sua alteração, se ainda for necessária.';
              } })));
          aviso.scrollIntoView({ block: 'nearest' });
        } else erro.textContent = e.message;
      }
    } });
    rotSalvar();

    ctl = abrirOverlay('painel', novo ? 'Nova escritura' : 'Editar escritura', c => {
      c.pedir = pedirFechar;
      return [
        cabecalhoJanela(novo ? 'Cadastro' : (leitor ? 'Consulta' : 'Edição'), novo ? 'Nova escritura' : 'Ficha ' + original.ficha,
          novo ? null : h('div', { class: 'sub' }, original.protocolo ? h('span', { text: 'Protocolo ' + original.protocolo }) : null, chipLive), pedirFechar),
        corpo, h('div', { style: 'padding:0 24px' }, erro),
        h('div', { class: 'modal-f' }, cancelar, leitor ? null : salvar)];
    });
    ctl.ov.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); if (!leitor && !salvar.disabled) salvar.click(); } });   // Ctrl+S salva
    (novo ? campos.ficha : (leitor ? cancelar : campos.status)).focus();
  }

  // ───────────────────────── entrada (login) ─────────────────────────
  function mostrarLogin(msg) {
    const g = $('gate'); g.classList.remove('hidden', 'saindo');
    $('gateErro').textContent = msg || ''; $('gateSenha').value = ''; limparErrosLogin();
    $('userbar').classList.add('hidden'); $('btnNova').classList.add('hidden');
    ($('gateUsuario').value ? $('gateSenha') : $('gateUsuario')).focus();
  }
  function limparErrosLogin() {
    for (const [id, f] of [['erroUsuario', 'gateUsuario'], ['erroSenha', 'gateSenha']]) { $(id).textContent = ''; $(f).closest('.fld').classList.remove('err'); $(f).removeAttribute('aria-invalid'); }
  }
  function erroCampo(idErro, idCampo, msg) { $(idErro).textContent = msg; const c = $(idCampo); c.closest('.fld').classList.add('err'); c.setAttribute('aria-invalid', 'true'); }

  function sair(msg) {
    visoesServ = {}; sigVis = ''; montarVisoesSalvas();
    S.restaurou = false; ultimaGuardada = null; S.ver = ''; S.provisoria = '';
    S.f = {}; S.obs = ''; S.visao = ''; S.busca = ''; S.ordem = null; S.dir = 1; $('busca').value = ''; montarCabecalho(); montarFiltros();     // quem entra depois começa com a tela limpa try { localStorage.removeItem('ultimaVisao'); } catch (_) { /* ok */ }
    S.token = ''; S.eu = null; lsDel('tokenLogin'); S.linhas = []; S.primeiraCarga = true;
    document.querySelectorAll('.overlay').forEach(o => o.remove()); S.modalAberto = false;
    $('aviso').classList.add('hidden'); mostrarSkel(false);
    desenhar(); $('contador').textContent = ''; marcarSync('', '');
    mostrarLogin(msg || '');
  }
  function mostrarUsuario() {                          // mostra quem está logado e libera/esconde botões conforme o perfil
    if (!S.eu) return;
    $('userbar').classList.remove('hidden');
    $('userNome').textContent = S.eu.nome;
    $('userPerfil').textContent = S.eu.perfil;
    $('userAvatar').textContent = (S.eu.nome || S.eu.usuario || '?').trim().charAt(0).toUpperCase();
    $('btnUsuarios').classList.toggle('hidden', S.eu.perfil !== 'admin');
    $('btnNova').classList.toggle('hidden', S.eu.perfil === 'leitor');
    $('btnHistorico').classList.toggle('hidden', S.eu.perfil !== 'admin');
    $('btnLab').classList.remove('hidden');
    atualizarSessao();
  }
  // O token carrega a hora em que o login vence (12 h): mostramos isso e avisamos 15 min antes.
  let avisouSessao = false;
  function atualizarSessao() {
    const el = $('userSessao'), fim = Number(String(S.token || '').split('~')[1]) || 0;
    if (!S.token || !fim) { el.textContent = ''; return; }
    const resta = fim - Date.now(), quase = resta < 15 * 60000;
    el.textContent = 'Sessão até ' + hora(fim); el.title = 'O login vale por 12 horas (até ' + new Date(fim).toLocaleString('pt-BR') + ')'; el.classList.toggle('alerta', quase);
    if (quase && resta > 0 && !avisouSessao) { avisouSessao = true; toast('Sua sessão expira em ' + Math.max(1, Math.ceil(resta / 60000)) + ' min. Salve o que estiver editando.', true); }
    if (!quase) avisouSessao = false;
  }

  $('gateToggle').addEventListener('click', () => {
    const t = $('gateToggle'), mostra = $('gateSenha').type === 'password';
    $('gateSenha').type = mostra ? 'text' : 'password';
    t.setAttribute('aria-pressed', mostra ? 'true' : 'false'); t.setAttribute('aria-label', mostra ? 'Ocultar senha' : 'Mostrar senha');
    t.querySelector('.i-ver').classList.toggle('hidden', mostra); t.querySelector('.i-ocultar').classList.toggle('hidden', !mostra);
    $('gateSenha').focus();
  });
  const capsAviso = e => { if (e.getModifierState) $('gateCaps').classList.toggle('hidden', !e.getModifierState('CapsLock')); };
  $('gateSenha').addEventListener('keydown', capsAviso); $('gateSenha').addEventListener('keyup', capsAviso);
  $('gateSenha').addEventListener('blur', () => $('gateCaps').classList.add('hidden'));
  $('gateUsuario').addEventListener('input', () => { $('erroUsuario').textContent = ''; $('gateUsuario').closest('.fld').classList.remove('err'); $('gateErro').textContent = ''; });
  $('gateSenha').addEventListener('input', () => { $('erroSenha').textContent = ''; $('gateSenha').closest('.fld').classList.remove('err'); $('gateErro').textContent = ''; });

  $('gateForm').addEventListener('submit', async e => {
    e.preventDefault();
    const btn = $('gateEntrar'); if (btn.disabled) return;
    limparErrosLogin(); $('gateErro').textContent = '';
    const usuario = $('gateUsuario').value.trim(), senha = $('gateSenha').value;
    if (!usuario) { erroCampo('erroUsuario', 'gateUsuario', 'Informe o seu usuário.'); $('gateUsuario').focus(); return; }
    if (!senha) { erroCampo('erroSenha', 'gateSenha', 'Informe a sua senha.'); $('gateSenha').focus(); return; }
    btn.disabled = true; btn.classList.add('carregando'); btn.setAttribute('aria-busy', 'true'); btn.querySelector('.rot').textContent = 'Verificando…';
    try {
      const r = await api('login', { usuario, senha });
      S.token = r.token; S.eu = r.usuario; S.provisoria = r.usuario && r.usuario.trocar ? senha : '';
      lsSet('tokenLogin', r.token, $('gateLembrar').checked);
      btn.querySelector('.rot').textContent = 'Bem-vindo(a), ' + (r.usuario.nome || '').split(' ')[0];
      $('gateSenha').value = ''; mostrarUsuario();
      carregar();                                                              // já busca os dados enquanto a tela de entrada some
      $('gate').classList.add('saindo');
      await new Promise(ok => setTimeout(ok, 380));
      $('gate').classList.add('hidden');
    } catch (ex) {
      $('gateErro').textContent = ex.message; $('gateSenha').value = ''; $('gateSenha').focus();
      const f = $('gateForm'); f.classList.remove('tremer'); void f.offsetWidth; f.classList.add('tremer');
    } finally {
      btn.disabled = false; btn.classList.remove('carregando'); btn.removeAttribute('aria-busy'); btn.querySelector('.rot').textContent = 'Entrar';
    }
  });

  // ───────────────────────── trocar senha e usuários ─────────────────────────
  const campoTxt = (id, rotulo, tipo, extra) => h('div', { class: 'campo' }, h('label', { for: id, text: rotulo }),
    h('input', Object.assign({ id, type: tipo || 'text', autocomplete: 'off' }, extra || {})));

  function abrirTrocarSenha(obrigatoria) {
    if (S.modalAberto) { if (!obrigatoria) return; document.querySelectorAll('.overlay').forEach(o => o.remove()); S.modalAberto = false; }
    const ctl = abrirOverlay('', obrigatoria ? 'Defina a sua senha' : 'Trocar minha senha', c => {
      if (obrigatoria) c.pedir = () => {};                // não dá para fechar com Esc: precisa trocar
      const erro = h('p', { class: 'erro', role: 'alert' });
      const salvar = h('button', { class: 'btn primary', type: 'button', text: 'Trocar senha', onclick: async () => {
        erro.textContent = '';
        const atual = $('ts_atual').value, nova = $('ts_nova').value;
        if (!atual || !nova) { erro.textContent = 'Preencha a senha atual e a nova senha.'; return; }
        if (nova !== $('ts_nova2').value) { erro.textContent = 'A confirmação não é igual à nova senha.'; return; }
        salvar.disabled = true;
        try { const r = await api('trocar_senha', { atual, nova }); S.token = r.token; S.provisoria = ''; if (S.eu) S.eu.trocar = false; lsSet('tokenLogin', r.token, lembrado()); c.fechar(); toast('Senha trocada.'); atualizarSessao(); if (obrigatoria) carregar(); }
        catch (e) { if (e.code !== 'auth') erro.textContent = e.message; } finally { salvar.disabled = false; }
      } });
      return [cabecalhoJanela('Segurança', obrigatoria ? 'Defina a sua senha' : 'Trocar minha senha', null, c.fechar),
        h('div', { class: 'modal-b um' }, obrigatoria ? h('p', { class: 'dica', text: 'A senha que você recebeu é provisória. Escolha uma senha só sua para continuar (pelo menos 6 caracteres, diferente da provisória).' }) : null,
          campoTxt('ts_atual', obrigatoria ? 'Senha provisória (a que você recebeu)' : 'Senha atual', 'password', { autocomplete: 'current-password' }),
          campoTxt('ts_nova', 'Nova senha (mínimo 6 caracteres)', 'password', { autocomplete: 'new-password' }), campoTxt('ts_nova2', 'Repita a nova senha', 'password', { autocomplete: 'new-password' }), erro),
        h('div', { class: 'modal-f' }, obrigatoria ? h('button', { class: 'btn', type: 'button', text: 'Sair', onclick: () => sair('') }) : h('button', { class: 'btn', type: 'button', text: 'Cancelar', onclick: c.fechar }), salvar)];
    });
    if (obrigatoria) ctl.ov.querySelector('.modal-x').classList.add('hidden');
    if (obrigatoria && S.provisoria) { $('ts_atual').value = S.provisoria; $('ts_nova').focus(); } else ctl.ov.querySelector('input').focus();
  }

  // Só administrador: criar usuário, mudar perfil, ativar/desativar, redefinir senha — tudo aqui, sem abrir o Google.
  function abrirUsuarios() {
    if (S.modalAberto) return;
    const ctl = abrirOverlay('', 'Usuários do sistema', c => {
      const erro = h('p', { class: 'erro', role: 'alert' });
      const lista = h('div', { class: 'usr-wrap' }, h('p', { class: 'estado-carregando', text: 'Carregando usuários…' }));
      const redef = h('div', { class: 'usr-redef hidden' });
      const cred = h('div', { class: 'cred hidden', role: 'status' });
      function mostrarCred(usuario, senha) {
        const texto = 'Acesso ao ' + TITULO + '\nEndereço: ' + location.href.split('#')[0] + '\nUsuário: ' + usuario + '\nSenha: ' + senha;
        cred.replaceChildren(h('b', { text: 'Passe estes dados para a pessoa (a senha não aparece de novo):' }), h('pre', { class: 'cred-txt', text: texto }),
          h('button', { class: 'btn small primary', type: 'button', text: 'Copiar credenciais', onclick: async e => { const ok = await copiar(texto); e.target.textContent = ok ? 'Copiado ✓' : 'Não consegui copiar — selecione o texto'; } }),
          h('small', { text: ' Sugira trocar a senha no primeiro acesso (botão "Trocar senha").' }));
        cred.classList.remove('hidden');
      }
      let perfis = ['admin', 'editor', 'leitor'];

      async function agir(dados, ok) {
        erro.textContent = '';
        try { await api('usuario_atualizar', dados); if (ok) toast(ok); await recarregar(); } catch (e) { if (e.code !== 'auth') { erro.textContent = e.message; await recarregar(); } }
      }
      function mostrarRedef(u) {
        const inp = h('input', { id: 'rd_senha', type: 'password', autocomplete: 'new-password', placeholder: 'nova senha (mínimo 6)', 'aria-label': 'Nova senha para ' + u.usuario });
        redef.replaceChildren(h('b', { text: 'Nova senha para ' + u.usuario + ': ' }), inp,
          h('button', { class: 'btn small primary', type: 'button', text: 'Salvar senha', onclick: async () => { const sen = inp.value; await agir({ usuario: u.usuario, senha: sen }, 'Senha redefinida.'); if (!erro.textContent) { redef.classList.add('hidden'); mostrarCred(u.usuario, sen); } } }),
          h('button', { class: 'btn small', type: 'button', text: 'Cancelar', onclick: () => redef.classList.add('hidden') }));
        redef.classList.remove('hidden'); inp.focus();
      }
      function desenharLista(us) {
        lista.replaceChildren(h('table', { class: 'usr' },
          h('thead', {}, h('tr', {}, ['Usuário', 'Nome', 'Perfil', 'Situação', ''].map(t => h('th', { text: t })))),
          h('tbody', {}, us.map(u => {
            const eu = S.eu && u.usuario === S.eu.usuario;
            const sel = h('select', { 'aria-label': 'Perfil de ' + u.usuario, disabled: eu, onchange: () => agir({ usuario: u.usuario, perfil: sel.value }, 'Perfil alterado.') }, perfis.map(p => h('option', { value: p, text: p })));
            sel.value = u.perfil;
            return h('tr', { class: u.ativo ? '' : 'inativo' },
              h('td', { text: u.usuario }), h('td', { text: u.nome }), h('td', {}, sel), h('td', { text: (u.ativo ? 'Ativo' : 'Desativado') + (u.trocar ? ' · senha provisória' : '') }),
              h('td', { class: 'acoes' },
                h('button', { class: 'btn small', type: 'button', text: 'Nova senha', onclick: () => mostrarRedef(u) }),
                eu ? null : h('button', { class: 'btn small ' + (u.ativo ? 'danger' : ''), type: 'button', text: u.ativo ? 'Desativar' : 'Ativar', onclick: () => agir({ usuario: u.usuario, ativo: !u.ativo }, u.ativo ? 'Usuário desativado.' : 'Usuário ativado.') })));
          }))));
      }
      async function recarregar() { try { const r = await api('usuarios_listar'); perfis = r.perfis || perfis; desenharLista(r.usuarios); } catch (e) { if (e.code !== 'auth') erro.textContent = e.message; } }

      const criar = h('button', { class: 'btn primary', type: 'button', text: 'Criar usuário', onclick: async () => {
        erro.textContent = ''; criar.disabled = true;
        try {
          const cu = $('nu_usuario').value.trim().toLowerCase(), cs = $('nu_senha').value;
          if (cs.length < 6) throw new ApiErro('senha', 'A senha precisa ter pelo menos 6 caracteres.');
          await api('usuario_criar', { usuario: $('nu_usuario').value, nome: $('nu_nome').value, perfil: $('nu_perfil').value, senha: cs });
          for (const id of ['nu_usuario', 'nu_nome', 'nu_senha']) $(id).value = '';
          mostrarCred(cu, cs);
          toast('Usuário criado. Passe o usuário e a senha para a pessoa.'); await recarregar(); $('nu_usuario').focus();
        } catch (e) { if (e.code !== 'auth') erro.textContent = e.message; } finally { criar.disabled = false; }
      } });
      const perfilSel = h('select', { id: 'nu_perfil' }, h('option', { value: 'editor', text: 'editor — lê, edita e adiciona' }), h('option', { value: 'leitor', text: 'leitor — só lê' }), h('option', { value: 'admin', text: 'admin — tudo + usuários' }));
      const form = h('div', { class: 'usr-novo' }, h('h3', { text: 'Novo usuário' }),
        h('div', { class: 'grade' }, campoTxt('nu_usuario', 'Usuário (sem espaços)', 'text', { autocapitalize: 'none' }), campoTxt('nu_nome', 'Nome da pessoa'),
          h('div', { class: 'campo' }, h('label', { for: 'nu_perfil', text: 'Perfil' }), perfilSel),
          campoTxt('nu_senha', 'Senha inicial (mínimo 6)', 'password', { autocomplete: 'new-password' })));
      recarregar();
      return [cabecalhoJanela('Administração', 'Usuários do sistema', null, c.fechar),
        h('div', { class: 'usr-corpo' }, lista, redef, cred, form, h('p', { class: 'dica', text: 'Regra da senha: no mínimo 6 caracteres. Cada login vale por 12 horas.' }), erro),
        h('div', { class: 'modal-f' }, h('button', { class: 'btn', type: 'button', text: 'Fechar', onclick: c.fechar }), criar)];
    });
    ctl.ov.querySelector('.modal').style.maxWidth = '760px';
  }

  // ───────────────────────── eventos e início ─────────────────────────
  $('titulo').textContent = TITULO;
  let tBusca = 0;
  $('busca').addEventListener('input', e => { S.busca = e.target.value; clearTimeout(tBusca); tBusca = setTimeout(() => { S.mostrar = LINHAS_POR_PAGINA; desenhar(); voltarTopo(); }, DEBOUNCE_BUSCA_MS); });
  for (const v of VISOES) {
    const num = h('b', { text: '0' });
    const b = h('button', { class: 'vz ' + v.cls, type: 'button', 'aria-pressed': 'false', title: v.dica, onclick: () => { S.visao = S.visao === v.key ? '' : v.key; S.mostrar = LINHAS_POR_PAGINA; desenhar(); voltarTopo(); } }, v.rotulo, num);
    refsVisao[v.key] = { b, num }; $('visoes').append(b);
  }
  for (const k of ['vencido', 'laranja']) {          // só os alertas ficam à vista; o resto das visões mora no painel "Filtros"
    const v = VISOES.find(x => x.key === k), num = h('b', { text: '0' });
    const b = h('button', { class: 'vz hidden ' + v.cls, type: 'button', 'aria-pressed': 'false', title: v.dica, onclick: () => { S.visao = S.visao === k ? '' : k; S.mostrar = LINHAS_POR_PAGINA; desenhar(); voltarTopo(); } }, v.rotulo, num);
    refsAlerta[k] = { b, num }; $('alertas').append(b);
  }
  // painel de filtros: recolhido por padrão (lembra se você deixou aberto)
  const abrirPainel = ab => { $('painelFiltros').classList.toggle('hidden', !ab); $('btnFiltros').setAttribute('aria-expanded', ab ? 'true' : 'false'); try { localStorage.setItem('painelFiltros', ab ? '1' : '0'); } catch (_) { /* ok */ } };
  abrirPainel((() => { try { return localStorage.getItem('painelFiltros') === '1'; } catch (_) { return false; } })());
  $('btnFiltros').addEventListener('click', () => abrirPainel($('painelFiltros').classList.contains('hidden')));
  // menus suspensos (Menu do usuário e "Mais")
  const fecharMenus = () => document.querySelectorAll('.menu.aberto').forEach(m => { m.classList.remove('aberto'); m.querySelector('.menu-btn').setAttribute('aria-expanded', 'false'); });
  for (const m of document.querySelectorAll('.menu')) {
    const b = m.querySelector('.menu-btn');
    b.addEventListener('click', e => { e.stopPropagation(); const abrir = !m.classList.contains('aberto'); fecharMenus(); if (abrir) { m.classList.add('aberto'); b.setAttribute('aria-expanded', 'true'); } });
    m.querySelector('.menu-lista').addEventListener('click', fecharMenus);
  }
  document.addEventListener('click', fecharMenus);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') fecharMenus(); }, true);
  // ícone de copiar que acompanha a célula sob o mouse (uma só peça para a tabela inteira = leve)
  const btnCp = h('button', { class: 'cp cp-flut hidden', type: 'button', 'aria-label': 'Copiar este valor', title: 'Copiar' }, iconeCopiar());
  document.body.append(btnCp);
  let tdAtual = null;
  const esconderCp = () => { tdAtual = null; btnCp.classList.add('hidden'); };
  $('corpo').addEventListener('mouseover', e => {
    const td = e.target.closest('td'); const v = td && td.dataset.v; if (!v) { esconderCp(); return; }
    tdAtual = td; const r = td.getBoundingClientRect();
    btnCp.style.left = Math.max(r.left, r.right - 28) + 'px'; btnCp.style.top = (r.top + (r.height - 22) / 2) + 'px'; btnCp.classList.remove('hidden');
  });
  document.addEventListener('mouseover', e => { if (!e.target.closest('#corpo, .cp-flut')) esconderCp(); });
  $('tabelaScroll').addEventListener('scroll', esconderCp, { passive: true }); window.addEventListener('scroll', esconderCp, { passive: true });
  btnCp.addEventListener('click', e => { e.stopPropagation(); if (tdAtual) copiarValor(tdAtual.dataset.v); });

  function salvarPrefs() { try { localStorage.setItem('prefsVisuais', JSON.stringify(PREFS)); } catch (_) { /* ok */ } }
  function aplicarPrefs() {
    const cl = document.body.classList;
    cl.toggle('pref-compacta', PREFS.densidade === 'compacta'); cl.toggle('pref-letra-grande', PREFS.letra === 'grande');
    cl.toggle('pref-sem-zebra', !PREFS.zebra); cl.toggle('pref-sem-resumo', !PREFS.resumo); cl.toggle('pref-sem-copiar', !PREFS.copiar); esconderCp();
  }
  function mudouColunas() { cacheTr = new WeakMap(); montarCabecalho(); desenhar(); }
  function montarLab() {                                // painel dos 3 pontinhos: muda a tela AO VIVO, sem tampar nada
    const p = $('painelLab');
    const grupo = (t, ...f) => h('section', { class: 'lab-grupo' }, h('h3', { text: t }), ...f);
    const chave = (rot, get, set) => { const i = h('input', { type: 'checkbox', onchange: e => { set(e.target.checked); salvarPrefs(); aplicarPrefs(); } }); i.checked = !!get(); return h('label', { class: 'lab-chave' }, i, h('span', { text: rot })); };
    const escolha = (rot, ops, get, set) => { const sel = h('select', { onchange: e => { set(e.target.value); salvarPrefs(); aplicarPrefs(); } }, ...ops.map(([v, t]) => h('option', { value: v, text: t }))); sel.value = get(); return h('label', { class: 'lab-linha' }, h('span', { text: rot }), sel); };
    const chavePainel = h('input', { type: 'checkbox', onchange: e => abrirPainel(e.target.checked) }); chavePainel.checked = !$('painelFiltros').classList.contains('hidden');
    const cols = COLUNAS.map(c => { const i = h('input', { type: 'checkbox', disabled: c.key === 'ficha' ? '' : null, onchange: e => { PREFS.ocultas = e.target.checked ? PREFS.ocultas.filter(k => k !== c.key) : PREFS.ocultas.concat(c.key); salvarPrefs(); mudouColunas(); } }); i.checked = c.key === 'ficha' || !PREFS.ocultas.includes(c.key); return h('label', { class: 'lab-chave' }, i, h('span', { text: c.label })); });
    const poucas = ['funrejus', 'video', 'debitos', 'itbi', 'registro'].filter(k => COL[k]);
    p.replaceChildren(
      h('div', { class: 'lab-topo' }, h('b', { text: 'Aparência da planilha' }), h('button', { class: 'btn small', type: 'button', text: 'Fechar', onclick: () => { p.classList.add('hidden'); $('btnLab').setAttribute('aria-expanded', 'false'); } })),
      h('p', { class: 'dica', text: 'Mude e veja a tela ao fundo. Fica salvo neste aparelho.' }),
      grupo('Aparência',
        escolha('Altura das linhas', [['normal', 'Confortável'], ['compacta', 'Compacta']], () => PREFS.densidade, v => { PREFS.densidade = v; }),
        escolha('Tamanho da letra', [['normal', 'Normal'], ['grande', 'Grande']], () => PREFS.letra, v => { PREFS.letra = v; }),
        chave('Linhas listradas', () => PREFS.zebra, v => { PREFS.zebra = v; }),
        chave('Números do topo (resumo)', () => PREFS.resumo, v => { PREFS.resumo = v; }),
        chave('Ícone de copiar na tabela', () => PREFS.copiar, v => { PREFS.copiar = v; })),
      grupo('Filtros', h('label', { class: 'lab-chave' }, chavePainel, h('span', { text: 'Painel de filtros sempre aberto' }))),
      grupo('Colunas da tabela', h('div', { class: 'lab-cols' }, ...cols),
        h('div', { class: 'lab-acoes' },
          h('button', { class: 'btn small', type: 'button', text: 'Mostrar todas', onclick: () => { PREFS.ocultas = []; salvarPrefs(); mudouColunas(); montarLab(); } }),
          h('button', { class: 'btn small', type: 'button', text: 'Esconder as menos usadas', title: 'Sugestão para testar: ' + poucas.map(k => COL[k].label.toLowerCase()).join(', '), onclick: () => { PREFS.ocultas = poucas; salvarPrefs(); mudouColunas(); montarLab(); } }))),
      h('div', { class: 'lab-acoes' }, h('button', { class: 'btn small danger', type: 'button', text: 'Restaurar tudo', onclick: () => { PREFS = Object.assign({}, PREFS_PADRAO); salvarPrefs(); aplicarPrefs(); abrirPainel(false); mudouColunas(); montarLab(); toast('Visual restaurado.'); } })));
  }
  $('btnLab').addEventListener('click', e => { e.stopPropagation(); const ab = $('painelLab').classList.toggle('hidden'); $('btnLab').setAttribute('aria-expanded', ab ? 'false' : 'true'); if (!ab) montarLab(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('painelLab').classList.contains('hidden') && !S.modalAberto) { $('painelLab').classList.add('hidden'); $('btnLab').setAttribute('aria-expanded', 'false'); } });
  aplicarPrefs(); montarCabecalho();
  btnExcVis = h('button', { class: 'btn small danger hidden', type: 'button', text: 'Excluir', title: 'Exclui a visão escolhida', onclick: async () => {
    try { const r = await api('visao_excluir', { nome: selVis.value }); visoesServ = r.visoes; sigVis = JSON.stringify(visoesServ); montarVisoesSalvas(); toast('Visão excluída.'); } catch (e) { if (e.code !== 'auth') toast(e.message, true); }
  } });
  selVis = h('select', { id: 'visoesSalvas', 'aria-label': 'Minhas visões salvas', onchange: e => { const v = visoesServ[e.target.value]; if (v) aplicarVisao(v); btnExcVis.classList.toggle('hidden', !e.target.value); } });
  $('minhasVisoes').append(selVis, btnExcVis);
  montarVisoesSalvas();
  const caixaFiltros = $('filtrosLista'); let tObs = 0;
  for (const f of FILTROS) {
    const sel = h('select', { id: idFiltro(f.key), 'aria-label': 'Filtrar por ' + f.rotulo.toLowerCase(),
      onchange: e => alternar(f.key, e.target.value) });
    caixaFiltros.append(h('label', { class: 'filtro' }, h('span', { text: f.rotulo }), sel));
  }
  caixaFiltros.append(h('label', { class: 'filtro filtro-obs' }, h('span', { text: 'Observações' }),
    h('input', { id: 'fObs', type: 'search', placeholder: 'palavra nas observações…', 'aria-label': 'Filtrar pelas observações', autocomplete: 'off',
      oninput: e => { S.obs = e.target.value; clearTimeout(tObs); tObs = setTimeout(() => { S.mostrar = LINHAS_POR_PAGINA; desenhar(); voltarTopo(); }, DEBOUNCE_BUSCA_MS); } })));
  const ajustaFiltros = () => { $('filtrosDet').open = !S.celular.matches; };   // desktop: sempre abertos · celular: recolhidos (abre ao tocar)
  ajustaFiltros(); montarFiltros();
  $('btnLimpar').addEventListener('click', () => { clearTimeout(tBusca); clearTimeout(tObs); S.busca = ''; S.f = {}; S.obs = ''; S.visao = ''; S.ordem = null; $('busca').value = ''; montarCabecalho(); montarFiltros(); desenhar(); });
  // ── exportar CSV (UTF-8 com BOM, separador ";", exatamente o que está filtrado/buscado/ordenado na tela) ──
  function exportarCsv() {
    const lista = filtradas();
    const cel = v => { let t = String(v == null ? '' : v); if (/^[=+@-]/.test(t) && !/^-?\d+([.,]\d+)?$/.test(t)) t = "'" + t; return /[";\r\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t; };   // evita fórmulas vindas da planilha
    const linhas = [COLUNAS.map(c => cel(c.label)).join(';')].concat(lista.map(l => COLUNAS.map(c => cel(l[c.key])).join(';')));
    const d = new Date(), p2 = n => String(n).padStart(2, '0');
    const a = h('a', { href: URL.createObjectURL(new Blob(['﻿' + linhas.join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' })), download: 'escrituras_' + d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate()) + '.csv' });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    toast(lista.length + ' escritura' + (lista.length === 1 ? '' : 's') + ' exportada' + (lista.length === 1 ? '' : 's') + ' (' + (lista.length === S.linhas.length ? 'todas' : 'filtradas') + ').');
  }
  // ── imprimir / PDF: cabeçalho com data, quem emitiu e os filtros ativos; imprime TODAS as linhas filtradas ──
  function resumoFiltros() {
    const p = [];
    if (S.busca.trim()) p.push('Busca: "' + S.busca.trim() + '"');
    for (const f of FILTROS) { const vs = arr(S.f[f.key]); if (vs.length) p.push(f.rotulo + ': ' + vs.map(v => v === VAZIO ? '(em branco)' : f.prazo ? FAIXAS[v] : v).join(' ou ')); }
    if (S.obs.trim()) p.push('Observações: "' + S.obs.trim() + '"');
    const vz = VISOES.find(x => x.key === S.visao); if (vz) p.push('Visão: ' + vz.rotulo);
    if (S.ordem) p.push('Ordem: ' + COL[S.ordem].label + (S.dir > 0 ? ' ↑' : ' ↓'));
    return p.length ? p.join(' · ') : 'Sem filtros (todas as escrituras)';
  }
  let mostrarAntes = LINHAS_POR_PAGINA;
  function prepararImpressao() {
    if (S.imprimindo || !S.token || document.body.classList.contains('imp-rel')) return;
    S.imprimindo = true; mostrarAntes = S.mostrar; S.mostrar = Infinity;
    $('impCabecalho').replaceChildren(h('strong', { text: TITULO + ' — 1º Tabelionato de Notas · Toledo – PR' }),
      h('div', { text: 'Emitido em ' + new Date().toLocaleString('pt-BR') + (S.eu ? ' por ' + S.eu.nome : '') + ' · ' + filtradas().length + ' de ' + S.linhas.length + ' escrituras' }),
      h('div', { text: resumoFiltros() }));
    desenhar();
  }
  function fimImpressao() { document.body.classList.remove('imp-rel'); if (!S.imprimindo) return; S.imprimindo = false; S.mostrar = mostrarAntes; desenhar(); }
  window.addEventListener('beforeprint', prepararImpressao); window.addEventListener('afterprint', fimImpressao);
  $('btnImprimir').addEventListener('click', () => { prepararImpressao(); setTimeout(() => window.print(), 60); });
  $('btnCsv').addEventListener('click', exportarCsv);
  $('btnHistorico').addEventListener('click', abrirHistorico);

  // ── atalhos de teclado ──
  const ATALHOS = [['/  ou  Ctrl+K', 'Ir para a busca'], ['N', 'Nova escritura (editor ou administrador)'], ['Esc', 'Limpa a busca; fecha a janela (se houver alterações não salvas, pede confirmação)'],
    ['Ctrl+S', 'Salva a escritura que está aberta'], ['Tab e Enter', 'Navega pelas linhas e abre a escritura selecionada'], ['?', 'Mostra esta ajuda']];
  function abrirAtalhos() {
    if (S.modalAberto) return;
    const ctl = abrirOverlay('', 'Ajuda', c => [cabecalhoJanela('Ajuda', 'Atalhos e cores', null, c.fechar),
      h('div', { class: 'usr-corpo' },
        h('h3', { text: 'Atalhos de teclado' }), h('dl', { class: 'atalhos' }, ATALHOS.flatMap(([k, t]) => [h('dt', {}, h('kbd', { text: k })), h('dd', { text: t })])),
        h('h3', { text: 'Cores dos prazos (datas limite)' }),
        h('div', { class: 'legenda legenda-col' }, h('span', { class: 'pz pz-azul', text: 'Azul · 15 dias ou mais' }), h('span', { class: 'pz pz-amarelo', text: 'Amarelo · de 5 a 14 dias' }),
          h('span', { class: 'pz pz-laranja', text: 'Laranja · últimos 5 dias' }), h('span', { class: 'pz pz-vermelho', text: 'Vermelho · VENC. (prazo acabou)' }), h('span', { class: 'pz pz-pago', text: 'Cinza · já pago/registrado' })),
        h('p', { class: 'dica', text: 'O texto na data mostra os dias que faltam (3d), "HOJE" ou "VENC.". O prazo conta 1 mês a partir do pedido do ITBI (quando o protocolo é colocado).' }),
        h('p', {}, h('a', { href: 'manual.html', target: '_blank', rel: 'noopener', text: 'Abrir o manual da equipe (1 página)' }))),
      h('div', { class: 'modal-f' }, h('button', { class: 'btn primary', type: 'button', text: 'Fechar', onclick: c.fechar }))]);
    ctl.ov.querySelector('.modal').style.maxWidth = '560px';
  }
  function abrirRelatorio() {
    if (S.modalAberto) return;
    const ctl = abrirOverlay('', 'Relatório mensal', c => {
      const hoje = new Date(), mesPadrao = hoje.getFullYear() + '-' + String(hoje.getMonth() + 1).padStart(2, '0');
      const mes = h('input', { type: 'month', id: 'rl_mes', value: mesPadrao, 'aria-label': 'Mês do relatório' }), corpo = h('div', { class: 'rel' });
      const noMes = (txt, a, m) => { const d = parseData(txt); return !!d && d.getFullYear() === a && d.getMonth() === m; };
      const tabela = (titulo, pares) => h('div', {}, h('h3', { text: titulo }), pares.length ? h('table', { class: 'rel-tab' }, h('tbody', {}, pares.map(([k, v]) => h('tr', {}, h('td', { text: k }), h('td', { class: 'n', text: String(v) }))))) : h('p', { class: 'dica', text: 'Nada neste período.' }));
      const contar = (lista, fn) => { const m = new Map(); for (const l of lista) { const k = fn(l) || '(em branco)'; m.set(k, (m.get(k) || 0) + 1); } return [...m.entries()].sort((a, b) => b[1] - a[1]); };
      const pintar = () => {
        const [a, m1] = (mes.value || mesPadrao).split('-').map(Number), m = m1 - 1;
        const lav = S.linhas.filter(l => noMes(l.dataLavratura, a, m)), ass = S.linhas.filter(l => noMes(l.dataAssinatura, a, m));
        corpo.replaceChildren(
          h('p', { class: 'rel-cab', text: 'Relatório de ' + new Date(a, m, 1).toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' }) + ' · emitido em ' + new Date().toLocaleString('pt-BR') + (S.eu ? ' por ' + S.eu.nome : '') }),
          tabela('No mês', [['Escrituras lavradas', lav.length], ['Escrituras assinadas', ass.length]]),
          tabela('Lavradas no mês, por tipo', contar(lav, l => l.tipo)),
          tabela('Situação de todas as escrituras (hoje)', [['Total', S.linhas.length]].concat(contar(S.linhas, l => l.status))),
          tabela('Pendências e prazos (hoje)', VISOES.map(v => [v.rotulo, S.linhas.filter(l => v.teste(l)).length])));
      };
      mes.addEventListener('input', pintar); pintar();
      return [cabecalhoJanela('Relatórios', 'Relatório mensal', null, c.fechar), h('div', { class: 'usr-corpo' }, h('div', { class: 'campo rel-mes' }, h('label', { for: 'rl_mes', text: 'Mês' }), mes), corpo),
        h('div', { class: 'modal-f' }, h('button', { class: 'btn', type: 'button', text: 'Fechar', onclick: c.fechar }), h('button', { class: 'btn primary', type: 'button', text: 'Imprimir relatório', onclick: () => { document.body.classList.add('imp-rel'); setTimeout(() => window.print(), 60); } }))];
    });
    ctl.ov.querySelector('.modal').style.maxWidth = '640px';
  }
  $('btnRelatorio').addEventListener('click', abrirRelatorio);
  $('btnAtalhos').addEventListener('click', abrirAtalhos);
  const focarBusca = () => { $('busca').focus(); $('busca').select(); };
  document.addEventListener('keydown', e => {
    if (!S.token || S.modalAberto) return;
    const alvo = e.target, digitando = alvo && (alvo.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(alvo.tagName));
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); focarBusca(); return; }
    if (e.key === 'Escape' && alvo === $('busca')) { if ($('busca').value) { $('busca').value = ''; clearTimeout(tBusca); S.busca = ''; desenhar(); } else $('busca').blur(); return; }
    if (digitando || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === '/') { e.preventDefault(); focarBusca(); }
    else if (e.key.toLowerCase() === 'n' && S.eu && S.eu.perfil !== 'leitor') { e.preventDefault(); abrirModal(null); }
    else if (e.key === '?') { e.preventDefault(); abrirAtalhos(); }
  });
  window.addEventListener('beforeunload', e => { if (S.sujoFn && S.sujoFn()) { e.preventDefault(); e.returnValue = ''; } });   // fechar a aba com alterações não salvas
  window.addEventListener('online', () => { if (S.token && !S.modalAberto) carregar(true); });
  window.addEventListener('offline', () => { if (S.token) marcarSync('erro', 'Sem internet' + (S.ultimaSync ? ' · dados das ' + hora(S.ultimaSync) : ''), 'Os dados já carregados continuam na tela.'); });
  setInterval(atualizarSessao, 30000);

  $('btnAtualizar').addEventListener('click', async () => { await carregar(); if ($('aviso').classList.contains('hidden')) toast('Planilha lida de novo.'); });
  $('btnRetry').addEventListener('click', () => carregar());
  $('btnNova').addEventListener('click', () => abrirModal(null));
  $('btnUsuarios').addEventListener('click', abrirUsuarios);
  $('btnSenha').addEventListener('click', abrirTrocarSenha);
  $('btnSair').addEventListener('click', () => sair('Você saiu. Até logo!'));
  $('btnMais').addEventListener('click', () => { S.mostrar += LINHAS_POR_PAGINA; desenhar(); });
  (S.celular.addEventListener ? S.celular.addEventListener.bind(S.celular, 'change') : S.celular.addListener.bind(S.celular))(() => { ajustaFiltros(); desenhar(); });
  setInterval(() => { if (!S.modalAberto && !document.hidden && S.token) carregar(true); }, ATUALIZAR_A_CADA_MS);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && S.token && !S.modalAberto) carregar(true); });

  if ('serviceWorker' in navigator && location.protocol === 'https:') navigator.serviceWorker.register('sw.js').catch(() => { /* sem instalação offline: segue normal */ });   // permite "Adicionar à tela inicial"

  (async function iniciar() {
    montarCabecalho();
    S.token = lsGet('tokenLogin') || '';
    if (!API_CONFIGURADA) { S.token = ''; mostrarLogin(API_URL.indexOf('COLE_AQUI') === 0 ? 'Falta configurar: cole a URL do Apps Script no topo do app.js (veja o GUIA.md).' : 'A API_URL do app.js parece errada (precisa começar com https://script.google.com/ e terminar em /exec).'); return; }
    let semUsuarios = false;
    try {
      const r = await fetch(API_URL + (API_URL.includes('?') ? '&' : '?') + 'action=ping', { cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer' }).then(x => x.json());
      semUsuarios = !!r.semUsuarios;
    } catch (_) { /* se o ping falhar, o carregar() mostra o erro claro */ }
    if (!S.token) { mostrarLogin(semUsuarios ? 'Ainda não há nenhum usuário. No Apps Script, rode criarAdminAgora (veja o GUIA.md, passo 4).' : ''); return; }
    $('btnNova').classList.add('hidden');                                      // até saber o perfil
    await carregar();
  })();
})();
