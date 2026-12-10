"""Modo COMPUTADOR DO CARTÓRIO: roda o serviço só neste computador (endereço 127.0.0.1, ninguém de fora acessa).

Uso (o iniciar.bat faz isso):  python -m app.local
Na primeira vez cria a chave de criptografia dos documentos no arquivo .env.
"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ENV = Path(os.environ.get("ITBI_ENV") or RAIZ / ".env")


def garantir_env():
    if not ENV.exists():
        modelo = RAIZ / "windows" / "config.exemplo.env"
        ENV.write_text(modelo.read_text(encoding="utf-8") if modelo.exists() else "", encoding="utf-8")
    texto = ENV.read_text(encoding="utf-8-sig")
    if "DOCS_CHAVE=" not in texto or "DOCS_CHAVE=\n" in texto or texto.rstrip().endswith("DOCS_CHAVE="):
        from cryptography.fernet import Fernet
        linhas = [l for l in texto.splitlines() if not l.startswith("DOCS_CHAVE=")]
        linhas.append("DOCS_CHAVE=" + Fernet.generate_key().decode())
        ENV.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        print("Chave de criptografia criada no arquivo .env (guarde uma cópia: sem ela os PDFs guardados não abrem).")


def main():
    garantir_env()
    os.environ.setdefault("MODO_LOCAL", "1")
    os.environ.setdefault("DATA_DIR", str(RAIZ / "dados"))
    from .config import carregar_env_arquivo, cfg
    carregar_env_arquivo(ENV)
    cfg.recarregar()
    faltando = [k for k in ("APPS_SCRIPT_URL", "SITE_ORIGEM") if not getattr(cfg, k)]
    if faltando:
        print("Falta preencher no arquivo .env: " + ", ".join(faltando))
        sys.exit(1)
    if not (cfg.PORTAL_USUARIO and cfg.PORTAL_SENHA):
        print("Aviso: PORTAL_USUARIO/PORTAL_SENHA vazios no .env: a leitura dos documentos funciona, o portal não.")
    from .certificado import configurar
    msg = configurar()
    if msg:
        print(msg)
    from .api import criar_app
    app = criar_app()
    porta = int(os.environ.get("PORTA", "8950"))
    print(f"Serviço ITBI rodando em http://127.0.0.1:{porta}  (deixe esta janela aberta; para parar, feche-a)")
    print(f"Modo de envio: {'REAL LIGADO' if cfg.AUTO_SUBMIT else 'TESTE (nada é enviado à prefeitura)'}")
    try:
        from waitress import serve
        serve(app, host="127.0.0.1", port=porta, threads=8)
    except ImportError:          # sem waitress: servidor simples do Flask (serve para uma pessoa)
        app.run(host="127.0.0.1", port=porta, threaded=True)


if __name__ == "__main__":
    main()
