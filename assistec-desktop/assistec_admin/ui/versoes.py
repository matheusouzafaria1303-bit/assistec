"""Versões publicadas e onde o sistema está instalado.

Duas listas que respondem às perguntas do dia a dia do suporte: "qual é a
versão atual?" e "esta loja está rodando em quantas máquinas, e em qual
versão?".

A instalação é registrada à mão, a partir do que a loja informa na tela de
Licença dela. Um cadastro automático exigiria que o sistema da loja falasse
com um servidor — e o AssisTec foi feito para funcionar sem internet.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import ClassVar

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from assistec import atualizacao as motor
from assistec.formato import data_curta
from assistec.ui import tema
from assistec.ui.dialogos import DialogoBase
from assistec.ui.widgets import (
    CabecalhoPagina,
    Cartao,
    Colunas,
    alinhar_pela_base,
    botao,
    campo_data,
    celula,
    celula_data,
    combo,
    data_do_campo,
    definir_data,
    mensagem_vazia,
    preenchendo,
    rotulo,
    tabela,
)

from .. import chaves
from ..dominio import Instalacao, Versao
from ..repositorio import Repositorio


class DialogoVersao(DialogoBase):
    def __init__(self, pai: QWidget | None, versao: Versao | None = None) -> None:
        super().__init__(pai, "Versão publicada", 560)
        self.versao = versao or Versao()

        self.numero = QLineEdit(self.versao.numero)
        self.publicada = campo_data()
        definir_data(self.publicada, self.versao.publicada_em)

        self.obrigatoria = QCheckBox("Atualização obrigatória")
        self.obrigatoria.setChecked(self.versao.obrigatoria)

        self.endereco = QLineEdit(self.versao.endereco)
        self.notas = QPlainTextEdit(self.versao.notas)
        self.notas.setFixedHeight(120)

        self.adicionar("Número", self.numero, 0, 0, dica="Como 1.2.0.")
        self.adicionar("Publicada em", self.publicada, 0, 1)
        self.adicionar(
            "Onde baixar",
            self.endereco,
            1,
            0,
            2,
            dica="Link ou pasta de rede de onde a loja pega o instalador.",
        )
        self.adicionar("O que mudou", self.notas, 2, 0, 2)
        self.grade.addWidget(self.obrigatoria, 3, 0, 1, 2)

    def validar(self) -> bool:
        if not self.numero.text().strip():
            return self.reclamar("A versão precisa de um número.")
        return True

    def salvar(self) -> None:
        self.versao.numero = self.numero.text()
        self.versao.publicada_em = data_do_campo(self.publicada) or date.today()
        self.versao.obrigatoria = self.obrigatoria.isChecked()
        self.versao.endereco = self.endereco.text()
        self.versao.notas = self.notas.toPlainText()


class DialogoInstalacao(DialogoBase):
    def __init__(self, pai: QWidget | None, repo: Repositorio) -> None:
        super().__init__(pai, "Registrar instalação", 560)
        self.repo = repo

        self.loja = combo([(c.rotulo, c.id) for c in repo.listar_clientes()])
        self.impressao = QLineEdit()
        self.descricao = QLineEdit()
        self.versao = QLineEdit()

        self.adicionar("Loja", self.loja, 0, 0, 2)
        self.adicionar(
            "Impressão da máquina",
            self.impressao,
            1,
            0,
            2,
            dica="A loja lê em Configurações → Licença, no sistema dela.",
        )
        self.adicionar("Como chamar", self.descricao, 2, 0, dica="Balcão, escritório…")
        self.adicionar("Versão", self.versao, 2, 1)

    def validar(self) -> bool:
        if self.loja.currentData() is None:
            return self.reclamar("Cadastre uma loja antes de registrar a instalação.")
        if not self.impressao.text().strip():
            return self.reclamar("Informe a impressão que aparece no sistema da loja.")
        return True

    def salvar(self) -> None:
        self.repo.registrar_instalacao(
            Instalacao(
                cliente_id=self.loja.currentData(),
                impressao=self.impressao.text().strip(),
                descricao=self.descricao.text(),
                versao=self.versao.text(),
            )
        )


class DialogoAviso(DialogoBase):
    """Monta o aviso assinado que as lojas consultam.

    O resumo do pacote é calculado aqui, do arquivo que vai ser publicado: é o
    que garante que a loja recusa um .zip trocado no caminho. Digitar o resumo
    à mão seria a forma mais fácil de anunciar um pacote e publicar outro.
    """

    ALVOS: ClassVar[list[tuple[str, str]]] = [
        ("Sistema da loja", "sistema"),
        ("Balcão", "balcao"),
        ("Administração", "admin"),
    ]

    def __init__(self, pai: QWidget | None, versao: Versao) -> None:
        super().__init__(pai, f"Aviso de atualização — {versao.numero}", 640)
        self.versao = versao
        self.texto_assinado = ""
        self.pacote: Path | None = None

        self.alvo = combo(self.ALVOS)

        self.arquivo = botao("Escolher o pacote .zip…")
        self.arquivo.clicked.connect(self._escolher_pacote)

        self.endereco = QLineEdit(versao.endereco)
        self.endereco.setPlaceholderText("https://… ou \\\\servidor\\pasta\\AssisTec.zip")

        self.obrigatoria = QCheckBox("Atualização obrigatória")
        self.obrigatoria.setChecked(versao.obrigatoria)

        self.resumo = rotulo("", "Fraco", quebra=True)

        self.adicionar("Programa", self.alvo, 0, 0)
        self.adicionar(
            "Pacote publicado",
            self.arquivo,
            0,
            1,
            dica="Usado só para calcular o resumo; o arquivo não é copiado.",
        )
        self.adicionar(
            "Onde a loja baixa",
            self.endereco,
            1,
            0,
            2,
            dica="O endereço final do .zip, como a loja vai alcançá-lo.",
        )
        self.grade.addWidget(self.obrigatoria, 2, 0, 1, 2)
        self.grade.addWidget(self.resumo, 3, 0, 1, 2)

        self.botoes.button(QDialogButtonBox.StandardButton.Save).setText("Gerar aviso")

    def _escolher_pacote(self) -> None:
        caminho, _ = QFileDialog.getOpenFileName(self, "Pacote da versão", "", "Pacote (*.zip)")
        if not caminho:
            return

        self.pacote = Path(caminho)
        self.arquivo.setText(self.pacote.name)
        try:
            resumo = motor.resumo_do_arquivo(self.pacote)
        except OSError as erro:
            QMessageBox.warning(self, "Não deu para ler o pacote", str(erro))
            self.pacote = None
            return

        tamanho = self.pacote.stat().st_size
        self.resumo.setText(f"{tamanho / 1_048_576:.1f} MB · SHA-256 {resumo[:16]}…")

    def validar(self) -> bool:
        if self.pacote is None:
            return self.reclamar(
                "Escolha o pacote .zip publicado. O resumo dele é o que faz a "
                "loja recusar um arquivo trocado no caminho."
            )
        if not self.endereco.text().strip():
            return self.reclamar("Informe o endereço de onde a loja vai baixar.")
        return True

    def salvar(self) -> None:
        manifesto = motor.Manifesto(
            versao=self.versao.numero,
            publicada_em=self.versao.publicada_em,
            pacote=self.endereco.text().strip(),
            sha256=motor.resumo_do_arquivo(self.pacote),
            tamanho=self.pacote.stat().st_size,
            obrigatoria=self.obrigatoria.isChecked(),
            notas=self.versao.notas,
            alvo=self.alvo.currentData(),
        )
        self.texto_assinado = motor.assinar(manifesto, chaves.carregar())


class PaginaVersoes(QWidget):
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        nova = botao("Publicar versão", principal=True)
        nova.clicked.connect(self.nova_versao)

        raiz.addWidget(
            CabecalhoPagina(
                "Versões e instalações",
                "O que já foi publicado e onde cada loja está rodando o sistema.",
                [nova],
            )
        )

        raiz.addWidget(Colunas([self._montar_versoes(), self._montar_instalacoes()]), 1)
        self.atualizar()

    def _montar_versoes(self) -> QWidget:
        cartao = Cartao("Versões publicadas")
        self.grade_versoes = tabela(
            ["Versão", "Publicada", "Obrigatória", "O que mudou"],
            estica=3,
            ordenar_por=(1, Qt.SortOrder.DescendingOrder),
        )
        self.grade_versoes.doubleClicked.connect(self.abrir_versao)
        cartao.adicionar(self.grade_versoes)

        self.vazio_versoes = mensagem_vazia(
            "Nenhuma versão registrada",
            "Anote cada versão publicada: é o que responde ao suporte depois.",
        )
        cartao.adicionar(self.vazio_versoes)

        linha = QHBoxLayout()
        linha.addStretch(1)
        apagar = botao("Apagar", perigo=True)
        apagar.clicked.connect(self.apagar_versao)
        linha.addWidget(apagar)
        editar = botao("Editar")
        editar.clicked.connect(self.abrir_versao)
        linha.addWidget(editar)
        aviso = botao("Gerar aviso…", principal=True)
        aviso.setToolTip("O texto assinado que as lojas consultam para atualizar.")
        aviso.clicked.connect(self.gerar_aviso)
        linha.addWidget(aviso)
        cartao.adicionar(alinhar_pela_base(linha))
        return cartao

    def _montar_instalacoes(self) -> QWidget:
        cartao = Cartao("Instalações conhecidas")
        self.grade_instalacoes = tabela(
            ["Loja", "Máquina", "Versão", "Impressão", "Vista em"],
            estica=0,
            ordenar_por=(4, Qt.SortOrder.DescendingOrder),
        )
        cartao.adicionar(self.grade_instalacoes)

        self.vazio_instalacoes = mensagem_vazia(
            "Nenhuma instalação registrada",
            "Registre quando a loja informar a impressão da máquina.",
        )
        cartao.adicionar(self.vazio_instalacoes)

        linha = QHBoxLayout()
        self.aviso = rotulo("", "Fraco")
        linha.addWidget(self.aviso, 1)

        apagar = botao("Apagar", perigo=True)
        apagar.clicked.connect(self.apagar_instalacao)
        linha.addWidget(apagar)

        registrar = botao("Registrar instalação", principal=True)
        registrar.clicked.connect(self.nova_instalacao)
        linha.addWidget(registrar)

        cartao.adicionar(alinhar_pela_base(linha))
        return cartao

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        versoes = self.repo.listar_versoes()
        with preenchendo(self.grade_versoes) as grade:
            grade.setRowCount(len(versoes))
            for linha, versao in enumerate(versoes):
                grade.setItem(linha, 0, celula(versao.numero, dado=versao.id, negrito=True))
                grade.setItem(linha, 1, celula_data(versao.publicada_em))
                grade.setItem(
                    linha,
                    2,
                    celula(
                        "sim" if versao.obrigatoria else "não",
                        cor=tema.ALERTA if versao.obrigatoria else tema.TINTA_FRACA,
                    ),
                )
                primeira = versao.notas.strip().splitlines()
                grade.setItem(linha, 3, celula(primeira[0] if primeira else "—"))

        self.grade_versoes.setVisible(bool(versoes))
        self.vazio_versoes.setVisible(not versoes)

        instalacoes = self.repo.listar_instalacoes()
        nomes = {c.id: c.rotulo for c in self.repo.listar_clientes()}

        with preenchendo(self.grade_instalacoes) as grade:
            grade.setRowCount(len(instalacoes))
            for linha, instalacao in enumerate(instalacoes):
                grade.setItem(
                    linha,
                    0,
                    celula(nomes.get(instalacao.cliente_id, "—"), dado=instalacao.id),
                )
                grade.setItem(linha, 1, celula(instalacao.descricao or "—"))
                grade.setItem(linha, 2, celula(instalacao.versao or "—"))
                grade.setItem(
                    linha,
                    3,
                    celula(instalacao.impressao[:12] + "…", dica=instalacao.impressao),
                )
                grade.setItem(
                    linha,
                    4,
                    celula_data(
                        instalacao.ultima_vez.date(),
                        texto=data_curta(instalacao.ultima_vez),
                    ),
                )

        self.grade_instalacoes.setVisible(bool(instalacoes))
        self.vazio_instalacoes.setVisible(not instalacoes)
        self.aviso.setText(f"{len(instalacoes)} máquina(s) em {len(nomes)} loja(s).")

    def _escolhido(self, grade) -> int | None:
        linha = grade.currentRow()
        if linha < 0:
            return None
        item = grade.item(linha, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    # --------------------------------------------------------------- ações

    def nova_versao(self) -> None:
        dialogo = DialogoVersao(self)
        if dialogo.exec() == DialogoVersao.DialogCode.Accepted:
            self.repo.salvar_versao(dialogo.versao)
            self.atualizar()
            self.dados_alterados.emit()

    def abrir_versao(self) -> None:
        alvo = self._escolhido(self.grade_versoes)
        if alvo is None:
            return
        atual = next((v for v in self.repo.listar_versoes() if v.id == alvo), None)
        if atual is None:
            return

        dialogo = DialogoVersao(self, atual)
        if dialogo.exec() == DialogoVersao.DialogCode.Accepted:
            self.repo.salvar_versao(dialogo.versao)
            self.atualizar()
            self.dados_alterados.emit()

    def apagar_versao(self) -> None:
        alvo = self._escolhido(self.grade_versoes)
        if alvo is None:
            return
        if QMessageBox.question(self, "Apagar versão", "Apagar este registro?") == (
            QMessageBox.StandardButton.Yes
        ):
            self.repo.apagar_versao(alvo)
            self.atualizar()
            self.dados_alterados.emit()

    def gerar_aviso(self) -> None:
        """Produz o aviso assinado da versão escolhida."""
        alvo = self._escolhido(self.grade_versoes)
        if alvo is None:
            QMessageBox.information(
                self, "Nenhuma versão", "Escolha a versão para a qual gerar o aviso."
            )
            return

        versao = next((v for v in self.repo.listar_versoes() if v.id == alvo), None)
        if versao is None:
            return

        dialogo = DialogoAviso(self, versao)
        if dialogo.exec() != DialogoAviso.DialogCode.Accepted:
            return

        QApplication.clipboard().setText(dialogo.texto_assinado)

        destino, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar o aviso de atualização",
            "atualizacao.txt",
            "Aviso do AssisTec (*.txt)",
        )
        if destino:
            try:
                Path(destino).write_text(dialogo.texto_assinado + "\n", encoding="utf-8")
            except OSError as erro:
                QMessageBox.warning(self, "Não deu para gravar", str(erro))
                return

        QMessageBox.information(
            self,
            "Aviso gerado",
            "O aviso foi copiado para a área de transferência"
            + (f" e salvo em {destino}" if destino else "")
            + ".\n\n"
            "Publique-o no endereço que as lojas têm configurado em "
            "Configurações → Atualizações. Enquanto o arquivo não for "
            "substituído, nenhuma loja vê a versão nova.",
        )

    def nova_instalacao(self) -> None:
        dialogo = DialogoInstalacao(self, self.repo)
        if dialogo.exec() == DialogoInstalacao.DialogCode.Accepted:
            self.atualizar()
            self.dados_alterados.emit()

    def apagar_instalacao(self) -> None:
        alvo = self._escolhido(self.grade_instalacoes)
        if alvo is None:
            return
        if QMessageBox.question(self, "Apagar instalação", "Apagar este registro?") == (
            QMessageBox.StandardButton.Yes
        ):
            self.repo.apagar_instalacao(alvo)
            self.atualizar()
            self.dados_alterados.emit()


__all__ = ["DialogoInstalacao", "DialogoVersao", "PaginaVersoes"]
