"""Modelos de contrato: o texto da loja com os campos do atendimento.

O corpo do modelo é texto comum. Onde aparecer um campo entre chaves —
``{cliente}``, ``{aparelho}``, ``{valor}`` — o sistema põe o dado do
atendimento na hora de gerar o contrato.

A troca é feita campo a campo, e não por ``str.format``: uma chave solta no
texto ("{" digitado sem querer) não pode derrubar a geração do documento, e um
campo escrito errado tem que **aparecer no papel** do jeito que foi digitado,
para quem escreveu o modelo enxergar o engano.

Este módulo não conhece banco nem interface de propósito: só texto. Quem monta
o dicionário de dados é o repositório.
"""

from __future__ import annotations

import re

#: Cada campo com a explicação que aparece na tela de modelos.
CAMPOS: tuple[tuple[str, str], ...] = (
    ("loja", "Nome da loja"),
    ("loja_documento", "CNPJ ou CPF da loja"),
    ("loja_endereco", "Endereço da loja"),
    ("loja_telefone", "Telefone da loja"),
    ("cliente", "Nome do cliente"),
    ("cliente_documento", "CPF ou CNPJ do cliente"),
    ("cliente_endereco", "Endereço do cliente"),
    ("cliente_telefone", "Telefone do cliente"),
    ("aparelho", "Marca e modelo do aparelho"),
    ("imei", "Número de série ou IMEI"),
    ("defeito", "Defeito relatado na ordem"),
    ("servico", "Serviço executado na ordem"),
    ("os", "Número da ordem de serviço"),
    ("venda", "Número da venda"),
    ("tecnico", "Técnico responsável"),
    ("vendedor", "Quem atendeu no balcão"),
    ("valor", "Valor total do contrato"),
    ("entrada", "Entrada paga"),
    ("financiado", "Valor menos a entrada"),
    ("parcelas", "Número de parcelas"),
    ("valor_parcela", "Valor de cada parcela"),
    ("primeiro_vencimento", "Data da primeira parcela"),
    ("tabela_parcelas", "Lista das parcelas, uma por linha"),
    ("inicio", "Início da cobertura"),
    ("fim", "Fim da cobertura"),
    ("prazo_dias", "Dias de cobertura"),
    ("data", "Data de hoje"),
    ("cidade", "Cidade da loja"),
)

#: Só para consulta rápida de quem já existe.
NOMES = tuple(nome for nome, _ in CAMPOS)

_CAMPO = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def resolver(corpo: str, dados: dict[str, str]) -> str:
    """Troca os campos conhecidos pelos dados; deixa o resto como está."""

    def trocar(achado: re.Match[str]) -> str:
        nome = achado.group(1)
        if nome in dados:
            return dados[nome]
        return achado.group(0)

    return _CAMPO.sub(trocar, corpo)


def campos_usados(corpo: str) -> list[str]:
    """Os campos citados no texto, na ordem em que aparecem, sem repetir."""
    vistos: list[str] = []
    for achado in _CAMPO.finditer(corpo):
        if achado.group(1) not in vistos:
            vistos.append(achado.group(1))
    return vistos


def campos_desconhecidos(corpo: str) -> list[str]:
    """O que o sistema não sabe preencher — quase sempre erro de digitação."""
    return [nome for nome in campos_usados(corpo) if nome not in NOMES]


# --------------------------------------------------------- modelos de fábrica

