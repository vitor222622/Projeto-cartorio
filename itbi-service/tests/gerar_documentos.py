"""Gera matrículas e escrituras FICTÍCIAS (nomes, CPFs e CNPJs inventados, com dígitos válidos) para os testes.
Nenhum dado real. Uso: python tests/gerar_documentos.py <pasta>
"""
import random
import subprocess
import sys
import textwrap
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def cpf(seed):
    r = random.Random(seed)
    n = [r.randint(0, 9) for _ in range(9)]
    for k in (10, 11):
        s = sum(v * (k - i) for i, v in enumerate(n))
        n.append((s * 10) % 11 % 10)
    d = "".join(map(str, n))
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def cnpj(seed):
    r = random.Random(seed)
    n = [r.randint(0, 9) for _ in range(8)] + [0, 0, 0, 1]
    for pesos in ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]):
        s = sum(v * p for v, p in zip(n, pesos))
        n.append(0 if s % 11 < 2 else 11 - s % 11)
    d = "".join(map(str, n))
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


PESSOAS = {
    "V1": ("ANTÔNIO CARLOS PEREIRA", cpf(1)), "V2": ("LÚCIA HELENA PEREIRA", cpf(2)),
    "C1": ("JOÃO PAULO DA SILVA", cpf(3)), "C2": ("MARIA APARECIDA DOS SANTOS SILVA", cpf(4)),
    "C3": ("RAFAEL AUGUSTO MOREIRA", cpf(5)), "P1": ("FERNANDO LUIZ CASAGRANDE", cpf(6)),
    "P2": ("BEATRIZ HELENA KRUGER", cpf(7)), "R1": ("CLAUDIO ROBERTO MENDES", cpf(8)),
}
EMPRESA = ("AGROPECUÁRIA VALE VERDE LTDA", cnpj(9))


def qual_pf(k, estado="casado", sexo="o"):
    n, c = PESSOAS[k]
    return (f"{n}, brasileir{sexo}, {estado}, empresári{sexo}, portador{'a' if sexo == 'a' else ''} da cédula de identidade RG nº 9.{abs(hash(k)) % 899 + 100}.555-1 SSP/PR, "
            f"inscrit{sexo} no CPF/MF sob nº {c}, residente e domiciliad{sexo} na Rua das Palmeiras, nº 120, Centro, Toledo/PR")


def escrever_pdf(caminho, texto):
    c = canvas.Canvas(str(caminho), pagesize=A4)
    y = 800
    c.setFont("Helvetica", 10)
    for par in texto.strip().split("\n"):
        linhas = textwrap.wrap(par, 98) or [""]
        for linha in linhas:
            if y < 60:
                c.showPage()
                c.setFont("Helvetica", 10)
                y = 800
            c.drawString(50, y, linha)
            y -= 14
        y -= 4
    c.save()


CAB = "1º TABELIONATO DE NOTAS DE TOLEDO – ESTADO DO PARANÁ\nLIVRO 512-N – FOLHA 033 – PROTOCOLO 2026/000412\n"


def esc_casal_5050():
    return CAB + f"""ESCRITURA PÚBLICA DE COMPRA E VENDA que fazem {PESSOAS['V1'][0]} e outra, a favor de {PESSOAS['C1'][0]} e outra, na forma abaixo:
Aos dez (10) dias do mês de março do ano de dois mil e vinte e seis (2026), nesta cidade e comarca de Toledo, Estado do Paraná, perante mim, Tabelião, compareceram as partes entre si justas e contratadas, a saber:
OUTORGANTES VENDEDORES: {qual_pf('V1')}, e sua esposa {qual_pf('V2', sexo='a', estado='casada')}, casados sob o regime da comunhão parcial de bens;
OUTORGADOS COMPRADORES: {qual_pf('C1')}, e sua esposa {qual_pf('C2', sexo='a', estado='casada')}, casados sob o regime da comunhão parcial de bens, que adquirem em partes iguais, na proporção de 50% (cinquenta por cento) para cada um.
Os presentes reconhecidos como os próprios por mim, do que dou fé.
DO IMÓVEL: Lote de terras urbano nº 07, da quadra 15, com a área de 360,00 m2, situado na Rua Otávio Mendes, nº 845, Jardim Panorama, Toledo/PR, objeto da MATRÍCULA nº 45.678 do Registro de Imóveis da Comarca de Toledo, com inscrição imobiliária municipal nº 0030191, cadastrado na Prefeitura Municipal de Toledo.
Pelo presente instrumento, os outorgantes vendedores vendem aos outorgados compradores a totalidade do referido imóvel, pelo preço certo e ajustado de R$ 350.000,00 (trezentos e cinquenta mil reais), pagos neste ato, dando plena quitação.
O imóvel tem valor venal de R$ 210.500,00 conforme carnê do IPTU.
Emolumentos: R$ 2.345,67. FUNREJUS: R$ 700,00.
Toledo, 10 de março de 2026.
"""


