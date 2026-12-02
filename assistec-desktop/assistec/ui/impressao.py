"""Ficha impressa da ordem de serviço.

Serve como comprovante de entrada assinado pelo cliente e, depois de concluída,
como comprovante de entrega com o termo de garantia. O conteúdo é montado em
HTML simples porque é o que o mecanismo de impressão do Qt renderiza — e o
mesmo texto pode ser salvo em PDF pelo próprio diálogo do Windows.
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QRectF, QUrl
from PySide6.QtGui import QImage, QPainter, QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import QWidget

from ..configuracao import ConfigLoja
from ..dominio import Contrato, Orcamento, OrdemServico, TipoItemOrcamento
from ..formato import data_curta, documento, reais, telefone
from ..repositorio import Repositorio

#: Cinza neutro para os textos secundários: o cinza-azulado da tela puxa para o
#: azul quando impresso em cores.
CINZA = "#54595f"

#: Altura do logotipo no papel, em pontos. Alto o bastante para ser reconhecido
#: e baixo o bastante para não empurrar o conteúdo para a segunda folha.
ALTURA_DO_LOGOTIPO = 44
ALTURA_NO_CUPOM = 30


def preparar_logotipo(
    documento: QTextDocument, dado: bytes | None, altura: int = ALTURA_DO_LOGOTIPO
) -> str:
    """Registra a imagem no documento e devolve a etiqueta ``<img>``.

    O mecanismo de texto do Qt não lê ``data:``; a imagem precisa ser registrada
    como recurso do documento e chamada por um nome. Sem logotipo — ou com um
    arquivo que não abre — devolve texto vazio, e o cabeçalho sai só com o nome
    da loja, como sempre saiu.
    """
    if not dado:
        return ""

    imagem = QImage()
    if not imagem.loadFromData(dado) or imagem.isNull():
        return ""

    documento.addResource(QTextDocument.ResourceType.ImageResource, QUrl("logotipo"), imagem)
    largura = max(1, round(imagem.width() * altura / max(1, imagem.height())))
    return f"<img src='logotipo' width='{largura}' height='{altura}'><br>"


def _linha(titulo: str, conteudo: str) -> str:
    if not conteudo:
        return ""
    return (
        f"<p style='margin:10px 0 2px 0; font-size:8pt; color:{CINZA};"
        f"letter-spacing:0.5px;'><b>{escape(titulo).upper()}</b></p>"
        f"<p style='margin:0; font-size:9.5pt;'>{escape(conteudo).replace(chr(10), '<br>')}</p>"
    )


def html_ordem(repo: Repositorio, ordem: OrdemServico, loja: ConfigLoja, logotipo: str = "") -> str:
    cliente = repo.obter_cliente(ordem.cliente_id)
    aparelho = repo.obter_aparelho(ordem.aparelho_id)
    pagamentos = repo.listar_pagamentos(ordem_id=ordem.id)

    dados_loja = logotipo + "<br>".join(
        filter(
            None,
            [
                f"<b style='font-size:12pt;'>{escape(loja.nome)}</b>",
                escape(documento(loja.documento)) if loja.documento else "",
                escape(loja.endereco) if loja.endereco else "",
                escape(telefone(loja.telefone)) if loja.telefone else "",
            ],
        )
    )

    dados_cliente = "<br>".join(
        filter(
            None,
            [
                f"<b>{escape(cliente.nome)}</b>" if cliente else "—",
                escape(documento(cliente.documento)) if cliente and cliente.documento else "",
                escape(telefone(cliente.telefone)) if cliente and cliente.telefone else "",
                # O endereço destrinchado do cadastro completo, quando existe.
                escape(cliente.endereco_completo) if cliente else "",
                escape(f"CEP {cliente.cep}") if cliente and cliente.cep else "",
            ],
        )
    )

    detalhes_aparelho = []
    if aparelho:
        detalhes_aparelho.append(f"<b>{escape(aparelho.descricao)}</b>")
        linha_tipo = " · ".join(filter(None, [aparelho.tipo, aparelho.cor]))
        if linha_tipo:
            detalhes_aparelho.append(escape(linha_tipo))
        if aparelho.serie:
            detalhes_aparelho.append(f"Série/IMEI: {escape(aparelho.serie)}")
        if aparelho.acessorios:
            detalhes_aparelho.append(f"Acessórios: {escape(aparelho.acessorios)}")

    # ------------------------------------------------------------- peças
    tabela_produtos = ""
    if ordem.itens:
        linhas = "".join(
            f"<tr>"
            f"<td style='padding:3px 0;'>{escape(item.descricao)}</td>"
            f"<td align='right' style='padding:3px 0;'>{item.quantidade}</td>"
            f"<td align='right' style='padding:3px 0;'>{reais(item.valor_unitario)}</td>"
            f"<td align='right' style='padding:3px 0;'>{reais(item.subtotal)}</td>"
            f"</tr>"
            for item in ordem.itens
        )
        tabela_produtos = f"""
        <p style='margin:12px 0 3px 0; font-size:8pt; color:{CINZA};'><b>PEÇAS E MATERIAIS</b></p>
        <table width='100%' cellspacing='0' style='font-size:9pt;'>
          <tr style='color:{CINZA}; font-size:8pt;'>
            <td><b>DESCRIÇÃO</b></td>
            <td align='right' width='50'><b>QTD.</b></td>
            <td align='right' width='80'><b>UNITÁRIO</b></td>
            <td align='right' width='80'><b>TOTAL</b></td>
          </tr>
          {linhas}
        </table>
        """

    # ---------------------------------------------------------- pagamentos
    tabela_pagamentos = ""
    if pagamentos:
        linhas = "".join(
            f"<tr><td style='padding:2px 0;'>{data_curta(p['pago_em'])} · "
            f"{escape(p['forma'].rotulo)}</td>"
            f"<td align='right' style='padding:2px 0;'>{reais(p['valor'])}</td></tr>"
            for p in pagamentos
        )
        tabela_pagamentos = f"""
        <p style='margin:12px 0 3px 0; font-size:8pt; color:{CINZA};'><b>PAGAMENTOS</b></p>
        <table width='55%' cellspacing='0' style='font-size:9pt;'>{linhas}</table>
        """

    desconto = (
        f"<tr><td>Desconto</td><td align='right'>- {reais(ordem.desconto)}</td></tr>"
        if ordem.desconto
        else ""
    )
    pago = (
        f"<tr><td>Pago</td><td align='right'>{reais(ordem.pago)}</td></tr>"
        f"<tr><td><b>Saldo</b></td><td align='right'><b>{reais(ordem.saldo)}</b></td></tr>"
        if ordem.pago
        else ""
    )

    return f"""
    <html><body style="font-family:'Segoe UI'; color:#0d1522;">
    <table width='100%' cellspacing='0'>
      <tr>
        <td valign='top' style='font-size:9pt;'>{dados_loja}</td>
        <td valign='top' align='right' style='font-size:9pt;'>
          <span style='font-size:8pt; color:{CINZA};'><b>ORDEM DE SERVIÇO</b></span><br>
          <span style='font-size:17pt;'><b>{ordem.identificacao}</b></span><br>
          <span style='color:{CINZA};'>Entrada: {data_curta(ordem.entrada_em)}</span><br>
          <span style='color:{CINZA};'>Situação: {escape(ordem.status.rotulo)}</span>
        </td>
      </tr>
    </table>
    <hr style='height:2px; background:#0d1522;'>

    <table width='100%' cellspacing='0' style='font-size:9.5pt;'>
      <tr>
        <td valign='top' width='50%'>
          <p style='margin:0 0 2px 0; font-size:8pt; color:{CINZA};'><b>CLIENTE</b></p>
          {dados_cliente}
        </td>
        <td valign='top' width='50%'>
          <p style='margin:0 0 2px 0; font-size:8pt; color:{CINZA};'><b>APARELHO</b></p>
          {"<br>".join(detalhes_aparelho) if detalhes_aparelho else "—"}
        </td>
      </tr>
    </table>
    <hr style='height:1px; background:#e2e6ec;'>

    {_linha("Defeito relatado", ordem.defeito)}
    {_linha("Laudo técnico", ordem.laudo)}
    {_linha("Serviço executado", ordem.solucao)}

    {tabela_produtos}
    <hr style='height:1px; background:#e2e6ec;'>

    <table width='100%' cellspacing='0'>
      <tr><td width='60%'></td><td>
        <table width='100%' cellspacing='0' style='font-size:9.5pt;'>
          <tr><td>Mão de obra</td><td align='right'>{reais(ordem.valor_servico)}</td></tr>
          <tr><td>Peças</td><td align='right'>{reais(ordem.total_itens)}</td></tr>
          {desconto}
          <tr><td style='font-size:11pt;'><b>Total</b></td>
              <td align='right' style='font-size:11pt;'><b>{reais(ordem.total)}</b></td></tr>
          {pago}
        </table>
      </td></tr>
    </table>

    {tabela_pagamentos}
    <hr style='height:1px; background:#e2e6ec;'>

    <p style='margin:10px 0 2px 0; font-size:8pt; color:{CINZA};'>
      <b>TERMO DE GARANTIA — {ordem.garantia_dias} DIAS</b></p>
    <p style='margin:0; font-size:8.5pt; color:{CINZA};'>{escape(loja.texto_garantia)}</p>

    <br><br><br>
    <table width='100%' cellspacing='0' style='font-size:8.5pt;'>
      <tr>
        <td align='center' width='45%'>
          <hr style='height:1px; background:#0d1522;'>
          Assinatura do cliente<br>
          <span style='color:{CINZA};'>{escape(cliente.nome) if cliente else ""}</span>
        </td>
        <td width='10%'></td>
        <td align='center' width='45%'>
          <hr style='height:1px; background:#0d1522;'>
          Responsável pelo atendimento<br>
          <span style='color:{CINZA};'>{escape(ordem.tecnico or loja.nome)}</span>
        </td>
      </tr>
    </table>
    </body></html>
    """


def imprimir_ordem(pai: QWidget, repo: Repositorio, ordem: OrdemServico, loja: ConfigLoja) -> None:
    """Abre a pré-visualização do Windows, de onde se imprime ou salva em PDF."""
    documento_impressao = QTextDocument()
    marca = preparar_logotipo(documento_impressao, repo.obter_logotipo())
    documento_impressao.setHtml(html_ordem(repo, ordem, loja, marca))

    impressora = QPrinter(QPrinter.PrinterMode.HighResolution)
    impressora.setDocName(f"{ordem.identificacao} - {ordem.cliente_nome}")

    dialogo = QPrintPreviewDialog(impressora, pai)
    dialogo.setWindowTitle(f"Ficha da {ordem.identificacao}")
    dialogo.resize(900, 780)
    dialogo.paintRequested.connect(documento_impressao.print_)
    dialogo.exec()


# ------------------------------------------------------------ cupom da venda

#: Largura do cupom em pontos. 80 mm é a bobina da impressora térmica de balcão;
#: em papel comum o texto sai centralizado nessa mesma faixa estreita.
LARGURA_CUPOM = 226


def html_cupom(repo: Repositorio, venda_id: int, loja: ConfigLoja, logotipo: str = "") -> str:
    """Comprovante da venda, no formato da bobina de 80 mm.

    Não é documento fiscal: o sistema é offline e não emite NFC-e. Serve como
    comprovante de compra, base da troca e conferência do que foi levado.
    """
    venda = repo.obter_venda(venda_id)
    if venda is None:
        return ""

    pagamentos = repo.listar_pagamentos(venda_id=venda_id)

    cabecalho = logotipo + "<br>".join(
        filter(
            None,
            [
                f"<b>{escape(loja.nome)}</b>",
                escape(documento(loja.documento)) if loja.documento else "",
                escape(loja.endereco) if loja.endereco else "",
                escape(telefone(loja.telefone)) if loja.telefone else "",
            ],
        )
    )

    linhas_itens = "".join(
        f"<tr><td colspan='2' style='padding-top:5px;'>{escape(item.descricao)}</td></tr>"
        f"<tr><td style='color:{CINZA};'>{item.quantidade} x {reais(item.valor_unitario)}"
        f"{f' − {reais(item.desconto)}' if item.desconto else ''}</td>"
        f"<td align='right'><b>{reais(item.subtotal)}</b></td></tr>"
        for item in venda.itens
    )

    def _linha_de_pagamento(pagamento: dict) -> str:
        parcelas = pagamento["parcelas"]
        detalhe = f" em {parcelas}x" if parcelas > 1 else ""
        return (
            f"<tr><td style='color:{CINZA};'>{escape(pagamento['forma'].rotulo)}{detalhe}</td>"
            f"<td align='right'>{reais(pagamento['valor'])}</td></tr>"
        )

    linhas_pagamento = "".join(_linha_de_pagamento(p) for p in pagamentos)

    desconto = (
        f"<tr><td>Desconto</td><td align='right'>− {reais(venda.desconto)}</td></tr>"
        if venda.desconto
        else ""
    )

    quando = venda.concluida_em or venda.criado_em

    return f"""
    <html><body style="font-family:'Segoe UI', Arial, sans-serif; font-size:8.5pt;
                       width:{LARGURA_CUPOM}px;">
    <div align="center" style="line-height:1.35;">{cabecalho}</div>
    <hr style="border:0; border-top:1px dashed #999;">

    <table width="100%" cellspacing="0" cellpadding="0">
      <tr><td><b>{escape(venda.identificacao)}</b></td>
          <td align="right" style="color:{CINZA};">{quando.strftime("%d/%m/%Y %H:%M")}</td></tr>
      <tr><td colspan="2" style="color:{CINZA};">
            Cliente: {escape(venda.cliente_nome or "Consumidor")}
            {f"· Vendedor: {escape(venda.vendedor)}" if venda.vendedor else ""}
          </td></tr>
    </table>
    <hr style="border:0; border-top:1px dashed #999;">

    <table width="100%" cellspacing="0" cellpadding="0">{linhas_itens}</table>
    <hr style="border:0; border-top:1px dashed #999;">

    <table width="100%" cellspacing="0" cellpadding="0">
      {desconto}
      <tr><td style="font-size:11pt;"><b>TOTAL</b></td>
          <td align="right" style="font-size:11pt;"><b>{reais(venda.total)}</b></td></tr>
      {linhas_pagamento}
    </table>
    <hr style="border:0; border-top:1px dashed #999;">

    <p style="font-size:7.5pt; color:{CINZA}; line-height:1.4;">
      {escape(loja.texto_cupom).replace(chr(10), "<br>")}
    </p>
    <p align="center" style="font-size:7.5pt; color:{CINZA};">Obrigado pela preferência!</p>
    </body></html>
    """


def imprimir_cupom(pai: QWidget, repo: Repositorio, venda_id: int, loja: ConfigLoja) -> None:
    documento_impressao = QTextDocument()
    marca = preparar_logotipo(documento_impressao, repo.obter_logotipo(), ALTURA_NO_CUPOM)

    conteudo = html_cupom(repo, venda_id, loja, marca)
    if not conteudo:
        return

    documento_impressao.setHtml(conteudo)
    documento_impressao.setTextWidth(LARGURA_CUPOM)

    impressora = QPrinter(QPrinter.PrinterMode.HighResolution)
    impressora.setDocName(f"Cupom V-{venda_id:05d}")

    dialogo = QPrintPreviewDialog(impressora, pai)
    dialogo.setWindowTitle("Cupom da venda")
    dialogo.resize(600, 780)
    dialogo.paintRequested.connect(documento_impressao.print_)
    dialogo.exec()


# ------------------------------------------------------ impressões avulsas


# ------------------------------------------------------------ orçamento


def html_orcamento(
    repo: Repositorio, orcamento: Orcamento, loja: ConfigLoja, logotipo: str = ""
) -> str:
    """A proposta em uma folha: o que entra, quanto custa e até quando vale.

    Produto e serviço aparecem em blocos separados porque é a primeira coisa
    que o cliente pergunta — "quanto é só a peça?". Somar tudo numa lista só
    obriga a explicar de novo no balcão.
    """
    cliente = repo.obter_cliente(orcamento.cliente_id) if orcamento.cliente_id else None
    aparelho = repo.obter_aparelho(orcamento.aparelho_id) if orcamento.aparelho_id else None

    dados_loja = logotipo + "<br>".join(
        filter(
            None,
            [
                f"<b style='font-size:12pt;'>{escape(loja.nome)}</b>",
                escape(documento(loja.documento)) if loja.documento else "",
                escape(loja.endereco) if loja.endereco else "",
                escape(telefone(loja.telefone)) if loja.telefone else "",
            ],
        )
    )

    dados_cliente = "<br>".join(
        filter(
            None,
            [
                f"<b>{escape(cliente.nome)}</b>" if cliente else "<b>Consumidor</b>",
                escape(documento(cliente.documento)) if cliente and cliente.documento else "",
                escape(telefone(cliente.telefone)) if cliente and cliente.telefone else "",
            ],
        )
    )

    detalhes_aparelho = "—"
    if aparelho:
        partes = [f"<b>{escape(aparelho.descricao)}</b>"]
        linha_tipo = " · ".join(filter(None, [aparelho.tipo, aparelho.cor]))
        if linha_tipo:
            partes.append(escape(linha_tipo))
        if aparelho.serie:
            partes.append(f"Série/IMEI: {escape(aparelho.serie)}")
        detalhes_aparelho = "<br>".join(partes)

    blocos = "".join(
        _bloco_de_itens(orcamento, tipo, titulo)
        for tipo, titulo in (
            (TipoItemOrcamento.PRODUTO, "PRODUTOS E PEÇAS"),
            (TipoItemOrcamento.SERVICO, "SERVIÇOS"),
        )
    )

    parciais = ""
    if orcamento.tem_produto and orcamento.tem_servico:
        parciais = (
            f"<tr><td>Produtos</td>"
            f"<td align='right'>{reais(orcamento.total_produtos)}</td></tr>"
            f"<tr><td>Serviços</td>"
            f"<td align='right'>{reais(orcamento.total_servicos)}</td></tr>"
        )

    desconto = (
        f"<tr><td>Desconto</td><td align='right'>- {reais(orcamento.desconto)}</td></tr>"
        if orcamento.desconto
        else ""
    )

    validade = (
        f"Proposta válida até {data_curta(orcamento.validade_ate)}."
        if orcamento.validade_ate
        else "Proposta sem prazo de validade definido."
    )
    prazo = (
        f" Prazo de entrega: {escape(orcamento.prazo_entrega)}." if orcamento.prazo_entrega else ""
    )

    return f"""
    <html><body style="font-family:'Segoe UI'; color:#0d1522;">
    <table width='100%' cellspacing='0'>
      <tr>
        <td valign='top' style='font-size:9pt;'>{dados_loja}</td>
        <td valign='top' align='right' style='font-size:9pt;'>
          <span style='font-size:8pt; color:{CINZA};'><b>ORÇAMENTO</b></span><br>
          <span style='font-size:17pt;'><b>{orcamento.identificacao}</b></span><br>
          <span style='color:{CINZA};'>Emitido: {data_curta(orcamento.criado_em)}</span><br>
          <span style='color:{CINZA};'>Vale até: {data_curta(orcamento.validade_ate)}</span>
        </td>
      </tr>
    </table>
    <hr style='height:2px; background:#0d1522;'>

    <table width='100%' cellspacing='0' style='font-size:9.5pt;'>
      <tr>
        <td valign='top' width='50%'>
          <p style='margin:0 0 2px 0; font-size:8pt; color:{CINZA};'><b>CLIENTE</b></p>
          {dados_cliente}
        </td>
        <td valign='top' width='50%'>
          <p style='margin:0 0 2px 0; font-size:8pt; color:{CINZA};'><b>APARELHO</b></p>
          {detalhes_aparelho}
        </td>
      </tr>
    </table>
    <hr style='height:1px; background:#e2e6ec;'>

    {_linha("Observações", orcamento.observacao)}

    {blocos}
    <hr style='height:1px; background:#e2e6ec;'>

    <table width='100%' cellspacing='0'>
      <tr><td width='60%'></td><td>
        <table width='100%' cellspacing='0' style='font-size:9.5pt;'>
          {parciais}
          {desconto}
          <tr><td style='font-size:11pt;'><b>Total</b></td>
              <td align='right' style='font-size:11pt;'><b>{reais(orcamento.total)}</b></td></tr>
        </table>
      </td></tr>
    </table>

    <p style='margin:16px 0 0 0; font-size:8.5pt; color:{CINZA};'>
      {validade}{prazo}
      Os valores podem mudar caso, ao abrir o aparelho, apareça defeito não
      previsto nesta proposta — nesse caso um novo orçamento é apresentado
      antes de qualquer serviço.
    </p>

    <table width='100%' cellspacing='0' style='font-size:9pt; margin-top:26px;'>
      <tr>
        <td align='center' width='45%'>
          <hr style='height:1px; background:#0d1522;'>
          Aprovação do cliente<br>
          <span style='color:{CINZA};'>{escape(cliente.nome) if cliente else ""}</span>
        </td>
        <td width='10%'></td>
        <td align='center' width='45%'>
          <hr style='height:1px; background:#0d1522;'>
          Responsável pelo atendimento<br>
          <span style='color:{CINZA};'>{escape(orcamento.vendedor or loja.nome)}</span>
        </td>
      </tr>
    </table>
    </body></html>
    """


def _bloco_de_itens(orcamento: Orcamento, tipo: TipoItemOrcamento, titulo: str) -> str:
    itens = [i for i in orcamento.itens if i.tipo is tipo]
    if not itens:
        return ""

    linhas = "".join(
        f"<tr>"
        f"<td style='padding:3px 0;'>{escape(item.descricao)}</td>"
        f"<td align='right' style='padding:3px 0;'>{item.quantidade}</td>"
        f"<td align='right' style='padding:3px 0;'>{reais(item.valor_unitario)}</td>"
        f"<td align='right' style='padding:3px 0;'>{reais(item.subtotal)}</td>"
        f"</tr>"
        for item in itens
    )
    return f"""
    <p style='margin:12px 0 3px 0; font-size:8pt; color:{CINZA};'><b>{titulo}</b></p>
    <table width='100%' cellspacing='0' style='font-size:9pt;'>
      <tr style='color:{CINZA}; font-size:8pt;'>
        <td><b>DESCRIÇÃO</b></td>
        <td align='right' width='50'><b>QTD.</b></td>
        <td align='right' width='80'><b>UNITÁRIO</b></td>
        <td align='right' width='80'><b>TOTAL</b></td>
      </tr>
      {linhas}
    </table>
    """


def imprimir_orcamento(
    pai: QWidget, repo: Repositorio, orcamento: Orcamento, loja: ConfigLoja
) -> None:
    """Pré-visualização de onde sai o papel ou o PDF que vai para o cliente."""
    documento_impressao = QTextDocument()
    marca = preparar_logotipo(documento_impressao, repo.obter_logotipo())
    imprimir_documento(
        pai,
        documento_impressao,
        html_orcamento(repo, orcamento, loja, marca),
        f"{orcamento.identificacao} - {orcamento.cliente_nome or 'Consumidor'}",
    )


# ------------------------------------------------------------- contrato


def html_contrato(contrato: Contrato, loja: ConfigLoja, logotipo: str = "") -> str:
    """O contrato como ele foi gravado — nada é recomposto na impressão.

    O corpo já está resolvido no banco desde o dia em que foi gerado. Refazer
    a substituição aqui faria o papel mudar sozinho quando a loja corrigisse o
    modelo, e o cliente tem uma via do texto antigo na mão.
    """
    cabecalho = " · ".join(
        filter(
            None,
            [
                escape(documento(loja.documento)) if loja.documento else "",
                escape(loja.endereco) if loja.endereco else "",
                escape(telefone(loja.telefone)) if loja.telefone else "",
            ],
        )
    )

    assinatura = (
        f"Assinado em {data_curta(contrato.assinado_em)}"
        if contrato.assinado
        else "Este documento ainda não foi assinado."
    )

    # O texto vem de um campo de várias linhas: sem <pre> a impressão junta
    # tudo num parágrafo só e a tabela de parcelas perde o alinhamento.
    corpo = escape(contrato.corpo)

    return f"""
    <html><body style="font-family:'Segoe UI'; color:#0d1522;">
    <table width='100%' cellspacing='0'>
      <tr>
        <td valign='top' style='font-size:9pt;'>
          {logotipo}<b style='font-size:12pt;'>{escape(loja.nome)}</b><br>
          <span style='color:{CINZA};'>{cabecalho}</span>
        </td>
        <td valign='top' align='right' style='font-size:9pt;'>
          <span style='font-size:8pt; color:{CINZA};'>
            <b>{escape(contrato.tipo.rotulo.upper())}</b></span><br>
          <span style='font-size:15pt;'><b>{contrato.identificacao}</b></span><br>
          <span style='color:{CINZA};'>{data_curta(contrato.criado_em)}</span>
        </td>
      </tr>
    </table>
    <hr style='height:2px; background:#0d1522;'>

    <pre style="font-family:'Consolas','Courier New',monospace; font-size:9.5pt;
                white-space:pre-wrap; margin:14px 0 0 0;">{corpo}</pre>

    <p style='margin:18px 0 0 0; font-size:8pt; color:{CINZA};'>
      {contrato.identificacao} · {escape(loja.nome)} · {assinatura}
    </p>
    </body></html>
    """


def imprimir_contrato(
    pai: QWidget, repo: Repositorio, contrato: Contrato, loja: ConfigLoja
) -> None:
    """Duas vias saem da mesma pré-visualização: basta imprimir duas vezes."""
    documento_impressao = QTextDocument()
    marca = preparar_logotipo(documento_impressao, repo.obter_logotipo())
    imprimir_documento(
        pai,
        documento_impressao,
        html_contrato(contrato, loja, marca),
        f"{contrato.identificacao} - {contrato.cliente_nome or contrato.tipo.rotulo}",
    )


def imprimir_html(pai: QWidget, conteudo: str, titulo: str) -> None:
    """Pré-visualização de qualquer página montada em HTML — catálogo, listas."""
    imprimir_documento(pai, QTextDocument(), conteudo, titulo)


def imprimir_documento(
    pai: QWidget, documento_impressao: QTextDocument, conteudo: str, titulo: str
) -> None:
    """O mesmo, mas com um documento já preparado — o que traz o logotipo."""
    documento_impressao.setHtml(conteudo)

    impressora = QPrinter(QPrinter.PrinterMode.HighResolution)
    impressora.setDocName(titulo)

    dialogo = QPrintPreviewDialog(impressora, pai)
    dialogo.setWindowTitle(titulo)
    dialogo.resize(900, 780)
    dialogo.paintRequested.connect(documento_impressao.print_)
    dialogo.exec()


def imprimir_imagem(pai: QWidget, imagem: QImage, titulo: str) -> None:
    """Imprime uma folha desenhada — a de etiquetas, por exemplo.

    A imagem é encaixada na página inteira, mantendo a proporção: assim a
    folha A4 desenhada sai do mesmo tamanho no papel.
    """
    impressora = QPrinter(QPrinter.PrinterMode.HighResolution)
    impressora.setDocName(titulo)

    def desenhar(destino: QPrinter) -> None:
        pintor = QPainter(destino)
        area = destino.pageRect(QPrinter.Unit.DevicePixel)
        escala = min(area.width() / imagem.width(), area.height() / imagem.height())
        largura = imagem.width() * escala
        altura = imagem.height() * escala
        pintor.drawImage(
            QRectF(area.x(), area.y(), largura, altura),
            imagem,
            QRectF(0, 0, imagem.width(), imagem.height()),
        )
        pintor.end()

    dialogo = QPrintPreviewDialog(impressora, pai)
    dialogo.setWindowTitle(titulo)
    dialogo.resize(760, 900)
    dialogo.paintRequested.connect(desenhar)
    dialogo.exec()
