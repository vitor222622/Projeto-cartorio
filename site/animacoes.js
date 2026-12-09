/* ============================================================================
 * ANIMAÇÕES (v2.9) — separado do app.js, que não foi alterado.
 *  - Números do topo contam até o valor (na 1ª carga e quando um número muda).
 *  - Primeiras linhas da tabela entram em sequência só na 1ª carga.
 * Se o sistema pedir "reduzir movimento", nada disso acontece.
 * ========================================================================== */
(function () {
  'use strict';
  const calmo = window.matchMedia('(prefers-reduced-motion: reduce)');
  const $ = id => document.getElementById(id);
  const anteriores = new Map();          // rótulo do número → último valor mostrado
  const animando = new WeakMap();

  function contar(el, de, ate) {
    if (calmo.matches || de === ate) { el.textContent = String(ate); return; }
    const t0 = performance.now(), dur = Math.min(900, 380 + Math.abs(ate - de) * 4);
    const passo = t => {
      if (!el.isConnected) return;
      const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(de + (ate - de) * e));
      if (p < 1) animando.set(el, requestAnimationFrame(passo));
    };
    cancelAnimationFrame(animando.get(el));
    animando.set(el, requestAnimationFrame(passo));
  }

  function observarResumo() {
    const r = $('resumo'); if (!r) return;
    new MutationObserver(() => {
      r.querySelectorAll('.seg').forEach(seg => {
        const num = seg.querySelector('.seg-num'), rot = seg.querySelector('.seg-rot');
        if (!num || !rot || num.dataset.contado) return;
        num.dataset.contado = '1';                       // o app.js recria os números a cada redesenho
        const chave = rot.textContent.trim(), ate = parseInt(num.textContent, 10);
        if (isNaN(ate)) return;
        const de = anteriores.has(chave) ? anteriores.get(chave) : 0;
        anteriores.set(chave, ate);
        if (de !== ate) contar(num, de, ate);
      });
    }).observe(r, { childList: true });
  }

  function entradaUmaVez(id) {
    const el = $(id); if (!el) return;
    const obs = new MutationObserver(() => {
      if (!el.children.length) return;
      obs.disconnect();
      if (calmo.matches) return;
      el.classList.add('entrada');
      setTimeout(() => el.classList.remove('entrada'), 1200);
    });
    obs.observe(el, { childList: true });
  }

  function iniciar() { observarResumo(); entradaUmaVez('corpo'); entradaUmaVez('cartoes'); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar); else iniciar();
})();
