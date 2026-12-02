"""Fotos do aparelho na tela da ordem de serviço.

Três momentos convivem na mesma tela — entrada, orçamento e bancada — porque a
pergunta que aparece no balcão é sempre comparativa: "como chegou?", "por que
custa isso?", "o que foi feito?".
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import fotos as arquivo_de_fotos
from ..dominio import Foto, MomentoFoto
from ..formato import data_hora
from ..repositorio import Repositorio
from . import tema
from .widgets import Etiqueta, botao, combo, mensagem_vazia, rotulo

#: Tamanho da miniatura na grade. Cabe três por linha na coluna da ordem.
LADO_MINIATURA = 190

#: Nome do par fundo/tinta de cada momento; resolvido no tema em uso.
CORES_MOMENTO = {
    MomentoFoto.ENTRADA: ("MARCA_FUNDO", "MARCA"),
    MomentoFoto.ORCAMENTO: ("ALERTA_FUNDO", "ALERTA"),
    MomentoFoto.BANCADA: ("OK_FUNDO", "OK"),
}


class VisorDeFoto(QDialog):
    """Mostra a foto em tamanho grande, com a legenda e quem registrou."""

    def __init__(self, pai: QWidget | None, caminho: Path, foto: Foto) -> None:
        super().__init__(pai)
        self.setWindowTitle(f"Foto — {foto.momento.rotulo}")
        self.setModal(True)
        self.resize(900, 720)

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(14, 12, 14, 12)
        raiz.setSpacing(10)

        imagem = QPixmap(str(caminho))
        visor = rotulo("")
        visor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        visor.setStyleSheet(f"background: {tema.REALCE}; border-radius: 10px;")

        if imagem.isNull():
            visor.setText(
                "Esta imagem está guardada, mas o sistema não consegue exibi-la.\n"
                "Abra o arquivo pela pasta de fotos."
            )
            visor.setMinimumHeight(200)
        else:
            visor.setPixmap(
                imagem.scaled(
                    860,
                    600,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        raiz.addWidget(visor, 1)

        legenda = foto.descricao or "Sem descrição."
        raiz.addWidget(rotulo(legenda, quebra=True))

        assinatura = f"{foto.momento.rotulo} · {data_hora(foto.criado_em)}"
        if foto.por:
            assinatura += f" · {foto.por}"
        raiz.addWidget(rotulo(assinatura, "Fraco"))

        fechar = botao("Fechar", principal=True)
        fechar.clicked.connect(self.accept)
        rodape = QHBoxLayout()
        rodape.addStretch(1)
        rodape.addWidget(fechar)
        raiz.addLayout(rodape)


class CartaoFoto(QWidget):
    """Miniatura com legenda editável e ações."""

    abrir_pedido = Signal(int)
    remover_pedido = Signal(int)
    descricao_alterada = Signal(int, str)

    def __init__(self, foto: Foto, caminho: Path, somente_leitura: bool = False) -> None:
        super().__init__()
        self.foto = foto

        camada = QVBoxLayout(self)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(5)

        self.miniatura = rotulo("")
        self.miniatura.setFixedSize(LADO_MINIATURA, int(LADO_MINIATURA * 0.75))
        self.miniatura.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.miniatura.setCursor(Qt.CursorShape.PointingHandCursor)
        self.miniatura.setStyleSheet(
            f"background: {tema.REALCE}; border: 1px solid {tema.BORDA}; border-radius: 8px;"
        )

        imagem = QPixmap(str(caminho))
        if imagem.isNull():
            self.miniatura.setText("sem prévia")
            self.miniatura.setToolTip(f"Arquivo guardado em {caminho}")
        else:
            self.miniatura.setPixmap(
                imagem.scaled(
                    LADO_MINIATURA - 2,
                    int(LADO_MINIATURA * 0.75) - 2,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

        self.miniatura.mousePressEvent = lambda _evento: self.abrir_pedido.emit(self.foto.id)
        camada.addWidget(self.miniatura)

        linha = QHBoxLayout()
        linha.setSpacing(6)
        fundo, cor = tema.cores(*CORES_MOMENTO[foto.momento])
        linha.addWidget(Etiqueta(foto.momento.rotulo, fundo, cor))
        linha.addStretch(1)

        if not somente_leitura:
            apagar = botao("Remover", perigo=True)
            apagar.setFixedHeight(26)
            apagar.clicked.connect(lambda: self.remover_pedido.emit(self.foto.id))
            linha.addWidget(apagar)
        camada.addLayout(linha)

        self.descricao = QLineEdit(foto.descricao)
        # Sem isto o campo mostra o fim do texto, e a legenda parece truncada.
        self.descricao.setCursorPosition(0)
        self.descricao.setPlaceholderText("O que esta foto mostra")
        self.descricao.setReadOnly(somente_leitura)
        self.descricao.setFixedWidth(LADO_MINIATURA)
        # A legenda não cabe inteira na largura da miniatura; o balão mostra o resto.
        self.descricao.setToolTip(foto.descricao)
        self.descricao.textChanged.connect(self.descricao.setToolTip)
        self.descricao.editingFinished.connect(
            lambda: self.descricao_alterada.emit(self.foto.id, self.descricao.text())
        )
        camada.addWidget(self.descricao)

        assinatura = data_hora(foto.criado_em) + (f" · {foto.por}" if foto.por else "")
        marca = rotulo(assinatura, "Fraco")
        marca.setFixedWidth(LADO_MINIATURA)
        camada.addWidget(marca)


class PainelFotos(QWidget):
    """Grade de fotos da ordem, separadas por momento."""

    alterado = Signal()

    def __init__(
        self,
        repo: Repositorio,
        caminho_banco: Path,
        ordem_id: int,
        autor: str = "",
        somente_leitura: bool = False,
    ) -> None:
        super().__init__()
        self.repo = repo
        self.caminho_banco = Path(caminho_banco)
        self.ordem_id = ordem_id
        self.autor = autor
        self.somente_leitura = somente_leitura

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(10)

        topo = QHBoxLayout()
        topo.setSpacing(8)

        self.filtro = combo([("Todas as fotos", None)] + [(m.rotulo, m) for m in MomentoFoto])
        self.filtro.currentIndexChanged.connect(self.recarregar)
        topo.addWidget(self.filtro)
        topo.addStretch(1)

        if not somente_leitura:
            for momento in MomentoFoto:
                acao = botao(f"+ {momento.rotulo}")
                acao.setToolTip(momento.explicacao)
                acao.clicked.connect(lambda _=False, m=momento: self._adicionar(m))
                topo.addWidget(acao)

        raiz.addLayout(topo)

        # Em linha própria e com quebra: um rótulo longo ao lado dos botões
        # empurraria a coluna de valores da ordem para fora da tela.
        self.resumo = rotulo("", "Suave", quebra=True)
        raiz.addWidget(self.resumo)

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        raiz.addWidget(rolagem, 1)

        self.conteudo = QWidget()
        rolagem.setWidget(self.conteudo)
        self.grade = QGridLayout(self.conteudo)
        self.grade.setContentsMargins(0, 0, 6, 0)
        self.grade.setSpacing(14)
        self.grade.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        # Uma coluna cabe sempre; as demais dependem da largura disponível.
        rolagem.setMinimumWidth(LADO_MINIATURA + 30)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._colunas_atuais = 0

        self.recarregar()

    def _colunas(self) -> int:
        """Quantas miniaturas cabem lado a lado na largura de agora."""
        largura = max(self.conteudo.width(), LADO_MINIATURA)
        return max(1, (largura + self.grade.spacing()) // (LADO_MINIATURA + self.grade.spacing()))

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        if self._colunas_atuais and self._colunas() != self._colunas_atuais:
            self.recarregar()

    # ------------------------------------------------------------------ dados

    def recarregar(self) -> None:
        while self.grade.count():
            filho = self.grade.takeAt(0)
            widget = filho.widget()
            if widget is not None:
                # Tirar o pai primeiro: `deleteLater` sozinho deixaria o cartão
                # visível até o Qt processar a fila de exclusões.
                widget.setParent(None)
                widget.deleteLater()

        momento = self.filtro.currentData()
        lista = self.repo.listar_fotos(self.ordem_id, momento)

        if not lista:
            explicacao = (
                "Fotografe o aparelho na entrada, o que justifica o orçamento e o que a "
                "bancada encontrou."
                if not self.somente_leitura
                else "Nenhuma foto registrada neste serviço."
            )
            self.grade.addWidget(mensagem_vazia("Nenhuma foto", explicacao), 0, 0)
        else:
            colunas = self._colunas()
            for indice, foto in enumerate(lista):
                cartao = CartaoFoto(
                    foto,
                    arquivo_de_fotos.caminho_da_foto(self.caminho_banco, foto.arquivo),
                    self.somente_leitura,
                )
                cartao.abrir_pedido.connect(self._abrir)
                cartao.remover_pedido.connect(self._remover)
                cartao.descricao_alterada.connect(self._descrever)
                self.grade.addWidget(cartao, indice // colunas, indice % colunas)

        self._colunas_atuais = self._colunas()
        self._atualizar_resumo()

    def _atualizar_resumo(self) -> None:
        contagem = self.repo.contar_fotos(self.ordem_id)
        if not contagem["total"]:
            self.resumo.setText("")
            return

        partes = [
            f"{contagem[m.value]} de {m.rotulo.lower()}" for m in MomentoFoto if contagem[m.value]
        ]
        self.resumo.setText(f"{contagem['total']} foto(s) — " + ", ".join(partes))

    # ----------------------------------------------------------------- ações

    def _adicionar(self, momento: MomentoFoto) -> None:
        escolhidos, _ = QFileDialog.getOpenFileNames(
            self,
            f"Fotos — {momento.rotulo}",
            str(Path.home()),
            "Imagens (*.jpg *.jpeg *.png *.webp *.bmp *.heic);;Todos os arquivos (*)",
        )
        if not escolhidos:
            return

        guardadas = 0
        recusadas: list[str] = []

        for caminho in escolhidos:
            relativo = arquivo_de_fotos.guardar(self.caminho_banco, self.ordem_id, caminho)
            if relativo is None:
                recusadas.append(Path(caminho).name)
                continue

            self.repo.registrar_foto(
                Foto(
                    ordem_id=self.ordem_id,
                    momento=momento,
                    arquivo=relativo,
                    por=self.autor,
                )
            )
            guardadas += 1

        if recusadas:
            QMessageBox.warning(
                self,
                "Arquivos não aceitos",
                "Estes arquivos não são imagens que o sistema consiga ler:\n\n"
                + "\n".join(recusadas),
            )

        if guardadas:
            self.recarregar()
            self.alterado.emit()

    def _abrir(self, foto_id: int) -> None:
        foto = self.repo.obter_foto(foto_id)
        if foto is None:
            return
        VisorDeFoto(
            self, arquivo_de_fotos.caminho_da_foto(self.caminho_banco, foto.arquivo), foto
        ).exec()

    def _remover(self, foto_id: int) -> None:
        foto = self.repo.obter_foto(foto_id)
        if foto is None:
            return

        resposta = QMessageBox.question(
            self,
            "Remover foto",
            "Apagar esta foto definitivamente?\n\n"
            "O arquivo sai do computador e não há como recuperá-lo.",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        arquivo_de_fotos.apagar(self.caminho_banco, foto.arquivo)
        self.repo.remover_foto(foto_id)
        self.recarregar()
        self.alterado.emit()

    def _descrever(self, foto_id: int, texto: str) -> None:
        self.repo.descrever_foto(foto_id, texto)
        self.alterado.emit()
