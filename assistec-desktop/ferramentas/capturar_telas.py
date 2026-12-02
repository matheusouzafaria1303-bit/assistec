"""Renderiza as telas do sistema em imagens, para conferência visual.

Usa um banco temporário com os dados de demonstração e desenha as janelas sem
colocá-las na tela, então nada pisca no monitor de quem executa:

    python ferramentas/capturar_telas.py [pasta_de_saida]
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from assistec import banco, configuracao, demonstracao
from assistec.configuracao import ConfigLoja
from assistec.repositorio import Repositorio
from assistec.ui import idioma, tema
from assistec.ui.editor_os import EditorOS
from assistec.ui.janela import TELAS, JanelaPrincipal
from assistec.ui.nova_os import DialogoNovaOS


def preparar(widget: QWidget, largura: int, altura: int) -> None:
    """Mostra o widget sem levá-lo ao monitor, só para o Qt calcular o layout."""
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    widget.resize(largura, altura)
    widget.show()
    QApplication.processEvents()


def capturar(widget: QWidget, destino: Path, nome: str) -> None:
    QApplication.processEvents()
    widget.grab().save(str(destino / f"{nome}.png"))
    print(f"  {nome}.png")


def fotos_de_exemplo(repo: Repositorio, caminho_banco: Path, ordem_id: int) -> None:
    """Desenha fotos fictícias do aparelho, só para a captura ter conteúdo."""
    from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter

    from assistec import fotos as arquivo_de_fotos
    from assistec.dominio import Foto, MomentoFoto

    exemplos = [
        (MomentoFoto.ENTRADA, "#334155", "Tela trincada no canto superior"),
        (MomentoFoto.ENTRADA, "#1f2937", "Traseira e etiqueta do IMEI"),
        (MomentoFoto.ORCAMENTO, "#7c4a03", "Peça a substituir — tela original"),
        (MomentoFoto.BANCADA, "#134e3a", "Placa aberta, conector limpo"),
    ]

    for momento, cor, descricao in exemplos:
        imagem = QImage(1200, 900, QImage.Format.Format_RGB32)
        gradiente = QLinearGradient(0, 0, 1200, 900)
        gradiente.setColorAt(0.0, QColor(cor))
        gradiente.setColorAt(1.0, QColor(cor).darker(180))

        pintor = QPainter(imagem)
        pintor.fillRect(imagem.rect(), gradiente)
        pintor.setPen(QColor("#e5edf5"))
        pintor.setFont(QFont("Segoe UI", 44))
        pintor.drawText(imagem.rect(), Qt.AlignmentFlag.AlignCenter, momento.rotulo)
        pintor.end()

        arquivo = caminho_banco.parent / f"exemplo-{momento.value}-{descricao[:6]}.jpg"
        imagem.save(str(arquivo), "JPEG", 92)

        relativo = arquivo_de_fotos.guardar(caminho_banco, ordem_id, arquivo)
        arquivo.unlink(missing_ok=True)
        repo.registrar_foto(
            Foto(
                ordem_id=ordem_id,
                momento=momento,
                arquivo=relativo,
                descricao=descricao,
                por="Rafael",
            )
        )


def main() -> int:
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else "capturas")
    destino.mkdir(parents=True, exist_ok=True)

    aplicativo = QApplication(sys.argv)
    idioma.aplicar(aplicativo)
    tema.aplicar(aplicativo)

    caminho = destino / "temporario.db"
    caminho.unlink(missing_ok=True)

    conexao = banco.conectar(caminho)
    repo = Repositorio(conexao)
    demonstracao.carregar(repo)
    configuracao.salvar(
        repo,
        ConfigLoja(
            nome="TecnoFix Assistência",
            documento="12345678000199",
            telefone="1133224455",
            endereco="Rua das Oficinas, 45 — Centro, São Paulo",
        ),
    )

    janela = JanelaPrincipal(repo, caminho)
    preparar(janela, 1280, 820)

    print("Telas:")
    for chave, _ in TELAS:
        janela.ir_para(chave)
        aplicativo.processEvents()
        capturar(janela, destino, chave)

    # A ordem 2 tem peças, pagamento e saldo em aberto — a mais completa.
    # A ficha de quem tem comissão dos dois lados.
    janela.ir_para("equipe")
    aplicativo.processEvents()
    rafael = repo.pessoa_por_nome("Rafael")
    from assistec.ui.widgets import selecionar_por_dado

    selecionar_por_dado(janela.equipe.grade, rafael.id)
    janela.equipe._periodo_tudo()
    aplicativo.processEvents()
    capturar(janela, destino, "equipe")

    janela.equipe.abas.setCurrentIndex(1)
    aplicativo.processEvents()
    capturar(janela, destino, "equipe_bancada")

    # A avaliação preenchida: a tela vazia não mostraria a conta.
    janela.ir_para("ferramenta_avaliacao")
    aplicativo.processEvents()
    ferramentas = janela.ferramentas
    ferramentas.modelo.setText("iPhone 13 128GB")
    ferramentas.imei_avaliado.setText("356938035643809")
    ferramentas.preco_do_novo.setValue(3500.0)
    ferramentas.saude.setValue(86)
    from assistec.avaliacao import Criterio, Estado

    ferramentas.criterios[Criterio.TELA].setCurrentIndex(list(Estado).index(Estado.LEVE))
    ferramentas.criterios[Criterio.CARCACA].setCurrentIndex(list(Estado).index(Estado.LEVE))
    ferramentas.tem_caixa.setChecked(True)
    aplicativo.processEvents()
    capturar(janela, destino, "ferramentas")

    janela.ir_para("ferramenta_taxa")
    ferramentas.valor_da_venda.setValue(1500.0)
    aplicativo.processEvents()
    capturar(janela, destino, "taxa_de_cartao")

    # Um carrinho montado: o balcão vazio não mostraria nada.
    janela.ir_para("pdv")
    aplicativo.processEvents()
    for codigo in ("7891234500011", "7891234500042", "SRV-PEL"):
        janela.pdv.busca.setText(codigo)
        janela.pdv.busca.returnPressed.emit()
        aplicativo.processEvents()
    capturar(janela, destino, "pdv")

    # As abas internas também merecem uma imagem.
    janela.ir_para("relatorios")
    aplicativo.processEvents()
    janela.relatorios.abas.setCurrentIndex(1)
    capturar(janela, destino, "relatorios_vendedor")

    janela.ir_para("estoque")
    aplicativo.processEvents()
    janela.estoque.abas.setCurrentIndex(1)
    capturar(janela, destino, "estoque_imei")

    janela.ir_para("financeiro")
    aplicativo.processEvents()
    janela.financeiro.abas.setCurrentIndex(1)
    capturar(janela, destino, "contas_a_pagar")

    ordem = next(o for o in repo.listar_ordens() if o.numero == 2)
    fotos_de_exemplo(repo, caminho, ordem.id)

    # Sem pai: uma janela-pai desenhada fora da tela deixaria o fundo preto na
    # captura — na execução normal o diálogo é filho da janela principal.
    editor = EditorOS(None, repo, ordem.id, janela.loja, caminho)
    preparar(editor, 1120, 760)
    capturar(editor, destino, "ordem")

    editor.abas.setCurrentIndex(3)
    capturar(editor, destino, "fotos")

    dialogo = DialogoNovaOS(None, repo, janela.loja)
    preparar(dialogo, 940, 680)
    capturar(dialogo, destino, "nova_os")

    # Ficha impressa, renderizada como imagem para conferir o layout do papel.
    from PySide6.QtCore import QSizeF
    from PySide6.QtGui import QImage, QPainter, QTextDocument

    from assistec.ui.impressao import html_ordem

    documento = QTextDocument()
    documento.setHtml(html_ordem(repo, repo.obter_ordem(ordem.id), janela.loja))
    documento.setPageSize(QSizeF(794, 1123))  # A4 a 96 dpi

    imagem = QImage(794, 1123, QImage.Format.Format_RGB32)
    imagem.fill(0xFFFFFFFF)
    pintor = QPainter(imagem)
    documento.drawContents(pintor)
    pintor.end()
    imagem.save(str(destino / "ficha_impressa.png"))
    print("  ficha_impressa.png")

    # A folha do orçamento, com produtos e serviços em blocos separados.
    from assistec.ui.dialogos_orcamento import DialogoOrcamento
    from assistec.ui.impressao import html_orcamento

    misto = next(o for o in repo.listar_orcamentos() if o.composicao == "Misto")
    documento = QTextDocument()
    documento.setHtml(html_orcamento(repo, repo.obter_orcamento(misto.id), janela.loja))
    documento.setPageSize(QSizeF(794, 1123))

    imagem = QImage(794, 1123, QImage.Format.Format_RGB32)
    imagem.fill(0xFFFFFFFF)
    pintor = QPainter(imagem)
    documento.drawContents(pintor)
    pintor.end()
    imagem.save(str(destino / "orcamento_impresso.png"))
    print("  orcamento_impresso.png")

    dialogo = DialogoOrcamento(None, repo, repo.obter_orcamento(misto.id))
    preparar(dialogo, 760, 700)
    capturar(dialogo, destino, "orcamento_novo")

    # Os modelos de contrato e a folha que o cliente assina.
    from assistec.dominio import TipoContrato
    from assistec.ui.dialogos_contrato import DialogoModeloContrato
    from assistec.ui.impressao import html_contrato

    janela.ir_para("contratos")
    aplicativo.processEvents()
    janela.contratos.abas.setCurrentIndex(1)
    aplicativo.processEvents()
    capturar(janela, destino, "contratos_modelos")
    janela.contratos.abas.setCurrentIndex(0)

    parcelada = next(c for c in repo.listar_contratos() if c.tipo is TipoContrato.VENDA_PARCELADA)
    documento = QTextDocument()
    documento.setHtml(html_contrato(repo.obter_contrato(parcelada.id), janela.loja))
    documento.setPageSize(QSizeF(794, 1123))

    imagem = QImage(794, 1123, QImage.Format.Format_RGB32)
    imagem.fill(0xFFFFFFFF)
    pintor = QPainter(imagem)
    documento.drawContents(pintor)
    pintor.end()
    imagem.save(str(destino / "contrato_impresso.png"))
    print("  contrato_impresso.png")

    modelo = repo.modelo_padrao(TipoContrato.GARANTIA)
    dialogo = DialogoModeloContrato(None, repo, modelo)
    preparar(dialogo, 760, 760)
    capturar(dialogo, destino, "contrato_modelo")

    # As notas fiscais, com uma autorizada e uma recusada para a tela falar.
    from assistec.dominio import NotaFiscal, StatusVenda, TipoNota

    vendas_feitas = [v for v in repo.listar_vendas() if v.status is StatusVenda.CONCLUIDA]
    if vendas_feitas:
        repo.salvar_nota(
            NotaFiscal(
                referencia=f"venda-{vendas_feitas[0].id}",
                tipo=TipoNota.NFE,
                venda_id=vendas_feitas[0].id,
                status="autorizado",
                numero="1042",
                serie="1",
                chave="35260812345678000199550010000010421000010426",
                mensagem="Autorizado o uso da NF-e",
                caminho_xml="/arquivos/nota.xml",
                caminho_pdf="/arquivos/danfe.pdf",
                ambiente="producao",
                valor=vendas_feitas[0].total,
            )
        )
    if len(vendas_feitas) > 1:
        repo.salvar_nota(
            NotaFiscal(
                referencia=f"venda-{vendas_feitas[1].id}",
                tipo=TipoNota.NFE,
                venda_id=vendas_feitas[1].id,
                status="erro_autorizacao",
                mensagem="Rejeicao: NCM nao informado para o item 1",
                ambiente="producao",
                valor=vendas_feitas[1].total,
            )
        )

    janela.ir_para("notas")
    janela.notas._periodo_tudo()
    aplicativo.processEvents()
    capturar(janela, destino, "notas")

    # O executável do caixa: as duas telas que o balcão usa.
    from assistec.ui.balcao import JanelaBalcao

    caixa = JanelaBalcao(repo, Path(r"\\ESCRITORIO\AssisTec\assistec.db"))
    preparar(caixa, 1180, 760)
    capturar(caixa, destino, "balcao_exe")

    # Uma venda já recebida: o carrinho aberto sairia sem as formas de pagamento.
    from assistec.dominio import StatusVenda
    from assistec.ui.impressao import LARGURA_CUPOM, html_cupom

    venda = repo.listar_vendas(status=StatusVenda.CONCLUIDA)[0]
    cupom = QTextDocument()
    cupom.setHtml(html_cupom(repo, venda.id, janela.loja))
    cupom.setTextWidth(LARGURA_CUPOM)

    altura = int(cupom.size().height()) + 20
    folha = QImage(LARGURA_CUPOM + 20, altura, QImage.Format.Format_RGB32)
    folha.fill(0xFFFFFFFF)
    pintor = QPainter(folha)
    pintor.translate(10, 10)
    cupom.drawContents(pintor)
    pintor.end()
    folha.save(str(destino / "cupom.png"))
    print("  cupom.png")

    # A folha de etiquetas, reduzida para caber na página do README.
    from assistec.ui.etiquetas import folha_de_etiquetas

    etiquetaveis = [p for p in repo.listar_produtos() if p.codigo_barras][:5]
    if etiquetaveis:
        etiquetas = folha_de_etiquetas(etiquetaveis)
        etiquetas.scaledToWidth(794, Qt.TransformationMode.SmoothTransformation).save(
            str(destino / "etiquetas.png")
        )
        print("  etiquetas.png")

    conexao.close()
    caminho.unlink(missing_ok=True)
    shutil.rmtree(destino / "fotos", ignore_errors=True)
    for extra in ("temporario.db-wal", "temporario.db-shm"):
        (destino / extra).unlink(missing_ok=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