def esc_7030_pj():
    return CAB + f"""ESCRITURA PÚBLICA DE COMPRA E VENDA
Aos vinte e dois dias do mês de abril de 2026, nesta cidade de Toledo, Estado do Paraná, compareceram:
OUTORGANTE VENDEDOR: {qual_pf('V1', estado='divorciado')};
OUTORGADOS COMPRADORES: {EMPRESA[0]}, pessoa jurídica de direito privado, inscrita no CNPJ/MF sob nº {EMPRESA[1]}, com sede na Rodovia BR-467, km 5, Toledo/PR, neste ato representada por seu sócio administrador {qual_pf('R1')}; e {qual_pf('C3', estado='solteiro')}.
A aquisição se dará da seguinte forma: cabendo à {EMPRESA[0]} 70% (setenta por cento) do imóvel e a RAFAEL AUGUSTO MOREIRA 30% (trinta por cento) do imóvel.
DO IMÓVEL: Imóvel urbano situado na Avenida Parigot de Souza, nº 2210, Centro, Toledo/PR, matrícula nº 12.003 do Registro de Imóveis de Toledo, inscrição imobiliária nº 15520.
Pelo preço certo e ajustado de R$ 1.200.000,00 (um milhão e duzentos mil reais).
"""


def esc_parcial():
    return CAB + f"""ESCRITURA PÚBLICA DE COMPRA E VENDA DE PARTE IDEAL
Aos 05 dias do mês de maio de 2026, em Toledo/PR, compareceram:
OUTORGANTE VENDEDORA: {qual_pf('V2', sexo='a', estado='viúva')};
OUTORGADO COMPRADOR: {qual_pf('C3', estado='solteiro')}.
DO IMÓVEL: parte ideal correspondente a 50% (cinquenta por cento) do imóvel urbano da Rua Guarani, nº 77, Vila Pioneiro, Toledo/PR, matrícula nº 9.876, inscrição imobiliária municipal nº 2210.
Pelo preço certo e ajustado de R$ 90.000,00.
"""


def esc_sem_percentual():
    return CAB + f"""ESCRITURA PÚBLICA DE COMPRA E VENDA
Aos 12 dias do mês de junho de 2026, em Toledo/PR, compareceram:
OUTORGANTE VENDEDOR: {qual_pf('V1', estado='solteiro')};
OUTORGADOS COMPRADORES: {qual_pf('C1')}, e {qual_pf('C3', estado='solteiro')}.
DO IMÓVEL: Rua Sete de Setembro, nº 300, Centro, Toledo/PR, matrícula nº 333, inscrição imobiliária nº 4455.
Pelo preço certo e ajustado de R$ 400.000,00.
"""


