/* v2.12 — Navegação por páginas: Início · Controle de Escrituras · ITBI automático · ITBI de outros escreventes.
   Cada página ocupa a tela inteira (nada de janela flutuante por cima da planilha) e tem endereço próprio
   (#inicio, #planilha, #itbi, #outros), então também dá para abrir numa aba nova do navegador.
   Módulo separado: o app.js não muda. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const NS = 'http://www.w3.org/2000/svg';
  const icone = d => { const s = document.createElementNS(NS, 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true');
    const p = document.createElementNS(NS, 'path'); p.setAttribute('d', d); s.append(p); return s; };
  const el = (tag, attrs = {}, ...filhos) => { const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) { if (k === 'text') e.textContent = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v); }
    e.append(...filhos.filter(Boolean)); return e; };
  const troca = (e, t) => { if (e.textContent !== t) e.textContent = t; };   // só muda se for diferente (evita laço com o observador)

  const ICO_PLANILHA = 'M4 4h16v16H4zM4 9h16M4 14h16M9 4v16';
  const ICO_ROBO = 'M12 3v3M7 8h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM9.5 13h.01M14.5 13h.01M3 13v2M21 13v2';
  const ICO_PESSOAS = 'M16 19v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM22 19v-1a4 4 0 0 0-3-3.9M16 4.1a3 3 0 0 1 0 5.8';
  const ICO_CASA = 'M3 11l9-7 9 7M5 10v10h14V10';

  const PAGINAS = [
    { id: 'inicio', rot: 'Início', ico: ICO_CASA },
    { id: 'planilha', rot: 'Controle de Escrituras', ico: ICO_PLANILHA },
    { id: 'itbi', rot: 'ITBI automático', ico: ICO_ROBO },
    { id: 'outros', rot: 'ITBI de outros escreventes', ico: ICO_PESSOAS }
  ];

  // ───── tela inicial ─────
  const statusPlanilha = el('span', { class: 'ini-status' });
  const statusRobo = el('span', { class: 'ini-status' });
  const statusOutros = el('span', { class: 'ini-status' });
  const cartao = (id, extra, ...filhos) => el('a', { class: 'ini-cartao' + extra, href: '#' + id, id: 'ini-' + id }, ...filhos);
  const cartaoRobo = cartao('itbi', '', el('span', { class: 'ini-ico' }, icone(ICO_ROBO)), el('h2', { text: 'ITBI automático' }),
    el('p', { text: 'Lê a escritura e a matrícula, preenche a declaração no portal da prefeitura, coloca o protocolo na ficha e busca a guia.' }), statusRobo);
  const cartaoOutros = cartao('outros', '', el('span', { class: 'ini-ico' }, icone(ICO_PESSOAS)), el('h2', { text: 'ITBI de outros escreventes' }),
    el('p', { text: 'Rafael e Daniela: protocolo e guia de pagamento guardados aqui, fora da planilha da Alessandra.' }), statusOutros);
  const telaInicio = el('section', { id: 'inicio', class: 'inicio hidden', 'aria-label': 'Início' },
    el('div', { class: 'ini-cab' }, el('h2', { id: 'iniOla', class: 'ini-ola', text: 'Bom dia' }), el('p', { class: 'ini-sub', text: 'O que você quer abrir?' })),
    el('div', { class: 'ini-grade' },
      cartao('planilha', ' ini-principal', el('span', { class: 'ini-ico' }, icone(ICO_PLANILHA)), el('h2', { text: 'Controle de Escrituras' }),
        el('p', { class: 'ini-dono', text: 'Planilha da Alessandra' }), el('p', { text: 'Fichas, prazos do ITBI e do registro de imóveis, com alertas de vencimento.' }), statusPlanilha),
      cartaoRobo, cartaoOutros));

  // ───── página do ITBI (o itbi.js desenha aqui dentro) ─────
  const paginaItbi = el('section', { id: 'paginaItbi', class: 'pagina-itbi hidden', 'aria-label': 'ITBI automático' });

  // ───── abas no cabeçalho ─────
  const abas = el('nav', { id: 'abasTopo', class: 'abas-topo hidden', 'aria-label': 'Páginas' },
    ...PAGINAS.map(p => el('a', { href: '#' + p.id, 'data-pg': p.id }, icone(p.ico), el('span', { text: p.rot }))));

  const roboLigado = () => { const b = $('btnItbi'); return !!(b && !b.classList.contains('hidden')); };

  function saudacao() {
    const h = new Date().getHours();
    const nome = ($('userNome')?.textContent || '').trim().split(/\s+/)[0];
    $('iniOla').textContent = (h < 12 ? 'Bom dia' : h < 18 ? 'Boa tarde' : 'Boa noite') + (nome ? ', ' + nome : '');
  }
  function atualizaStatus() {
    const c = ($('contador')?.textContent || '').match(/de (\d+) escrituras/);
    const vencidos = Number(document.querySelector('#alertas button:first-child b')?.textContent || 0);
    troca(statusPlanilha, c ? `${c[1]} escrituras${vencidos ? ' · ' + vencidos + ' com prazo vencido' : ''}` : 'Abrir planilha');
    statusPlanilha.classList.toggle('alerta', !!vencidos);
    const ligado = roboLigado();
    troca(statusRobo, ligado ? 'Robô ligado neste computador' : 'Robô desligado: abra o "iniciar" no computador do cartório');
    statusRobo.classList.toggle('ok', ligado);
    troca(statusOutros, ligado ? 'Abrir a lista' : 'Precisa do robô ligado neste computador');
    cartaoRobo.classList.toggle('ini-off', !ligado); cartaoOutros.classList.toggle('ini-off', !ligado);
  }

  // ───── roteador ─────
  let atual = '', logado = false;
  function lerHash() {
    const [pg, arg] = location.hash.replace(/^#\/?/, '').split('/');
    return { pg: PAGINAS.some(p => p.id === pg) ? pg : 'inicio', arg: (arg || '').replace(/\D/g, '') };
  }
  function mostrar() {
    if (!logado) { document.body.removeAttribute('data-pagina'); telaInicio.classList.add('hidden'); paginaItbi.classList.add('hidden'); abas.classList.add('hidden'); return; }
    const { pg, arg } = lerHash();
    document.body.dataset.pagina = pg;
    abas.classList.remove('hidden');
    abas.querySelectorAll('a').forEach(a => a.classList.toggle('ativa', a.dataset.pg === pg));
    telaInicio.classList.toggle('hidden', pg !== 'inicio');
    paginaItbi.classList.toggle('hidden', pg !== 'itbi' && pg !== 'outros');
    if (pg === 'inicio') { saudacao(); atualizaStatus(); }
    if (pg === 'itbi' || pg === 'outros') {
      const chave = pg + '/' + arg;
      if (chave !== atual || !paginaItbi.firstChild) {
        if (!roboLigado() || !window.ITBI || !window.ITBI.montar) {
          paginaItbi.replaceChildren(el('div', { class: 'itbi-desligado' }, el('h2', { text: 'O robô do ITBI está desligado' }),
            el('p', { text: 'Ele trabalha no computador do cartório. Lá, abra a pasta WEB_CARTÓRIO › itbi-service › windows e dê dois cliques em "iniciar" (ou "iniciar_escondido"). Depois aperte Ctrl+F5 nesta página.' })));
        } else {
          window.ITBI.montar(paginaItbi, pg === 'outros' ? 'outros' : 'lista', arg);
        }
      }
      atual = chave;
    } else atual = pg;
    if (pg !== 'itbi' && pg !== 'outros' && window.ITBI && window.ITBI.parar) window.ITBI.parar();
    window.scrollTo(0, 0);
  }
  // usado pelo itbi.js (botão "ITBI automático" dentro da ficha)
  window.NAV = { ir: (pg, arg) => { const h = '#' + pg + (arg ? '/' + arg : ''); if (location.hash === h) { atual = ''; mostrar(); } else location.hash = h; } };

  function montar() {
    const topo = document.querySelector('header.topo');
    topo.append(abas);
    topo.after(telaInicio, paginaItbi);
    window.addEventListener('hashchange', mostrar);
    const ver = () => {
      const agora = !$('userbar').classList.contains('hidden');
      if (agora !== logado) { logado = agora; atual = ''; mostrar(); }
    };
    new MutationObserver(ver).observe($('userbar'), { attributes: true, attributeFilter: ['class'] });
    const obs = new MutationObserver(() => { if (document.body.dataset.pagina === 'inicio') atualizaStatus(); });
    obs.observe($('contador'), { childList: true, characterData: true, subtree: true });
    obs.observe($('alertas'), { childList: true, characterData: true, subtree: true });
    // o robô aparece/some sozinho: atualiza o cartão e, se a página do ITBI estava esperando, desenha
    let estavaLigado = roboLigado();
    setInterval(() => {
      const l = roboLigado();
      if (document.body.dataset.pagina === 'inicio') atualizaStatus();
      if (l !== estavaLigado && (document.body.dataset.pagina === 'itbi' || document.body.dataset.pagina === 'outros')) { atual = ''; mostrar(); }
      estavaLigado = l;
    }, 3000);
    // "Aparência da planilha" fica no Menu (do lado direito, junto do painel que abre); os três pontinhos da esquerda saem
    $('btnAparencia')?.addEventListener('click', e => {
      e.stopPropagation();
      document.querySelectorAll('.menu.aberto,.menu .menu-lista.aberta').forEach(m => m.classList.remove('aberto', 'aberta'));
      $('menuUser')?.querySelector('.menu-btn')?.setAttribute('aria-expanded', 'false');
      if (lerHash().pg !== 'planilha') location.hash = '#planilha';
      setTimeout(() => $('btnLab')?.click(), 50);
    });
    ver();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', montar); else montar();
})();
