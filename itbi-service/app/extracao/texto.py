"""Texto de cada página do PDF. Se a página não tiver texto (PDF escaneado), usa OCR (Tesseract, português)."""
import io
import logging

import pdfplumber

from ..config import cfg

log = logging.getLogger("itbi.texto")
MIN_CHARS_TEXTO = 60     # página com menos letras que isso é tratada como imagem


def _tesseract():
    import os
    import pytesseract
    cmd = cfg.TESSERACT_CMD or next((c for c in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                                                 r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe") if os.path.exists(c)), "")
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    return pytesseract


def _ocr_pagina(pagina) -> str:
    pytesseract = _tesseract()
    from PIL import Image, ImageOps

    img = pagina.to_image(resolution=300).original
    if not isinstance(img, Image.Image):
        img = Image.open(io.BytesIO(img))
    img = ImageOps.grayscale(img)
    try:  # corrige páginas giradas (90/180/270)
        osd = pytesseract.image_to_osd(img, config="--psm 0 -c min_characters_to_try=5")
        giro = int(next((l.split(":")[1] for l in osd.splitlines() if l.startswith("Rotate:")), "0"))
        if giro:
            img = img.rotate(-giro, expand=True)
    except Exception:
        pass
    return pytesseract.image_to_string(img, lang="por", config="--psm 6")


def _pagina_e_imagem(pagina) -> bool:
    """Página escaneada com carimbo digital por cima: tem algum texto, mas o conteúdo é uma imagem grande."""
    try:
        area = float(pagina.width * pagina.height) or 1.0
        img = sum(abs((im["x1"] - im["x0"]) * (im["bottom"] - im["top"])) for im in pagina.images)
        return img / area > 0.45
    except Exception:
        return False


def extrair_paginas(caminho) -> list:
    """[{numero, texto, ocr}] — numero começa em 1."""
    paginas = []
    with pdfplumber.open(str(caminho)) as pdf:
        for i, p in enumerate(pdf.pages, start=1):
            texto = (p.extract_text() or "").strip()
            ocr = False
            if (len(texto) < MIN_CHARS_TEXTO or _pagina_e_imagem(p)) and i <= cfg.MAX_PAGINAS_OCR:
                try:
                    t2 = _ocr_pagina(p).strip()
                    if len(t2) > 40:
                        texto, ocr = t2 + "\n" + texto, True
                except Exception as e:  # OCR indisponível: segue com o que tem e a revisão humana resolve
                    log.warning("OCR falhou na página %s: %s", i, e)
            paginas.append({"numero": i, "texto": texto, "ocr": ocr})
    return paginas