def esc_permuta():
    return CAB + f"""ESCRITURA PÚBLICA DE PERMUTA
Aos quinze dias do mês de julho do ano de dois mil e vinte e seis, nesta cidade de Toledo, Estado do Paraná, compareceram:
PRIMEIRO PERMUTANTE: {qual_pf('P1', estado='solteiro')};
SEGUNDA PERMUTANTE: {qual_pf('P2', sexo='a', estado='solteira')}.
Os presentes reconhecidos como os próprios.
O PRIMEIRO PERMUTANTE é proprietário do imóvel urbano da Rua Barão do Rio Branco, nº 1500, Centro, Toledo/PR, objeto da matrícula nº 20.111, inscrição imobiliária nº 7001, ao qual atribuem o valor de R$ 300.000,00.
A SEGUNDA PERMUTANTE é proprietária do imóvel urbano da Rua Santos Dumont, nº 410, Vila Industrial, Toledo/PR, objeto da matrícula nº 20.222, inscrição imobiliária nº 7002, ao qual atribuem o valor de R$ 300.000,00.
Pelo presente, permutam entre si os referidos imóveis, sem torna.
"""


def esc_modelo_real():
    """Mesma ESTRUTURA da escritura real do cartório (títulos numerados, PJ com 2 administradores,
    comprador com companheira ANUENTE, matrícula do registro civil no meio) — com dados inventados."""
    return f"""Livro nº 900-N   Folhas nº 001/005
ESCRITURA PÚBLICA DE COMPRA E VENDA, QUE FAZ NESTAS NOTAS CONFORME SEGUE:
S A I B A M todos quantos esta Pública Escritura de Compra e Venda bastante virem, que aos cinco dias do mês de novembro do ano de dois mil e vinte e seis (05/11/2026), nesta Cidade, Município e Comarca de Toledo, Estado do Paraná, compareceram as partes, a saber:
1 - OUTORGANTE VENDEDORA
{EMPRESA[0]}, sociedade empresária limitada, inscrito no CNPJ/MF sob nº {EMPRESA[1]}, com sede na Avenida Brasil, nº 10, Zona 01, em Maringá-PR, conforme Certidão Simplificada expedida em 26/10/2026, neste ato representada por seus administradores: {qual_pf('R1')}; e, {qual_pf('V1')}, neste ato representado por {PESSOAS['R1'][0]}, acima qualificado, nomeado nos termos de Procuração lavrada aos 28/07/2020.
2 - OUTORGADO COMPRADOR
{PESSOAS['C3'][0]}, brasileiro, divorciado (nos termos do Assento de Casamento com averbação de divórcio lavrada sob matrícula nº 085894 01 55 1988 3 00001 048 00000096 91, no Ofício de Registro Civil de Toledo-PR), agricultor, inscrito no CPF/MF sob nº {PESSOAS['C3'][1]}, neste ato com anuência de sua companheira {PESSOAS['C2'][0]}, brasileira, divorciada (nos termos do Assento de Casamento lavrado sob matrícula nº 086736 01 55 1996 2 00005 020 0000667 32, no Ofício de Registro Civil de Cafelândia-PR), do lar, inscrita no CPF/MF sob nº {PESSOAS['C2'][1]}, residentes na Localidade de Novo Sobradinho, Zona Rural, em Toledo-PR;
3 - CAPACIDADE DAS PARTES
Todos os presentes acima nomeados são maiores e capazes.
5 - DO OBJETO
Pela Outorgante VENDEDORA, foi-me dito que, por força da Matrícula nº 45.678, do 1º Ofício de Registro de Imóveis da Cidade de Toledo-PR, é senhora e legítima proprietária do seguinte imóvel: LOTE URBANO N° 111 (cento e onze), com a área de 360,00m², da Quadra nº 31, do LOTEAMENTO RESIDENCIAL BOA VISTA, localizado no Distrito de Novo Sobradinho, com as seguintes confrontações: NORTE: Com a Rua das Flores, na extensão de 12,00 metros. Cadastro Municipal: 75363.
6 - DA TRANSFERÊNCIA DO DIREITO DE PROPRIEDADE
Que a Outorgante Vendedora, possuindo o imóvel livre e desembaraçado de qualquer ônus, vende ao Outorgado Comprador pelo valor de R$ 80.000,00 (oitenta mil reais), pagos neste ato.
Ato protocolado sob nº 3577/2026, em data de 05/11/2026 Emolumentos: R$ 1.377,24, Funrejus: R$ 300,00. Toledo-PR, 05 de novembro de 2026.
"""


