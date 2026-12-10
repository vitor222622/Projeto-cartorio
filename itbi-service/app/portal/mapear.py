"""MAPEADOR do portal — rode UMA vez com o login do cartório para conferir os campos reais.

NÃO preenche declaração e NUNCA clica em "Confirmar Declaração". Só:
  1) entra no portal; 2) abre a Declaração; 3) (opcional) pesquisa uma inscrição, abre o formulário do
  comprador e o de anexo, lista os campos e FECHA com "Cancelar"; 4) grava tudo em mapa_portal/.

Uso (no servidor ou no seu computador, com as variáveis PORTAL_USUARIO e PORTAL_SENHA definidas):
    python -m app.portal.mapear --inscricao 75363 [--visivel]
Depois compare mapa_portal/campos.json com app/portal/seletores.json e me mande o arquivo (sem a senha).
"""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from ..config import cfg
from ..seguranca import mascarar
from .automacao import ExecutorPortal, _url, carregar_seletores

JS_CAMPOS = """
(raiz) => {
  const r = raiz || document;
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const rot = e => {
    if (e.id) { const l = document.querySelector(`label[for="${e.id}"]`); if (l) return l.innerText.trim(); }
    const p = e.closest('label'); if (p) return p.innerText.trim();
    const prev = e.closest('.form-group, div')?.querySelector('label'); return prev ? prev.innerText.trim() : '';
  };
  return [...r.querySelectorAll('input, select, textarea, button, [role=button], [role=dialog], a.btn')].filter(vis).map(e => ({
    tag: e.tagName.toLowerCase(), tipo: e.type || '', id: e.id || '', name: e.name || '', rotulo: rot(e),
    placeholder: e.placeholder || '', texto: (e.innerText || e.value || '').trim().slice(0, 60),
    opcoes: e.tagName === 'SELECT' ? [...e.options].map(o => o.text.trim()) : undefined,
    classes: (e.className && e.className.baseVal === undefined ? e.className : '').slice(0, 80)
  }));
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inscricao", help="inscrição de um imóvel qualquer, só para abrir o formulário")
    ap.add_argument("--visivel", action="store_true", help="abre o navegador na tela")
    ap.add_argument("--saida", default="mapa_portal")
    a = ap.parse_args()
    out = Path(a.saida)
    out.mkdir(exist_ok=True)
    mapa = {}
    S = carregar_seletores()
    with sync_playwright() as p:
        from .automacao import abrir_navegador
        b = abrir_navegador(p, not a.visivel)
        pg = b.new_page(viewport={"width": 1400, "height": 1000})
        ex = ExecutorPortal(pg, S, evidencia=lambda n, png: (out / n).write_bytes(png))
        ex.login(cfg.PORTAL_USUARIO, cfg.PORTAL_SENHA)
        pg.goto(_url(S["rotas"]["declaracao"]), wait_until="domcontentloaded")
        pg.wait_for_timeout(2500)
        mapa["declaracao_inicio"] = pg.evaluate(JS_CAMPOS)
        ex.foto("mapa_declaracao")
        if a.inscricao:
            try:
                ex.escolher("imovel.cadastro", "Imóvel urbano")
                ex.preencher("imovel.inscricao", a.inscricao)
                ex.achar("imovel.pesquisar").click()
                pg.wait_for_timeout(4000)
                mapa["declaracao_formulario"] = pg.evaluate(JS_CAMPOS)
                ex.foto("mapa_formulario")
                ex.achar("comprador.adicionar").click()
                pg.wait_for_timeout(1500)
                mapa["modal_comprador"] = pg.evaluate(JS_CAMPOS)
                ex.foto("mapa_modal_comprador")
                pg.keyboard.press("Escape")
                for nome in ("Cancelar", "Fechar", "×"):
                    btn = pg.get_by_role("button", name=nome)
                    if btn.count() and btn.first.is_visible():
                        btn.first.click()
                        break
                pg.wait_for_timeout(800)
                anexo = ex.achar("anexo.adicionar", espera_ms=3000, obrigatorio=False)
                if anexo:
                    anexo.click()
                    pg.wait_for_timeout(1200)
                    mapa["modal_anexo"] = pg.evaluate(JS_CAMPOS)
                    ex.foto("mapa_modal_anexo")
                    pg.get_by_role("button", name="Cancelar").first.click()
            except Exception as e:
                mapa["erro"] = mascarar(str(e))
        # confere cada seletor do seletores.json na página atual
        mapa["verificacao_seletores"] = {}
        for chave, item in S.items():
            if isinstance(item, dict) and item.get("tentativas"):
                el = ex.achar(chave, espera_ms=300, obrigatorio=False)
                mapa["verificacao_seletores"][chave] = "achado" if el else "não visível nesta tela"
        b.close()
    (out / "campos.json").write_text(mascarar(json.dumps(mapa, ensure_ascii=False, indent=1)), encoding="utf-8")
    print(f"Pronto. Veja {out}/campos.json e os prints. Nada foi enviado à prefeitura.")


if __name__ == "__main__":
    main()
