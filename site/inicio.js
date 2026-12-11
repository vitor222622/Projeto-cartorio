/* v2.11 — Tela inicial (escolher: planilha de escrituras ou ITBI automático). Módulo separado: app.js não muda. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const NS = 'http://www.w3.org/2000/svg';
  const icone = d => { const s = document.createElementNS(NS, 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true');
    const p = document.createElementNS(NS, 'path'); p.setAttribute('d', d); s.append(p); return s; };
  const el = (tag, attrs = {}, ...filhos) => { const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) { if (k === 'text') e.textContent = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v); }
    e.append(...filhos.filter(Boolean)); return e; };

  const ICO_PLANILHA = 'M4 4h16v16H4zM4 9h16M4 14h16M9 4v16';
  const ICO_ROBO = 'M12 3v3M7 8h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM9.5 13h.01M14.5 13h.01M3 13v2M21 13v2';
  const ICO_PESSOAS = 'M16 19v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM22 19v-1a4 4 0 0 0-3-3.9M16 4.1a3 3 0 0 1 0 5.8';

  const statusPlanilha = el('span', { class: 'ini-status' });
  const statusRobo = el('span', { class: 'ini-status' });
  const cartaoRobo = el('button', { class: 'ini-cartao', type: 'button', id: 'iniItbi', onclick: () => abrirItbi() },
    el('span', { class: 'ini-ico' }, icone(ICO_ROBO)),
    el('h2', { text: 'ITBI automático' }),
    el('p', { text: 'Lê a escritura e a matrícula, preenche a declaração no portal da prefeitura e coloca o protocolo na ficha.' }),
    statusRobo);

  const statusOutros = el('span', { class: 'ini-status' });
  const cartaoOutros = el('button', { class: 'ini-cartao', type: 'button', id: 'iniOutros', onclick: () => abrirOutros() },
    el('span', { class: 'ini-ico' }, icone(ICO_PESSOAS)),
    el('h2', { text: 'ITBI de outros escreventes' }),
    el('p', { text: 'Rafael e Daniela: protocolo e guia de pagamento guardados aqui, fora da planilha da Alessandra.' }),
    statusOutros);

  const tela = el('section', { id: 'inicio', class: 'inicio hidden', 'aria-label': 'Início' },
    el('div', { class: 'ini-cab' },
      el('h2', { id: 'iniOla', class: 'ini-ola', text: 'Bom dia' }),
      el('p', { class: 'ini-sub', text: 'O que você quer abrir?' })),
    el('div', { class: 'ini-grade' },
      el('button', { class: 'ini-cartao ini-principal', type: 'button', id: 'iniPlanilha', onclick: () => abrirPlanilha() },
        el('span', { class: 'ini-ico' }, icone(ICO_PLANILHA)),
        el('h2', { text: 'Controle de Escrituras' }),
        el('p', { class: 'ini-dono', text: 'Planilha da Alessandra' }),
        el('p', { text: 'Fichas, prazos do ITBI e do registro de imóveis, com alertas de vencimento.' }),
        statusPlanilha),
      cartaoRobo,
      cartaoOutros));

  const voltar = el('button', { id: 'btnInicio', class: 'btn', type: 'button', title: 'Voltar para a tela inicial', onclick: () => mostrar(true) },
    icone('M15 18l-6-6 6-6'), el('span', { text: 'Início' }));

  function saudacao() {
    const h = new Date().getHours();
    const nome = ($('userNome')?.textContent || '').trim().split(/\s+/)[0];
    $('iniOla').textContent = (h < 12 ? 'Bom dia' : h < 18 ? 'Boa tarde' : 'Boa noite') + (nome ? ', ' + nome : '');
  }

  const troca = (e, t) => { if (e.textContent !== t) e.textContent = t; };   // só muda se for diferente (evita laço com o observador)

  function atualizaStatus() {
    const c = ($('contador')?.textContent || '').match(/de (\d+) escrituras/);
    const vencidos = Number(document.querySelector('#alertas button:first-child b')?.textContent || 0);
    troca(statusPlanilha, c ? `${c[1]} escrituras${vencidos ? ' · ' + vencidos + ' com prazo vencido' : ''}` : 'Abrir planilha');
    statusPlanilha.classList.toggle('alerta', !!vencidos);
    const b = $('btnItbi'); const ligado = b && !b.classList.contains('hidden');
    troca(statusRobo, ligado ? 'Robô ligado neste computador' : 'Robô desligado: abra o "iniciar" no computador do cartório');
    statusRobo.classList.toggle('ok', !!ligado);
    cartaoRobo.classList.toggle('ini-off', !ligado);
    troca(statusOutros, ligado ? 'Abrir a lista' : 'Precisa do robô ligado neste computador');
    cartaoOutros.classList.toggle('ini-off', !ligado);
  }

  function mostrar(on) {
    document.body.classList.toggle('no-inicio', on);
    tela.classList.toggle('hidden', !on);
    if (on) { saudacao(); atualizaStatus(); history.replaceState(null, '', location.pathname + location.search); window.scrollTo(0, 0); }
  }
  function abrirOutros() {
    const b = $('btnItbi');
    if (!b || b.classList.contains('hidden') || !window.ITBI) { atualizaStatus(); return; }
    abrirPlanilha(); window.ITBI.outros();
  }
  function abrirPlanilha() { mostrar(false); history.replaceState(null, '', '#planilha'); }
  function abrirItbi() {
    const b = $('btnItbi');
    if (!b || b.classList.contains('hidden')) { atualizaStatus(); return; }
    abrirPlanilha(); b.click();
  }

  function montar() {
    const topo = document.querySelector('header.topo');
    topo.after(tela);
    document.querySelector('.ferramentas')?.prepend(voltar);
    let logado = false;
    const ver = () => {
      const agora = !$('userbar').classList.contains('hidden');
      if (agora && !logado) mostrar(location.hash !== '#planilha');
      if (!agora) mostrar(false);
      logado = agora;
    };
    new MutationObserver(ver).observe($('userbar'), { attributes: true, attributeFilter: ['class'] });
    const obs = new MutationObserver(() => { if (!tela.classList.contains('hidden')) atualizaStatus(); });
    obs.observe($('contador'), { childList: true, characterData: true, subtree: true });
    obs.observe($('alertas'), { childList: true, characterData: true, subtree: true });
    setInterval(() => { if (!tela.classList.contains('hidden')) atualizaStatus(); }, 5000);   // o botão do robô aparece/some sozinho
    document.querySelector('.selo-badge')?.addEventListener('click', () => { if (logado) mostrar(true); });
    ver();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', montar); else montar();
})();
