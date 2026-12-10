"""Windows: faz o Chrome/Edge do robô escolher SOZINHO o certificado de uma pessoa no portal da prefeitura
(a janela "Selecione um certificado" trava o robô). Só age se o certificado dessa pessoa existir NESTE
computador; se não existir, não muda nada e o robô segue (entra com usuário e senha).

O nome da pessoa fica em itbi-service/certificado_nome.txt (fora do GitHub) ou na variável CERTIFICADO_NOME.
"""
import json
import os
import subprocess
import sys
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ORIGEM = "https://equiplano.toledo.pr.gov.br:7443"
CHAVES = (r"SOFTWARE\Policies\Google\Chrome\AutoSelectCertificateForUrls",
          r"SOFTWARE\Policies\Microsoft\Edge\AutoSelectCertificateForUrls")


def _norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if not unicodedata.combining(c)).upper().strip()


def nome_configurado():
    n = os.environ.get("CERTIFICADO_NOME", "").strip()
    arq = RAIZ / "certificado_nome.txt"
    if not n and arq.exists():
        n = arq.read_text(encoding="utf-8-sig").strip()
    return n


def nomes_no_windows():
    cmd = "Get-ChildItem Cert:\\CurrentUser\\My | Where-Object { $_.HasPrivateKey } | ForEach-Object { $_.GetNameInfo('SimpleName', $false) }"
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=30,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return [l.strip() for l in r.stdout.splitlines() if l.strip()]


def escolher_cn(nome, nomes):
    alvo = _norm(nome)
    return next((cn for cn in nomes if alvo and _norm(cn).startswith(alvo)), None)


def politica(cn):
    return json.dumps({"pattern": ORIGEM, "filter": {"SUBJECT": {"CN": cn}}}, ensure_ascii=False)


def configurar():
    """Devolve uma frase para mostrar na janela do robô."""
    if not sys.platform.startswith("win"):
        return ""
    nome = nome_configurado()
    if not nome:
        return "Certificado: nenhum nome configurado (o robô entra só com usuário e senha)."
    try:
        cn = escolher_cn(nome, nomes_no_windows())
    except Exception:
        return "Certificado: não consegui ler os certificados deste computador (segue sem)."
    import winreg
    for chave in CHAVES:
        try:
            k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, chave)
            if cn:
                winreg.SetValueEx(k, "1", 0, winreg.REG_SZ, politica(cn))
            else:
                try:
                    atual, _ = winreg.QueryValueEx(k, "1")
                    if ORIGEM in atual:
                        winreg.DeleteValue(k, "1")
                except OSError:
                    pass
            winreg.CloseKey(k)
        except OSError:
            pass
    if cn:
        return f"Certificado: o navegador do robô vai escolher sozinho o certificado de {nome} no portal."
    return f"Certificado de {nome} não está neste computador: o robô segue sem certificado (usuário e senha)."
