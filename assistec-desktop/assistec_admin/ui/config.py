"""Configurações do sistema de administração.

Duas coisas moram aqui e não podem ser perdidas: a **chave que assina as
licenças** e o **token da conta na Focus**. A tela insiste na cópia da chave
porque ela é o único item do sistema que não pode ser refeito.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from assistec.focusnfe import ErroDaFocus
from assistec.ui import tema
from assistec.ui.widgets import (
    CabecalhoPagina,
    Cartao,
    Colunas,
    alinhar_pela_base,
    botao,
    campo_com_rotulo,
    rotulo,
)

from .. import chaves, focus
from ..banco import caminho_padrao
from ..repositorio import Repositorio
from .focus import CHAVE_TOKEN


class PaginaConfiguracoes(QWidget):
    dados_alterados = Signal()

    def __init__(self, repo: Repositorio) -> None:
        super().__init__()
        self.repo = repo

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(22, 20, 22, 18)
        raiz.setSpacing(14)

        raiz.addWidget(
            CabecalhoPagina(
                "Configurações",
                "A chave que assina as licenças, o acesso à Focus e a cópia de segurança.",
            )
        )

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        raiz.addWidget(rolagem, 1)

        conteudo = QWidget()
        rolagem.setWidget(conteudo)

        camada = QHBoxLayout(conteudo)
        camada.setContentsMargins(0, 0, 6, 0)
        camada.setSpacing(0)
        camada.addWidget(Colunas([self._montar_chave(), self._montar_direita()]))

        self.atualizar()

    # ------------------------------------------------------------ montagem

    def _montar_chave(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        cartao = Cartao("Chave do emissor")
        cartao.adicionar(rotulo(chaves.AVISO, "Suave", quebra=True))

        self.publica = QLineEdit()
        self.publica.setReadOnly(True)
        cartao.adicionar(
            campo_com_rotulo(
                "Chave pública",
                self.publica,
                "É esta que vai embutida no sistema entregue às lojas.",
            )
        )

        self.onde = rotulo("", "Fraco", quebra=True)
        cartao.adicionar(self.onde)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        importar = botao("Trocar por uma cópia…", perigo=True)
        importar.clicked.connect(self.importar_chave)
        acoes.addWidget(importar)

        copiar = botao("Copiar chave pública")
        copiar.clicked.connect(self.copiar_publica)
        acoes.addWidget(copiar)

        exportar = botao("Salvar cópia da chave…", principal=True)
        exportar.clicked.connect(self.exportar_chave)
        acoes.addWidget(exportar)

        cartao.adicionar(alinhar_pela_base(acoes))
        camada.addWidget(cartao)

        publicacao = Cartao("Como publicar para as lojas")
        publicacao.adicionar(
            rotulo(
                "A chave pública acima precisa estar dentro do executável que a loja "
                "instala. Ela fica em assistec/licenca.py, na constante "
                "CHAVE_PUBLICA — cole ali antes de gerar o executável.\n\n"
                "Trocar a chave depois invalida todas as licenças já entregues: os "
                "sistemas instalados só conferem contra a chave com que foram "
                "publicados.",
                "Suave",
                quebra=True,
            )
        )
        camada.addWidget(publicacao)
        camada.addStretch(1)

        return caixa

    def _montar_direita(self) -> QWidget:
        caixa = QWidget()
        camada = QVBoxLayout(caixa)
        camada.setContentsMargins(0, 0, 0, 0)
        camada.setSpacing(12)

        # ------------------------------------------------------------ Focus
        cartao = Cartao("Focus NFe")
        cartao.adicionar(
            rotulo(
                "O token da sua conta na Focus — o do painel, não o de uma empresa. "
                "É com ele que este sistema cadastra as lojas e recebe os tokens "
                "de emissão de cada uma.",
                "Suave",
                quebra=True,
            )
        )

        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        cartao.adicionar(campo_com_rotulo("Token da conta", self.token))

        self.aviso_focus = rotulo("", "Suave", quebra=True)
        cartao.adicionar(self.aviso_focus)

        acoes = QHBoxLayout()
        acoes.addStretch(1)

        self.mostrar = botao("Mostrar")
        self.mostrar.setCheckable(True)
        self.mostrar.clicked.connect(self._alternar_token)
        acoes.addWidget(self.mostrar)

        conferir = botao("Conferir na Focus")
        conferir.clicked.connect(self.conferir_focus)
        acoes.addWidget(conferir)

        salvar = botao("Salvar", principal=True)
        salvar.clicked.connect(self.salvar_token)
        acoes.addWidget(salvar)

        cartao.adicionar(alinhar_pela_base(acoes))
        camada.addWidget(cartao)

        # ------------------------------------------------------------ cópia
        copia = Cartao("Cópia de segurança")
        copia.adicionar(
            rotulo(
                "O banco guarda as lojas, os contratos, as cobranças e o histórico "
                "de licenças. Guarde uma cópia fora deste computador — junto com a "
                "cópia da chave, que é o que permite voltar a emitir.",
                "Suave",
                quebra=True,
            )
        )

        self.caminho_banco = rotulo("", "Fraco", quebra=True)
        copia.adicionar(self.caminho_banco)

        linha = QHBoxLayout()
        linha.addStretch(1)

        abrir = botao("Abrir pasta")
        abrir.clicked.connect(self.abrir_pasta)
        linha.addWidget(abrir)

        salvar_copia = botao("Salvar cópia…", principal=True)
        salvar_copia.clicked.connect(self.salvar_copia)
        linha.addWidget(salvar_copia)

        copia.adicionar(alinhar_pela_base(linha))
        camada.addWidget(copia)
        camada.addStretch(1)

        return caixa

    # ------------------------------------------------------------- leitura

    def atualizar(self) -> None:
        try:
            self.publica.setText(chaves.publica())
            self.onde.setText(f"A chave privada fica em {chaves.caminho()}")
        except chaves.ErroDaChave as erro:
            self.publica.setText("")
            self.onde.setText(str(erro))

        self.token.setText(self.repo.ler_config(CHAVE_TOKEN, ""))
        self.caminho_banco.setText(f"Banco em {caminho_padrao()}")
        self._acertar_aviso_focus()

    def _acertar_aviso_focus(self) -> None:
        if self.repo.ler_config(CHAVE_TOKEN, "").strip():
            self.aviso_focus.setText("Token guardado. Use “Conferir” para testar.")
            self.aviso_focus.setStyleSheet(f"color: {tema.TINTA_SUAVE};")
        else:
            self.aviso_focus.setText(
                "Sem o token, a tela de nota fiscal não cadastra empresa nenhuma."
            )
            self.aviso_focus.setStyleSheet(f"color: {tema.ALERTA};")

    # --------------------------------------------------------------- ações

    def _alternar_token(self) -> None:
        modo = (
            QLineEdit.EchoMode.Normal if self.mostrar.isChecked() else QLineEdit.EchoMode.Password
        )
        self.token.setEchoMode(modo)
        self.mostrar.setText("Esconder" if self.mostrar.isChecked() else "Mostrar")

    def salvar_token(self) -> None:
        self.repo.gravar_config(CHAVE_TOKEN, self.token.text().strip())
        self._acertar_aviso_focus()
        self.dados_alterados.emit()

    def conferir_focus(self) -> None:
        token = self.token.text().strip()
        if not token:
            QMessageBox.information(self, "Falta o token", "Informe o token da conta.")
            return

        try:
            empresas = focus.Empresas(token).listar()
        except ErroDaFocus as erro:
            QMessageBox.warning(self, "A Focus recusou", str(erro))
            return

        QMessageBox.information(
            self,
            "Token aceito",
            f"A Focus respondeu. Sua conta tem {len(empresas)} empresa(s) cadastrada(s).",
        )

    def copiar_publica(self) -> None:
        texto = self.publica.text().strip()
        if texto:
            QApplication.clipboard().setText(texto)
            self.onde.setText("Chave pública copiada. Cole em assistec/licenca.py.")

    def exportar_chave(self) -> None:
        sugestao = f"assistec-emissor-{date.today().isoformat()}.chave"
        destino, _ = QFileDialog.getSaveFileName(
            self, "Salvar cópia da chave", sugestao, "Chave (*.chave)"
        )
        if not destino:
            return

        try:
            chaves.exportar(Path(destino))
        except chaves.ErroDaChave as erro:
            QMessageBox.warning(self, "Não deu para salvar", str(erro))
            return

        QMessageBox.information(
            self,
            "Cópia salva",
            f"A chave foi copiada para {destino}.\n\n"
            "Guarde-a fora deste computador. Quem tem este arquivo pode emitir "
            "licenças em seu nome.",
        )

    def importar_chave(self) -> None:
        resposta = QMessageBox.question(
            self,
            "Trocar a chave",
            "Trocar a chave do emissor invalida **todas** as licenças já emitidas: "
            "os sistemas instalados nas lojas conferem contra a chave com que "
            "foram publicados.\n\n"
            "Só faça isto para recolocar a chave original numa máquina nova.\n\n"
            "Continuar?",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        origem, _ = QFileDialog.getOpenFileName(
            self, "Chave do emissor", "", "Chave (*.chave);;Todos os arquivos (*)"
        )
        if not origem:
            return

        try:
            chaves.importar(Path(origem))
        except chaves.ErroDaChave as erro:
            QMessageBox.warning(self, "Não deu para importar", str(erro))
            return

        self.atualizar()
        QMessageBox.information(
            self, "Chave trocada", "A chave em uso agora é a do arquivo importado."
        )

    def abrir_pasta(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho_padrao().parent)))

    def salvar_copia(self) -> None:
        origem = caminho_padrao()
        if not origem.is_file():
            QMessageBox.information(
                self, "Nada a copiar", "O banco ainda não foi criado neste computador."
            )
            return

        sugestao = f"assistec-admin-{date.today().isoformat()}.db"
        destino, _ = QFileDialog.getSaveFileName(
            self, "Salvar cópia do banco", sugestao, "Banco de dados (*.db)"
        )
        if not destino:
            return

        try:
            # O SQLite grava em páginas; copiar com o programa aberto pode
            # pegar o arquivo no meio de uma escrita. O checkpoint fecha o
            # que estiver pendente antes da cópia.
            self.repo.conexao.commit()
            shutil.copy2(origem, destino)
        except OSError as erro:
            QMessageBox.warning(self, "Não deu para copiar", str(erro))
            return

        QMessageBox.information(self, "Cópia salva", f"O banco foi copiado para {destino}.")


__all__ = ["PaginaConfiguracoes"]
