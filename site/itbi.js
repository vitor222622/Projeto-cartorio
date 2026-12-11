/* ============================================================================
 * ITBI AUTOMÁTICO — módulo novo do Controle de Escrituras (v2.8)
 * Fica separado do app.js (que não foi alterado). Usa o MESMO login do site.
 *
 * Fluxo: abrir processo → enviar matrícula + escritura → leitura automática → conferência →
 *        teste no portal (preenche sem confirmar) → envio real (só administrador, se liberado).
 *
 * >>> ÚNICA CONFIGURAÇÃO: endereço do serviço ITBI. <<<
 *     Hoje: o robô roda no COMPUTADOR DO CARTÓRIO (http://127.0.0.1:8950). O botão só aparece
 *     nos computadores onde o robô estiver ligado. Se um dia for para a nuvem, troque pelo https://...
 * ========================================================================== */
(function () {
  'use strict';
  const ITBI_API_URL = 'http://127.0.0.1:8950';   // ou, na nuvem: https://itbi-toledo.up.railway.app
  const CONFIGURADO = /^https:\/\/[a-z0-9.-]+(:\d+)?\/?$/i.test(ITBI_API_URL) || /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/?$/.test(ITBI_API_URL);
  const BASE = ITBI_API_URL.replace(/\/$/, '');
  const ATUALIZAR_MS = 3000;
  const EM_ANDAMENTO = ['RECEBIDO', 'EXTRAINDO', 'PRONTO_PARA_EXECUTAR', 'EXECUTANDO'];
  const EDITAVEIS = ['AGUARDANDO_REVISAO', 'VALIDADO', 'AGUARDANDO_CONFIRMACAO', 'FALHA', 'AGUARDANDO_INTERVENCAO'];
  const COR = { RECEBIDO: 'st-outro', EXTRAINDO: 'st-dilig', AGUARDANDO_REVISAO: 'st-aguarda', VALIDADO: 'st-final', PRONTO_PARA_EXECUTAR: 'st-dilig',
    EXECUTANDO: 'st-dilig', AGUARDANDO_CONFIRMACAO: 'st-final', ENVIADO: 'st-ok', FALHA: 'st-aguarda', CANCELADO: 'st-outro',
    AGUARDANDO_INTERVENCAO: 'st-aguarda', VERIFICAR_MANUALMENTE: 'st-aguarda' };

  const $ = id => document.getElementById(id);
  function h(tag, props, ...filhos) {                         // cria elementos sem innerHTML (nada de HTML injetado)
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v; else if (k === 'text') el.textContent = v; else if (k === 'value') el.value = v;
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v); else if (v === true) el.setAttribute(k, ''); else el.setAttribute(k, v);
    }
    for (const f of filhos.flat(Infinity)) { if (f == null || f === false) continue; el.append(f.nodeType ? f : document.createTextNode(String(f))); }
    return el;
  }
  function toast(msg, erro) {
    const t = h('div', { class: 'toast' + (erro ? ' err' : ''), role: 'status' }, h('span', { text: msg }));
    ($('toastRoot') || document.body).append(t); setTimeout(() => t.remove(), erro ? 6500 : 4200);
  }
  const token = () => { try { return localStorage.getItem('tokenLogin') || sessionStorage.getItem('tokenLogin') || ''; } catch (_) { return ''; } };
  const reais = v => { const n = Number(v); return isFinite(n) && String(v) !== '' ? n.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }) : ''; };
  const quando = t => t ? new Date(t).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';

  class Erro extends Error { constructor(code, msg) { super(msg); this.code = code; } }
  async function api(caminho, opcoes) {
    if (!CONFIGURADO) throw new Erro('config', 'Falta colar o endereço do serviço ITBI no topo do itbi.js.');
    const o = Object.assign({ method: 'GET' }, opcoes || {});
    const headers = { Authorization: 'Bearer ' + token() };
    let body = o.body;
    if (body && !(body instanceof FormData)) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
    let r;
    try { r = await fetch(BASE + caminho, { method: o.method, headers, body, credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer' }); }
    catch (_) { throw new Erro('rede', 'Sem conexão com o serviço ITBI. Ele pode estar desligado ou sem internet.'); }
    if (o.blob) { if (!r.ok) throw new Erro('http', 'Não consegui abrir o arquivo.'); return r.blob(); }
    let j; try { j = await r.json(); } catch (_) { throw new Erro('resposta', 'O serviço ITBI respondeu algo inesperado.'); }
    if (!j.ok) throw new Erro(j.code || 'erro', j.message || 'Erro no serviço ITBI.');
    return j;
  }

  // ───────────────────────── janela base ─────────────────────────
  let painel = null, timer = 0, CFG = null;
  function fechar() { clearTimeout(timer); if (painel) painel.remove(); painel = null; }
  // v2.12: página inteira (sem janela flutuante). O inicio.js chama montar() quando a pessoa vai para #itbi ou #outros.
  function montar(alvo, tela, filtroFicha) {
    clearTimeout(timer);
    const corpo = h('div', { class: 'itbi-corpo' });
    const sub = h('div', { class: 'sub' });
    painel = h('div', { class: 'itbi itbi-pagina' },
      h('div', { class: 'itbi-pagina-cab' }, h('p', { class: 'eyebrow', text: 'Prefeitura de Toledo · Portal do Contribuinte' }),
        h('h2', { text: tela === 'outros' ? 'ITBI de outros escreventes' : 'ITBI automático' }), sub), corpo);
    painel.corpo = corpo; painel.sub = sub;
    alvo.replaceChildren(painel);
    carregarConfig().then(() => tela === 'outros' ? telaOutros() : telaLista(filtroFicha || '')).catch(() => {});
  }
  function abrirPainel(filtroFicha, tela) {
    if (window.NAV && document.getElementById('paginaItbi')) { window.NAV.ir(tela === 'outros' ? 'outros' : 'itbi', filtroFicha || ''); return; }
    if (painel) fechar();
    const corpo = h('div', { class: 'modal-b itbi-corpo' });
    const sub = h('div', { class: 'sub' });
    painel = h('div', { class: 'overlay painel itbi' }, h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'ITBI automático' },
      h('div', { class: 'modal-h' }, h('div', { class: 'tit' }, h('p', { class: 'eyebrow', text: 'Prefeitura de Toledo · Portal do Contribuinte' }), h('h2', { text: 'ITBI automático' }), sub),
        h('button', { class: 'btn modal-x', type: 'button', 'aria-label': 'Fechar', text: '✕', onclick: fechar })), corpo));
    painel.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); fechar(); } else if (e.key !== 'Tab') e.stopPropagation(); });
    document.body.append(painel);
    painel.corpo = corpo; painel.sub = sub;
    carregarConfig().then(() => tela === 'outros' ? telaOutros() : telaLista(filtroFicha || ''));
  }
  async function carregarConfig() {
    try {
      CFG = (await api('/config'));
      painel.sub.replaceChildren(...[
        h('span', { class: 'chip ' + (CFG.auto_submit ? 'st-aguarda' : 'st-final'), text: CFG.auto_submit ? 'ENVIO REAL LIBERADO' : 'MODO TESTE (nada é transmitido)' }),
        CFG.modo_portal === 'simulacao' ? h('span', { class: 'chip st-outro', text: 'simulação (sem navegador)' }) : null,
        !CFG.portal_credenciais ? h('span', { class: 'chip st-aguarda', text: 'login do portal não configurado' }) : null].filter(Boolean));
    } catch (e) { painel.corpo.replaceChildren(aviso(e.message)); throw e; }
  }
  const aviso = (txt, tipo) => h('div', { class: tipo === 'ok' ? 'cred' : 'aviso', role: 'alert' }, h('span', { text: txt }));
  const podeEscrever = () => CFG && CFG.eu && CFG.eu.perfil !== 'leitor';
  const ESCREVENTES = ['Alessandra', 'Rafael', 'Daniela'];
  const podeEscreverSite = () => !/leitor/i.test(($('userPerfil') || {}).textContent || '');
  let escreventePadrao = '';
  const ehAdmin = () => CFG && CFG.eu && CFG.eu.perfil === 'admin';
  const chipEstado = p => h('span', { class: 'chip ' + (COR[p.estado] || 'st-outro'), text: p.rotulo_estado || p.estado });

  // ───────────────────────── lista ─────────────────────────
  async function abrirGuia(id) {
    try {
      const r = await api('/processos/' + id);
      const g = r.documentos.filter(d => d.tipo === 'guia').pop();
      if (!g) { toast('Este processo ainda não tem guia.', true); return; }
      const b = await api('/processos/' + id + '/documentos/' + g.id, { blob: true });
      window.open(URL.createObjectURL(b), '_blank', 'noopener');
    } catch (e) { toast(e.message, true); }
  }

  async function excluirProcesso(p, depois) {      // só admin: apaga do robô (PDFs, prints e histórico); planilha e portal não mudam
    const aviso = p.estado === 'ENVIADO' ? '\n\nATENÇÃO: este processo já foi ENVIADO à prefeitura. Excluir aqui NÃO cancela nada no portal.' : '';
    if (!confirm('Excluir o processo da ficha ' + (p.ficha || '—') + '?\nOs PDFs, prints e o histórico dele serão apagados do robô.' + aviso)) return;
    try { await api('/processos/' + p.id + '/excluir', { method: 'POST', body: {} }); toast('Processo excluído.'); depois(); } catch (e) { toast(e.message, true); }
  }

  async function telaLista(ficha) {
    clearTimeout(timer);
    const busca = h('input', { type: 'search', placeholder: 'Filtrar por ficha…', value: ficha, inputmode: 'numeric', 'aria-label': 'Filtrar por ficha' });
    const lista = h('div', { class: 'itbi-lista' }, h('p', { class: 'estado-carregando', text: 'Carregando…' }));
    const novo = podeEscrever() ? h('button', { class: 'btn primary', type: 'button', text: '＋ Novo processo de ITBI', onclick: () => telaNovo(busca.value.trim()) }) : null;
    painel.corpo.replaceChildren(h('div', { class: 'itbi-barra' }, busca, h('button', { class: 'btn', type: 'button', text: 'Atualizar', onclick: () => ler() }), h('span', { class: 'grow' }), novo), lista);
    let t = 0; busca.addEventListener('input', () => { clearTimeout(t); t = setTimeout(ler, 300); });
    async function ler() {
      try {
        const r = await api('/processos' + (busca.value.trim() ? '?ficha=' + encodeURIComponent(busca.value.trim()) : ''));
        if (!r.processos.length) { lista.replaceChildren(h('p', { class: 'dica', text: busca.value ? 'Nenhum processo para esta ficha.' : 'Nenhum processo ainda. Clique em "Novo processo de ITBI".' })); return; }
        lista.replaceChildren(h('table', { class: 'usr itbi-tab' }, h('thead', {}, h('tr', {}, ['Ficha', 'Escrevente', 'Situação', 'Tipo', 'Inscrição', 'Protocolo', 'Atualizado'].concat(ehAdmin() ? [''] : []).map(x => h('th', { text: x })))),
          h('tbody', {}, r.processos.map(p => h('tr', { tabindex: '0', class: 'clicavel', onclick: () => telaProcesso(p.id), onkeydown: e => { if (e.key === 'Enter') telaProcesso(p.id); } },
            h('td', { text: p.ficha || '—' }), h('td', { text: p.escrevente || '' }), h('td', {}, chipEstado(p)), h('td', { text: p.tipo_operacao === 'permuta' ? 'Permuta' : p.tipo_operacao === 'compra_venda' ? 'Compra e venda' : '—' }),
            h('td', { class: 'mono', text: (p.inscricoes || []).filter(Boolean).join(' / ') || '—' }), h('td', { class: 'mono', text: (p.protocolos || []).join(', ') }), h('td', { text: quando(p.atualizado_em) }),
            ehAdmin() ? h('td', {}, h('button', { class: 'btn small danger', type: 'button', text: 'Excluir', title: 'Apagar este processo do robô (só administrador)',
              onclick: e => { e.stopPropagation(); excluirProcesso(p, ler); } })) : null)))));
        if (r.processos.some(p => EM_ANDAMENTO.includes(p.estado))) timer = setTimeout(ler, ATUALIZAR_MS * 2);
      } catch (e) { lista.replaceChildren(aviso(e.message)); }
    }
    ler();
  }

  // ───────────────────────── novo processo ─────────────────────────
  // ───────────── aba: ITBI de outros escreventes (não vão para a planilha) ─────────────
  async function telaOutros() {
    clearTimeout(timer);
    const lista = h('div', { class: 'itbi-lista' }, h('p', { class: 'estado-carregando', text: 'Carregando…' }));
    const filtro = h('select', { 'aria-label': 'Escrevente', style: 'min-width:190px' }, h('option', { value: '', text: 'Todos os escreventes' }),
      ...ESCREVENTES.filter(n => n !== 'Alessandra').map(n => h('option', { value: n, text: n })));
    const novo = podeEscrever() ? h('button', { class: 'btn primary', type: 'button', text: '＋ Novo ITBI', onclick: () => { escreventePadrao = filtro.value || ''; telaNovo(''); } }) : null;
    painel.corpo.replaceChildren(
      h('div', { class: 'itbi-barra' }, h('button', { class: 'btn small', type: 'button', text: '← Todos os processos', onclick: () => { escreventePadrao = ''; if (window.NAV && document.getElementById('paginaItbi')) window.NAV.ir('itbi', ''); else telaLista(''); } }), filtro,
        h('button', { class: 'btn', type: 'button', text: 'Atualizar', onclick: () => ler() }), h('span', { class: 'grow' }), novo),
      h('p', { class: 'dica', text: 'ITBI do Rafael e da Daniela: o protocolo e a guia ficam guardados aqui (não vão para a planilha da Alessandra).' }), lista);
    filtro.addEventListener('change', ler);
    async function ler() {
      try {
        const r = await api('/processos?outros=1' + (filtro.value ? '&escrevente=' + encodeURIComponent(filtro.value) : ''));
        if (!r.processos.length) { lista.replaceChildren(h('p', { class: 'dica', text: 'Nenhum ITBI de outros escreventes ainda.' })); return; }
        lista.replaceChildren(h('table', { class: 'usr itbi-tab' }, h('thead', {}, h('tr', {}, ['Ficha', 'Escrevente', 'Situação', 'Protocolo', 'Guia', 'Atualizado'].map(x => h('th', { text: x })))),
          h('tbody', {}, r.processos.map(p => h('tr', { tabindex: '0', class: 'clicavel', onclick: () => telaProcesso(p.id), onkeydown: e => { if (e.key === 'Enter') telaProcesso(p.id); } },
            h('td', { text: p.ficha || '—' }), h('td', { text: p.escrevente }), h('td', {}, chipEstado(p)),
            h('td', { class: 'mono', text: (p.protocolos || []).join(', ') || '—' }),
            h('td', { text: p.guia ? '✓ anexada' : p.situacao_portal ? p.situacao_portal : p.estado === 'ENVIADO' ? 'aguardando' : '—' }),
            h('td', { text: quando(p.atualizado_em) }))))));
        if (r.processos.some(p => EM_ANDAMENTO.includes(p.estado))) timer = setTimeout(ler, ATUALIZAR_MS * 2);
      } catch (e) { lista.replaceChildren(aviso(e.message)); }
    }
    ler();
  }

  function telaNovo(ficha) {
    clearTimeout(timer);
    const inFicha = h('input', { id: 'itbiFicha', type: 'text', inputmode: 'numeric', value: ficha, maxlength: '9', placeholder: 'ex.: 42802' });
    const inEscr = h('select', { id: 'itbiEscrevente' }, h('option', { value: '', text: 'Escolha…' }), ...ESCREVENTES.map(n => h('option', { value: n, text: n })));
    if (escreventePadrao) inEscr.value = escreventePadrao;
    const inEsc = h('input', { id: 'itbiEsc', type: 'file', accept: 'application/pdf' });
    const inMat = h('input', { id: 'itbiMat', type: 'file', accept: 'application/pdf' });
    const inAnx = h('input', { id: 'itbiAnx', type: 'file', accept: 'application/pdf', multiple: true });
    const erro = h('p', { class: 'erro', role: 'alert' });
    const enviar = h('button', { class: 'btn primary', type: 'button', text: 'Enviar e ler os documentos', onclick: async () => {
      erro.textContent = '';
      if (!inEscr.value) { erro.textContent = 'Escolha de quem é o ITBI (escrevente).'; inEscr.focus(); return; }
      if (!inEsc.files[0] || !inMat.files[0]) { erro.textContent = 'Escolha a escritura e a matrícula (PDF).'; return; }
      if (inFicha.value && !/^\d{1,9}$/.test(inFicha.value.trim())) { erro.textContent = 'FICHA: só números.'; return; }
      const fd = new FormData(); fd.append('ficha', inFicha.value.trim()); fd.append('escrevente', inEscr.value); fd.append('escritura', inEsc.files[0]); fd.append('matricula', inMat.files[0]);
      for (const f of inAnx.files) { fd.append('anexos', f); fd.append('descricoes', f.name.replace(/\.pdf$/i, '')); }
      enviar.disabled = true; enviar.textContent = 'Enviando…';
      try { const r = await api('/processos', { method: 'POST', body: fd }); toast('Documentos recebidos. Lendo…'); telaProcesso(r.processo.id); }
      catch (e) { erro.textContent = e.message; enviar.disabled = false; enviar.textContent = 'Enviar e ler os documentos'; }
    } });
    const campo = (rot, el, dica) => h('div', { class: 'campo' }, h('label', { for: el.id, text: rot }), el, dica ? h('small', { class: 'dica', text: dica }) : null);
    painel.corpo.replaceChildren(
      h('button', { class: 'btn small', type: 'button', text: '← Voltar à lista', onclick: () => telaLista(ficha) }),
      h('fieldset', { class: 'grupo' }, h('h3', { text: 'Novo processo' }),
        campo('De quem é o ITBI? (escrevente) *', inEscr, 'Alessandra: o protocolo vai para a planilha. Rafael e Daniela: fica guardado na aba "ITBI de outros escreventes".'),
        campo('Ficha (opcional)', inFicha, 'Número da ficha do escrevente.'),
        campo('Escritura (PDF) *', inEsc), campo('Matrícula atualizada (PDF) *', inMat),
        campo('Outros anexos (opcional)', inAnx)),
      erro, h('div', { class: 'itbi-acoes' }, enviar));
  }

  // ───────────────────────── processo ─────────────────────────
  async function telaProcesso(id) {
    clearTimeout(timer);
    let r;
    try { r = await api('/processos/' + id); } catch (e) { painel.corpo.replaceChildren(aviso(e.message)); return; }
    if (!painel) return;
    const p = r.processo, rolagem = painel.corpo.scrollTop, mesmo = painel.corpo.dataset.pid === id && painel.corpo.dataset.estado === p.estado;
    if (mesmo && EM_ANDAMENTO.includes(p.estado)) { atualizarTimeline(r); timer = setTimeout(() => telaProcesso(id), ATUALIZAR_MS); return; }
    painel.corpo.dataset.pid = id; painel.corpo.dataset.estado = p.estado;
    const blocos = [
      h('div', { class: 'itbi-barra' }, h('button', { class: 'btn small', type: 'button', text: '← Lista', onclick: () => telaLista(p.ficha) }),
        h('b', { text: 'Ficha ' + (p.ficha || '—') }), chipEstado(p), h('span', { class: 'grow' }), h('small', { class: 'mono', text: 'processo ' + p.id }))
    ];
    blocos.push(resultadoBox(p));
    if (EM_ANDAMENTO.includes(p.estado)) blocos.push(h('div', { class: 'itbi-andamento' }, h('span', { class: 'spin-i escuro' }), h('span', { text: p.rotulo_estado + '… (esta tela atualiza sozinha)' })));
    if (p.revisado && (EDITAVEIS.includes(p.estado) || !EM_ANDAMENTO.includes(p.estado))) blocos.push(conferencia(p, r));
    blocos.push(documentosBox(p, r), evidenciasBox(p, r), timelineBox(r));
    painel.corpo.replaceChildren(...blocos.filter(Boolean));
    if (mesmo) painel.corpo.scrollTop = rolagem;
    if (EM_ANDAMENTO.includes(p.estado)) timer = setTimeout(() => telaProcesso(id), ATUALIZAR_MS);
  }

  function guiaBotao(p) {                                     // depois do envio: guardar a guia de pagamento (PDF) no processo
    if (!podeEscrever()) return null;
    const arq = h('input', { type: 'file', accept: 'application/pdf', class: 'hidden' });
    arq.addEventListener('change', async () => {
      if (!arq.files[0]) return;
      const fd = new FormData(); fd.append('arquivo', arq.files[0]); fd.append('tipo', 'guia');
      try { await api('/processos/' + p.id + '/documentos', { method: 'POST', body: fd }); toast('Guia de pagamento anexada.'); painel.corpo.dataset.estado = ''; telaProcesso(p.id); } catch (e) { toast(e.message, true); }
    });
    return h('div', {}, h('button', { class: 'btn small', type: 'button', text: '＋ Anexar guia de pagamento (PDF)', onclick: () => arq.click() }), arq);
  }

  function situacaoPortal(p) {                         // o robô olha sozinho de 3 em 3 horas (dias úteis) se a guia saiu
    const cg = (p.resultado || {}).consulta_guia;
    return h('div', { class: 'conf-acoes' },
      cg ? h('span', {}, 'Situação na prefeitura: ', h('b', { text: cg.situacao || '?' }), ' · consultado em ' + quando(cg.quando),
        cg.justificativa ? h('div', { class: 'dica', text: 'Motivo: ' + cg.justificativa }) : null)
        : h('span', { class: 'dica', text: 'O robô vai olhar sozinho se a guia saiu e anexar aqui.' }),
      podeEscrever() ? h('button', { class: 'btn small', type: 'button', text: 'Consultar guia agora', onclick: () => acao(p.id, 'consultar_guia') }) : null);
  }

  function resultadoBox(p) {
    const res = p.resultado || {};
    if (p.estado === 'ENVIADO') {
      const protos = (res.declaracoes || []).map(d => d.protocolo).filter(Boolean).concat(res.protocolo_manual ? [res.protocolo_manual] : []);
      return h('div', { class: 'cred' }, h('b', { text: 'Declaração enviada à prefeitura.' }),
        protos.map(n => h('div', {}, 'Protocolo: ', h('code', { text: n }), ' ', h('button', { class: 'btn small', type: 'button', text: 'Copiar', onclick: () => navigator.clipboard.writeText(n).then(() => toast('Copiado: ' + n)) }))),
        situacaoPortal(p),
        guiaBotao(p),
        h('p', { class: 'dica', text: res.ficha_atualizada ? 'O robô já colocou o protocolo na ficha ' + (p.ficha || '') + ' (coluna PROTOCOLO): o prazo do ITBI começou a contar.'
          : 'Coloque o protocolo na ficha da escritura (coluna PROTOCOLO) para o prazo do ITBI começar a contar. Veja o motivo no histórico.' }));
    }
    if (p.estado === 'VERIFICAR_MANUALMENTE') {
      const num = h('input', { type: 'text', placeholder: 'protocolo (se achou)', maxlength: '40' });
      return h('div', { class: 'conflito' }, h('b', { text: 'Atenção: o sistema caiu durante o envio. Abra o portal e confira se a declaração foi registrada. Não envie de novo sem conferir.' }),
        ehAdmin() ? h('div', { class: 'conf-acoes' }, num,
          h('button', { class: 'btn small primary', type: 'button', text: 'Foi registrada', onclick: () => acao(p.id, 'resolver', { foi_enviado: true, protocolo: num.value }) }),
          h('button', { class: 'btn small', type: 'button', text: 'Não foi registrada', onclick: () => acao(p.id, 'resolver', { foi_enviado: false }) })) : h('p', { class: 'dica', text: 'Um administrador precisa resolver.' }));
    }
    if (p.estado === 'AGUARDANDO_INTERVENCAO' || p.estado === 'FALHA') {
      return h('div', { class: 'aviso' }, h('span', { text: p.estado === 'FALHA' ? 'A última execução falhou. Veja o motivo no histórico abaixo, corrija e tente de novo.' : 'O portal pediu uma pessoa (CAPTCHA, certificado ou senha). Resolva no portal e execute de novo.' }));
    }
    if (p.estado === 'AGUARDANDO_CONFIRMACAO') return aviso(res.modo === 'simulacao' ? 'Simulação concluída: confira o roteiro no histórico.' : 'Teste concluído: o portal foi preenchido e conferido, mas NADA foi enviado. Confira os prints abaixo.', 'ok');
    return null;
  }

  async function acao(id, nome, corpo) {
    try { await api('/processos/' + id + '/' + nome, { method: 'POST', body: corpo || {} }); toast('Feito.'); telaProcesso(id); }
    catch (e) { toast(e.message, true); if (e.code !== 'auth') telaProcesso(id); }
  }

  // ───── conferência (o coração: a pessoa confere/corrige o que foi lido) ─────
  function conferencia(p, r) {
    const dados = JSON.parse(JSON.stringify(p.revisado)), ev = (p.extraido && p.extraido.evidencias) || {};
    const pode = podeEscrever() && EDITAVEIS.includes(p.estado);
    const evid = chave => {
      const e = ev[chave]; if (!e) return null;
      const baixa = e.confianca != null && e.confianca < 0.8;
      return h('small', { class: 'itbi-ev' + (baixa ? ' baixa' : ''), title: e.trecho || '' },
        (e.fonte ? e.fonte + (e.pagina ? ' · pág. ' + e.pagina : '') : '') + (e.confianca != null ? ' · confiança ' + Math.round(e.confianca * 100) + '%' : '') + (e.obs ? ' — ' + e.obs : ''),
        e.trecho ? h('span', { class: 'itbi-trecho', text: '“' + e.trecho + '”' }) : null);
    };
    const inp = (obj, k, extra) => {
      const el = h('input', Object.assign({ type: 'text', value: obj[k] == null ? '' : obj[k], disabled: !pode }, extra || {}));
      el.addEventListener('input', () => { obj[k] = el.value; }); return el;
    };
    const campo = (rot, el, chaveEv, cls) => h('div', { class: 'campo' + (cls ? ' ' + cls : '') }, h('label', { text: rot }), el, chaveEv ? evid(chaveEv) : null);
    const sel = (obj, k, opcoes) => { const s = h('select', { disabled: !pode }, opcoes.map(([v, t]) => h('option', { value: v, text: t }))); s.value = obj[k] || ''; s.addEventListener('change', () => { obj[k] = s.value; }); return s; };
    const chk = (obj, k, rot) => { const c = h('input', { type: 'checkbox', disabled: !pode }); c.checked = !!obj[k]; c.addEventListener('change', () => { obj[k] = c.checked; }); return h('label', { class: 'lab-chave' }, c, h('span', { text: rot })); };

    const tipo = sel(dados, 'tipo_operacao', [['', '—'], ['compra_venda', 'Compra e venda'], ['permuta', 'Permuta']]);
    const blocoDecl = (d, i) => {
      const pfx = 'declaracoes.' + i;
      const tbody = h('tbody');
      const desenhar = () => tbody.replaceChildren(...d.compradores.map((c, j) => {
        const rad = h('input', { type: 'radio', name: 'principal' + i, disabled: !pode, title: 'Principal responsável' }); rad.checked = !!c.principal;
        rad.addEventListener('change', () => { d.compradores.forEach(x => { x.principal = false; }); c.principal = true; });
        const e = ev[pfx + '.compradores.' + j + '.percentual'] || ev[pfx + '.compradores.' + j];
        return h('tr', {}, h('td', {}, rad), h('td', {}, inp(c, 'nome', { 'aria-label': 'Nome' })), h('td', {}, inp(c, 'documento', { 'aria-label': 'CPF/CNPJ', class: 'mono' })),
          h('td', {}, inp(c, 'percentual', { 'aria-label': 'Percentual', inputmode: 'decimal', class: 'pct' }), e ? h('small', { class: 'itbi-ev' + (e.confianca < 0.8 ? ' baixa' : ''), title: e.trecho || '', text: 'pág. ' + (e.pagina || '?') }) : null),
          h('td', {}, pode ? h('button', { class: 'btn small danger', type: 'button', text: 'Remover', onclick: () => { d.compradores.splice(j, 1); desenhar(); } }) : null));
      }).flatMap((tr, j) => {
        // endereço do comprador (da escritura): o robô só usa se o CPF não tiver cadastro na prefeitura
        const c = d.compradores[j]; c.endereco = c.endereco || {};
        const en = c.endereco, cheio = en.logradouro && en.numero && en.bairro && en.cep && en.cidade && en.uf;
        const det = h('details', { class: 'itbi-end' }, h('summary', { text: 'Endereço do comprador ' + (cheio ? '✓' : '(incompleto)') + ' — usado só se ele não tiver cadastro na prefeitura' }),
          h('div', { class: 'grade' },
            campo('Logradouro', inp(en, 'logradouro')), campo('Número', inp(en, 'numero')), campo('Complemento', inp(en, 'complemento')),
            campo('Bairro', inp(en, 'bairro')), h('div', {}, campo('CEP', inp(en, 'cep', { inputmode: 'numeric', placeholder: '00000-000' })), en.obs_cep ? h('small', { class: 'itbi-ev baixa', text: en.obs_cep }) : null),
            campo('Cidade', inp(en, 'cidade')), campo('UF', inp(en, 'uf', { maxlength: '2', placeholder: 'PR' })),
            campo('E-mail (vazio = e-mail do cartório)', inp(en, 'email')), campo('Telefone', inp(en, 'telefone'))));
        return [tr, h('tr', { class: 'itbi-end-linha' }, h('td', { colspan: '5' }, det))];
      }));
      desenhar();
      return h('fieldset', { class: 'grupo' }, h('h3', { text: d.rotulo || 'Declaração' }),
        h('div', { class: 'grade' },
          campo('Cadastro do imóvel', sel(d.imovel, 'cadastro', [['Imóvel urbano', 'Imóvel urbano'], ['Imóvel rural', 'Imóvel rural']]), pfx + '.imovel.cadastro'),
          campo('Inscrição municipal (pesquisa no portal)', inp(d.imovel, 'inscricao', { class: 'mono' }), pfx + '.imovel.inscricao'),
          campo('Matrícula', inp(d.imovel, 'matricula', { class: 'mono' })),
          campo('Fração transmitida (% do imóvel)', inp(d, 'fracao_transmitida', { inputmode: 'decimal' }), pfx + '.fracao_transmitida'),
          campo('Endereço / descrição', inp(d.imovel, 'endereco'), null, 'wide')),
        h('h4', { class: 'itbi-sub', text: 'Compradores (adquirentes)' }),
        h('div', { class: 'usr-wrap' }, h('table', { class: 'usr' }, h('thead', {}, h('tr', {}, ['Principal', 'Nome', 'CPF/CNPJ', '%', ''].map(x => h('th', { text: x })))), tbody)),
        pode ? h('button', { class: 'btn small', type: 'button', text: '＋ Adicionar comprador', onclick: () => { d.compradores.push({ nome: '', documento: '', percentual: '', principal: false }); desenhar(); } }) : null,
        h('h4', { class: 'itbi-sub', text: 'Dados da transação' }),
        h('div', { class: 'grade' },
          campo('Data da transação', inp(d.transacao, 'data', { placeholder: 'dd/mm/aaaa', inputmode: 'numeric' }), pfx + '.transacao.data'),
          campo('Valor (R$)', inp(d.transacao, 'valor', { inputmode: 'decimal', placeholder: '80000.00' }), pfx + '.transacao.valor'),
          campo('Alíquota (como no portal)', sel(d.transacao, 'aliquota', [['', '—'], ['Normal', 'Normal'], ['Financiado', 'Financiado'], ['Normal e Financiado', 'Normal e Financiado']]), pfx + '.transacao.aliquota'),
          campo('Tipo de instrumento', inp(d.transacao, 'tipo_instrumento', { placeholder: 'Ex: Lavrado/Cartório' })),
          campo('Observações', inp(d.transacao, 'observacoes'), null, 'wide')));
    };
    const vend = h('div', { class: 'itbi-vend' }, (dados.vendedores || []).map(v => h('div', { class: 'grade' }, campo('Vendedor / transmitente', inp(v, 'nome')), campo('CPF/CNPJ', inp(v, 'documento', { class: 'mono' })))));
    const leitura = ((p.extraido || {}).escritura || {}).observacoes_leitura || [], leituraM = ((p.extraido || {}).matricula || {}).observacoes_leitura || [];
    const val = p.validacao || { itens: [] };
    const listaVal = h('ul', { class: 'itbi-val' }, val.itens.map(i => h('li', { class: 'v-' + i.nivel }, h('b', { text: i.nivel === 'erro' ? 'Pendência: ' : 'Aviso: ' }), i.mensagem)));
    const erro = h('p', { class: 'erro', role: 'alert' });
    const salvar = async concluir => {
      erro.textContent = '';
      try {
        const x = await api('/processos/' + p.id + '/revisao', { method: 'PUT', body: { dados, concluir } });
        toast(concluir ? (x.processo.estado === 'VALIDADO' ? 'Conferência concluída.' : 'Ainda há pendências (veja a lista).') : 'Salvo.', concluir && x.processo.estado !== 'VALIDADO');
        painel.corpo.dataset.estado = ''; telaProcesso(p.id);
      } catch (e) { erro.textContent = e.message; }
    };
    const executar = async (modo) => {
      let confirmacao = '';
      if (modo === 'real') {
        confirmacao = prompt('ENVIO DEFINITIVO à prefeitura. Isto gera uma declaração de verdade.\nDigite ENVIAR para confirmar:') || '';
        if (confirmacao.trim().toUpperCase() !== 'ENVIAR') { toast('Envio cancelado.'); return; }
      }
      try { await api('/processos/' + p.id + '/executar', { method: 'POST', body: { modo, confirmacao } }); toast(modo === 'real' ? 'Envio na fila.' : 'Teste na fila: o robô vai preencher o portal sem confirmar.'); telaProcesso(p.id); }
      catch (e) { erro.textContent = e.message; }
    };
    const testeOk = p.estado === 'AGUARDANDO_CONFIRMACAO' && (p.resultado || {}).modo === 'teste';
    const botoes = h('div', { class: 'itbi-acoes' },
      pode ? h('button', { class: 'btn', type: 'button', text: 'Salvar rascunho', onclick: () => salvar(false) }) : null,
      pode ? h('button', { class: 'btn primary', type: 'button', text: 'Concluir conferência', onclick: () => salvar(true) }) : null,
      podeEscrever() && p.revisado_por && val.ok && ['VALIDADO', 'AGUARDANDO_CONFIRMACAO', 'FALHA', 'AGUARDANDO_INTERVENCAO'].includes(p.estado)
        ? h('button', { class: 'btn primary', type: 'button', text: 'Testar no portal (sem enviar)', onclick: () => executar('teste') }) : null,
      ehAdmin() && CFG.auto_submit && testeOk ? h('button', { class: 'btn danger', type: 'button', text: 'Enviar de verdade', onclick: () => executar('real') }) : null,
      podeEscrever() && p.revisado_por && ['VALIDADO', 'AGUARDANDO_CONFIRMACAO', 'FALHA', 'AGUARDANDO_INTERVENCAO'].includes(p.estado)
        ? h('button', { class: 'btn', type: 'button', text: 'Já enviei à mão: informar protocolo', title: 'O robô passa a acompanhar a guia deste processo',
            onclick: () => { const n = (prompt('Número do protocolo que o portal mostrou (ex.: 20261210140139 ou 50370/2026):') || '').trim(); if (n) acao(p.id, 'protocolo_manual', { protocolo: n }); } }) : null);
    return h('section', { class: 'itbi-conf' },
      h('h3', { class: 'itbi-tit', text: 'Conferência dos dados lidos' }),
      p.revisado_por ? h('p', { class: 'dica', text: 'Conferido por ' + p.revisado_por + ' em ' + quando(p.revisado_em) + '. Qualquer alteração precisa ser concluída de novo.' })
        : h('p', { class: 'dica', text: 'Confira cada campo com o documento. Campos com fundo amarelo têm confiança baixa. Nada vai ao portal sem esta conferência.' }),
      leitura.concat(leituraM).length ? h('ul', { class: 'itbi-val' }, leitura.concat(leituraM).map(t => h('li', { class: 'v-aviso', text: t }))) : null,
      h('div', { class: 'grade' }, campo('Tipo de operação', tipo, 'tipo_operacao')),
      dados.declaracoes.map(blocoDecl),
      h('fieldset', { class: 'grupo' }, h('h3', { text: 'Vendedores (conferidos com a matrícula)' }), vend,
        (dados.proprietarios_matricula || []).length ? h('p', { class: 'dica', text: 'Proprietários na matrícula: ' + dados.proprietarios_matricula.join('; ') }) : null),
      h('fieldset', { class: 'grupo' }, h('h3', { text: 'Confirmações' }),
        chk(dados, 'divergencias_conferidas', 'Conferi as diferenças entre escritura e matrícula apontadas abaixo (se houver).'),
        dados.tipo_operacao === 'permuta' ? chk(dados, 'permuta_confirmada', 'Confirmei com a prefeitura o procedimento da permuta (imóveis, partes, valores e ordem das duas declarações).') : null),
      val.itens.length ? h('div', {}, h('h4', { class: 'itbi-sub', text: val.ok ? 'Avisos' : 'Pendências (' + val.erros + ')' }), listaVal) : h('p', { class: 'dica', text: 'Sem pendências.' }),
      erro, botoes);
  }

  function documentosBox(p, r) {
    const pode = podeEscrever() && ![...EM_ANDAMENTO, 'ENVIADO', 'CANCELADO', 'VERIFICAR_MANUALMENTE'].includes(p.estado);
    const arq = h('input', { type: 'file', accept: 'application/pdf', class: 'hidden' });
    arq.addEventListener('change', async () => {
      if (!arq.files[0]) return;
      const fd = new FormData(); fd.append('arquivo', arq.files[0]); fd.append('tipo', 'anexo'); fd.append('descricao', arq.files[0].name.replace(/\.pdf$/i, ''));
      try { await api('/processos/' + p.id + '/documentos', { method: 'POST', body: fd }); toast('Anexo adicionado.'); painel.corpo.dataset.estado = ''; telaProcesso(p.id); } catch (e) { toast(e.message, true); }
    });
    const nomes = { escritura: 'Escritura', matricula: 'Matrícula', anexo: 'Anexo', guia: 'Guia de pagamento' };
    return h('details', { class: 'hist' }, h('summary', { text: 'Documentos (' + r.documentos.length + ')' }),
      h('div', { class: 'hist-corpo' }, h('ul', { class: 'hist-lista' }, r.documentos.map(d => h('li', {},
        h('b', { text: nomes[d.tipo] || d.tipo }), ' — ', d.nome, ' · ', Math.round(d.tamanho / 1024) + ' KB', d.paginas ? ' · ' + d.paginas + ' pág.' : '', d.ocr ? ' · lido por OCR' : '', ' ',
        h('button', { class: 'btn small', type: 'button', text: 'Abrir', onclick: async () => { try { const b = await api('/processos/' + p.id + '/documentos/' + d.id, { blob: true }); window.open(URL.createObjectURL(b), '_blank', 'noopener'); } catch (e) { toast(e.message, true); } } })))),
        pode ? h('button', { class: 'btn small', type: 'button', text: '＋ Anexar outro PDF', onclick: () => arq.click() }) : null, arq));
  }

  function evidenciasBox(p, r) {
    if (!r.evidencias.length) return null;
    const grade = h('div', { class: 'itbi-prints' });
    const det = h('details', { class: 'hist', ontoggle: async () => {
      if (!det.open || grade.childElementCount) return;
      for (const nome of r.evidencias) {
        try {
          const b = await api('/processos/' + p.id + '/evidencias/' + encodeURIComponent(nome), { blob: true }), url = URL.createObjectURL(b);
          grade.append(h('a', { href: url, target: '_blank', rel: 'noopener', title: nome }, h('img', { src: url, alt: nome, loading: 'lazy' }), h('small', { text: nome.replace(/^\d+_/, '').replace(/\.png$/, '').replace(/_/g, ' ') })));
        } catch (_) { /* segue */ }
      }
    } }, h('summary', { text: 'Prints do portal (' + r.evidencias.length + ')' }), h('div', { class: 'hist-corpo' }, grade));
    return det;
  }

  function timelineBox(r) {
    const lista = h('ul', { class: 'hist-lista itbi-timeline' });
    const det = h('details', { class: 'hist', open: true }, h('summary', { text: 'Histórico do processo' }), h('div', { class: 'hist-corpo' }, lista));
    preencherTimeline(lista, r.eventos);
    return det;
  }
  function preencherTimeline(lista, eventos) {
    lista.replaceChildren(...eventos.slice().reverse().map(e => h('li', {}, h('div', { class: 'hist-topo' }, h('b', { text: quando(e.quando) }), h('span', { text: e.usuario }),
      e.para ? h('span', { class: 'hist-acao', text: '→ ' + e.para.replace(/_/g, ' ') }) : null), h('div', { text: e.mensagem }))));
  }
  function atualizarTimeline(r) { const l = painel && painel.corpo.querySelector('.itbi-timeline'); if (l) preencherTimeline(l, r.eventos); }

  // ───────────────────────── botões no site ─────────────────────────
  function instalar() {
    if (!CONFIGURADO || $('btnItbi')) return;
    const b = h('button', { id: 'btnItbi', class: 'btn hidden', type: 'button', title: 'Ler matrícula e escritura e preencher a declaração no portal da prefeitura', onclick: () => { escreventePadrao = ''; abrirPainel(''); } },
      h('span', { text: 'ITBI automático' }));
    const nova = $('btnNova');
    if (nova && nova.parentNode) nova.parentNode.insertBefore(b, nova); else return;
    // só mostra o botão se o robô responder neste computador (no modo "computador do cartório" ele não existe nos outros)
    let ligado = false;
    const mostrar = () => b.classList.toggle('hidden', !ligado || $('userbar').classList.contains('hidden') || !token());
    const verificar = async () => {
      const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 2500);
      try { const r = await fetch(BASE + '/saude', { cache: 'no-store', credentials: 'omit', signal: ctl.signal }); ligado = r.ok && (await r.json()).ok === true; }
      catch (_) { ligado = false; } finally { clearTimeout(t); }
      mostrar();
    };
    new MutationObserver(() => { mostrar(); if (!ligado && !$('userbar').classList.contains('hidden')) verificar(); }).observe($('userbar'), { attributes: true, attributeFilter: ['class'] });
    verificar(); setInterval(() => { if (!ligado) verificar(); }, 60000);
    // dentro da ficha (painel de edição do app.js): atalho para os processos daquela ficha
    new MutationObserver(() => {
      const t = document.querySelector('#modalRoot .overlay.painel .modal-h h2');
      if (!t || t.dataset.itbi || $('btnItbi').classList.contains('hidden')) return;
      const m = /^Ficha\s+(\d+)/.exec(t.textContent.trim()); if (!m) return;
      t.dataset.itbi = '1';
      const sub = t.parentNode.querySelector('.sub') || t.parentNode;
      sub.append(h('button', { class: 'btn small', type: 'button', text: 'ITBI automático', title: 'Processos de ITBI desta ficha', onclick: () => { escreventePadrao = 'Alessandra'; const x = document.querySelector('#modalRoot .modal-x'); if (x) x.click(); abrirPainel(m[1]); } }));
      // guia de pagamento que o robô baixou: abre direto daqui
      api('/processos?ficha=' + encodeURIComponent(m[1]) + '&escrevente=Alessandra').then(r => {
        const comGuia = r.processos.find(p => p.guia);
        if (comGuia && t.isConnected) sub.append(h('button', { class: 'btn small primary', type: 'button', text: 'Guia de pagamento (PDF)', title: 'Abrir a guia do ITBI baixada pelo robô', onclick: () => abrirGuia(comGuia.id) }));
      }).catch(() => {});
    }).observe($('modalRoot'), { childList: true, subtree: true });
    // DÉBITOS: botão ao lado do campo, na ficha (nova ou existente). Gera uma certidão NOVA no portal e preenche o campo.
    new MutationObserver(() => {
      const campo = document.querySelector('#modalRoot #f_debitos');
      if (!campo || campo.dataset.cnd || !ligado || !podeEscreverSite()) return;
      campo.dataset.cnd = '1';
      const caixa = campo.closest('.campo') || campo.parentNode;
      const insc = h('input', { type: 'text', inputmode: 'numeric', placeholder: 'Inscrição (cadastro municipal)', 'aria-label': 'Inscrição municipal do imóvel', style: 'max-width:210px' });
      const msg = h('div', { class: 'dica', 'aria-live': 'polite' });
      const bt = h('button', { class: 'btn small', type: 'button', text: 'Consultar na prefeitura' });
      bt.addEventListener('click', async () => {
        const n = insc.value.replace(/\D/g, '');
        if (!n) { msg.textContent = 'Digite a inscrição municipal do imóvel (urbano).'; insc.focus(); return; }
        bt.disabled = true; msg.textContent = 'Gerando certidão nova no portal… (até 1 minuto)';
        try {
          const r = await api('/debitos', { method: 'POST', body: { inscricao: n } });
          if (r.debitos) { campo.value = r.debitos; campo.dispatchEvent(new Event('input', { bubbles: true })); campo.dispatchEvent(new Event('change', { bubbles: true })); }
          msg.replaceChildren(...['Certidão ' + r.certidao + ': ', h('b', { text: r.situacao || '?' }), (r.validade ? ' · válida até ' + r.validade : '') + (r.contribuinte ? ' · ' + r.contribuinte : '') + (r.debitos ? ' — campo preenchido, clique em Salvar.' : ''),
            r.pdf_base64 ? h('button', { class: 'btn small', type: 'button', text: 'Abrir certidão (PDF)', style: 'margin-left:6px', onclick: () => {
              const b = Uint8Array.from(atob(r.pdf_base64), c => c.charCodeAt(0)); window.open(URL.createObjectURL(new Blob([b], { type: 'application/pdf' })), '_blank', 'noopener'); } }) : null].filter(Boolean));
        } catch (e) { msg.textContent = e.message; } finally { bt.disabled = false; }
      });
      caixa.append(h('div', { class: 'linha', style: 'gap:6px;margin-top:6px;flex-wrap:wrap' }, insc, bt), msg);
    }).observe($('modalRoot'), { childList: true, subtree: true });
    // indeferidos da Alessandra: anota o motivo em Observações da ficha (com o login de quem está usando o site)
    const anotar = async () => {
      if (!ligado || !token()) return;
      try {
        if (!CFG) CFG = await api('/config');
        if (!podeEscrever()) return;
        const r = await api('/processos?obs_pendentes=1');
        for (const p of r.processos) {
          try { await api('/processos/' + p.id + '/anotar_indeferido', { method: 'POST', body: {} }); toast('ITBI indeferido: motivo anotado nas Observações da ficha ' + p.ficha + '.'); }
          catch (_) { /* tenta de novo na próxima vez */ }
        }
      } catch (_) {}
    };
    setTimeout(anotar, 8000); setInterval(anotar, 10 * 60000);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', instalar); else instalar();
  window.ITBI = { abrir: abrirPainel, montar, parar: () => clearTimeout(timer), outros: () => { escreventePadrao = ''; abrirPainel('', 'outros'); } };   // páginas e testes
})();