#: Os textos que a loja encontra pronta na primeira abertura. Servem para
#: começar a trabalhar no mesmo dia; são um ponto de partida, não uma peça
#: jurídica — cada loja deve passar os seus pelo próprio advogado.
MODELOS_PADRAO: tuple[tuple[str, str, str], ...] = (
    (
        "SERVICO",
        "Contrato de prestação de serviço",
        """CONTRATANTE: {cliente}, inscrito(a) no CPF/CNPJ sob o nº {cliente_documento},
residente em {cliente_endereco}, telefone {cliente_telefone}.

CONTRATADA: {loja}, inscrita no CNPJ/CPF sob o nº {loja_documento},
com endereço em {loja_endereco}, telefone {loja_telefone}.

1. OBJETO
A CONTRATADA prestará serviço técnico no aparelho {aparelho}, série/IMEI
{imei}, referente à ordem de serviço {os}.
Defeito relatado pelo CONTRATANTE: {defeito}

2. VALOR E PAGAMENTO
O valor total do serviço é de {valor}, incluídas as peças descritas na ordem
de serviço. Alterações de valor dependem de novo orçamento aprovado pelo
CONTRATANTE antes da execução.

3. PRAZO
O prazo de execução é o informado na ordem de serviço e conta a partir da
aprovação do orçamento. Atrasos por falta de peça no fornecedor serão
comunicados ao CONTRATANTE.

4. RESPONSABILIDADES
A CONTRATADA responde pelo serviço executado e pelas peças que aplicar. O
CONTRATANTE declara que os dados do aparelho são de sua responsabilidade e
que foi informado sobre a necessidade de cópia de segurança antes do reparo.

5. RETIRADA
O aparelho não retirado em até 90 dias após a comunicação da conclusão poderá
ser vendido para cobrir os custos do serviço, conforme o Código Civil.

{cidade}, {data}


_______________________________          _______________________________
{cliente}                                 {loja}
CONTRATANTE                               CONTRATADA""",
    ),
    (
        "GARANTIA",
        "Termo de garantia do serviço",
        """{loja} — CNPJ/CPF {loja_documento}
{loja_endereco} · {loja_telefone}

TERMO DE GARANTIA

Cliente: {cliente} — CPF/CNPJ {cliente_documento}
Aparelho: {aparelho} — série/IMEI {imei}
Ordem de serviço: {os}
Serviço executado: {servico}
Técnico responsável: {tecnico}

PRAZO
Este serviço tem garantia de {prazo_dias} dias, contados da retirada do
aparelho, com validade até {fim}.

O QUE A GARANTIA COBRE
Defeito no serviço executado e nas peças aplicadas por esta loja, descritos
na ordem de serviço acima.

O QUE A GARANTIA NÃO COBRE
Queda, contato com líquidos, oxidação, mau uso, sobrecarga elétrica,
violação do lacre de garantia, reparo feito por terceiros e defeito em
componente diferente do que foi reparado.

COMO ACIONAR
Basta trazer o aparelho e este termo à loja dentro do prazo. A avaliação é
gratuita e, confirmado o defeito coberto, o reparo também.

{cidade}, {data}


_______________________________
{loja}""",
    ),
    (
        "GARANTIA_ESTENDIDA",
        "Garantia estendida",
        """{loja} — CNPJ/CPF {loja_documento}
{loja_endereco} · {loja_telefone}

CERTIFICADO DE GARANTIA ESTENDIDA

Cliente: {cliente} — CPF/CNPJ {cliente_documento}
Telefone: {cliente_telefone}
Aparelho: {aparelho} — série/IMEI {imei}
Venda: {venda}

COBERTURA
Este certificado estende a garantia do aparelho acima pelo período de
{prazo_dias} dias, de {inicio} a {fim}, após o término da garantia do
fabricante.

VALOR
O CONTRATANTE pagou {valor} por esta cobertura, no ato da compra.

O QUE ESTÁ COBERTO
Defeito de funcionamento de origem elétrica ou eletrônica, nas mesmas
condições da garantia do fabricante.

O QUE NÃO ESTÁ COBERTO
Queda, tela quebrada, contato com líquidos, oxidação, bateria por desgaste de
uso, acessórios, mau uso, violação do lacre e reparo feito por terceiros.

COMO ACIONAR
Trazer o aparelho, este certificado e o comprovante de compra à loja. O prazo
de atendimento é o mesmo dos demais serviços.

Este certificado é pessoal e acompanha o aparelho identificado pelo IMEI.

{cidade}, {data}


_______________________________          _______________________________
{cliente}                                 {loja}""",
    ),
    (
        "VENDA_PARCELADA",
        "Contrato de venda parcelada",
        """CREDOR: {loja}, CNPJ/CPF {loja_documento}, {loja_endereco}, {loja_telefone}.

DEVEDOR: {cliente}, CPF/CNPJ {cliente_documento}, residente em
{cliente_endereco}, telefone {cliente_telefone}.

1. OBJETO
Compra realizada na venda {venda}, referente a {aparelho}, atendida por
{vendedor}.

2. VALORES
Valor total: {valor}
Entrada paga no ato: {entrada}
Saldo a prazo: {financiado}
Parcelamento: {parcelas}x de {valor_parcela}
Primeira parcela em {primeiro_vencimento}.

3. VENCIMENTOS
{tabela_parcelas}

4. PAGAMENTO
As parcelas serão pagas na loja, nas datas acima. O DEVEDOR se compromete a
comunicar mudança de telefone ou endereço enquanto houver saldo em aberto.

5. ATRASO
Parcela em atraso poderá sofrer os encargos previstos em lei. Persistindo o
atraso, o CREDOR poderá cobrar o saldo restante de uma só vez.

6. MERCADORIA
A mercadoria é entregue ao DEVEDOR no ato da compra, com as garantias
próprias do produto, que não dependem do pagamento das parcelas.

{cidade}, {data}


_______________________________          _______________________________
{cliente}                                 {loja}
DEVEDOR                                   CREDOR""",
    ),
)


__all__ = [
    "CAMPOS",
    "MODELOS_PADRAO",
    "NOMES",
    "campos_desconhecidos",
    "campos_usados",
    "resolver",
]