def matricula_modelo_real():
    return f"""1º SERVIÇO DE REGISTRO DE IMÓVEIS - COMARCA DE TOLEDO
LIVRO 2 - REGISTRO GERAL
Matrícula nº 45.678 Folha 1 Toledo, 09/06/2023
IMÓVEL: LOTE URBANO Nº 111, com a área de 360,00m², da Quadra nº 31, do LOTEAMENTO RESIDENCIAL BOA VISTA. Cadastro Municipal: 75363. Proprietária: {EMPRESA[0]}, CNPJ {EMPRESA[1]}, pessoa jurídica de direito privado, com sede à Avenida Brasil, nº 10, Maringá-PR. Registros Anteriores: R.3/M-56.204, em 19/06/2013. Protocolo nº 322.899.
CERTIFICO e dou fé, que esta cópia é a exata reprodução da Matrícula nº 45.678. Toledo, 05 de novembro de 2026.
"""


def matricula_45678(desatualizada=False):
    data_cert = "02 de janeiro de 2025" if desatualizada else "05 de março de 2026"
    return f"""REGISTRO DE IMÓVEIS DA COMARCA DE TOLEDO – PR
MATRÍCULA Nº 45.678
IMÓVEL: Lote de terras urbano nº 07, quadra 15, área de 360,00 m2, Rua Otávio Mendes, nº 845, Jardim Panorama, Toledo/PR. Inscrição imobiliária municipal nº 0030191.
PROPRIETÁRIO: LOTEADORA TOLEDO SUL LTDA, CNPJ nº {cnpj(77)}.
R-1/45.678 – COMPRA E VENDA. Transmitente: LOTEADORA TOLEDO SUL LTDA, CNPJ nº {cnpj(77)}. Adquirentes: {PESSOAS['V1'][0]}, CPF nº {PESSOAS['V1'][1]}, e sua esposa {PESSOAS['V2'][0]}, CPF nº {PESSOAS['V2'][1]}. Valor R$ 80.000,00. Em 14/02/2012.
AV-2/45.678 – Construção de residência com 120,00 m2. Em 03/05/2014.
CERTIFICO que a presente é reprodução fiel da matrícula. Toledo, {data_cert}.
"""


def escaneado(pdf, destino):
    """Transforma o PDF em imagens (como se fosse escaneado) — testa o OCR."""
    tmp = Path(destino).with_suffix("")
    subprocess.run(["pdftoppm", "-r", "200", "-png", str(pdf), str(tmp)], check=True)
    imgs = sorted(tmp.parent.glob(tmp.name + "-*.png"))
    import img2pdf
    Path(destino).write_bytes(img2pdf.convert([str(i) for i in imgs]))
    for i in imgs:
        i.unlink()


def gerar(pasta):
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    docs = {
        "escritura_casal_5050.pdf": esc_casal_5050(), "escritura_pj_7030.pdf": esc_7030_pj(),
        "escritura_parcial.pdf": esc_parcial(), "escritura_sem_percentual.pdf": esc_sem_percentual(),
        "escritura_permuta.pdf": esc_permuta(), "matricula_45678.pdf": matricula_45678(),
        "matricula_45678_desatualizada.pdf": matricula_45678(True),
        "escritura_modelo_real.pdf": esc_modelo_real(), "matricula_modelo_real.pdf": matricula_modelo_real(),
    }
    for nome, txt in docs.items():
        escrever_pdf(pasta / nome, txt)
    escaneado(pasta / "escritura_casal_5050.pdf", pasta / "escritura_casal_5050_escaneada.pdf")
    escaneado(pasta / "matricula_45678.pdf", pasta / "matricula_45678_escaneada.pdf")
    escaneado(pasta / "matricula_modelo_real.pdf", pasta / "matricula_modelo_real_escaneada.pdf")
    return pasta


if __name__ == "__main__":
    print(gerar(sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures"))
