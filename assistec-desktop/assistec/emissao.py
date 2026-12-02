"""Emitir, acompanhar e cancelar a nota — juntando as três peças.

:mod:`assistec.nota` monta o documento, :mod:`assistec.focusnfe` conversa com a
API e o repositório guarda o resultado. Este módulo é o que costura os três, e
é por ele que a interface passa.

Duas regras moldam tudo aqui:

* **A autorização demora.** A nota nasce em ``processando_autorizacao`` e só
  depois vira ``autorizado`` ou ``erro_autorizacao``. Por isso emitir e
  consultar são operações separadas, e a tela mostra o estado em que está.
* **A referência é estável.** ``venda-12`` é sempre a nota da venda 12. Tentar
  de novo depois de uma queda de internet não emite duas notas — a Focus
  reconhece a referência e devolve o que já existe.
"""

from __future__ import annotations

from datetime import date, datetime

from . import focusnfe, nota
from .configuracao import ConfigFocus, ConfigLoja
from .dominio import NotaFiscal, OrdemServico, TipoNota, Venda
from .repositorio import Repositorio


class Emissor:
    """A porta de entrada da emissão, para a interface não falar com a API."""

    def __init__(
        self,
        repo: Repositorio,
        loja: ConfigLoja,
        credenciais: ConfigFocus,
        cliente: focusnfe.Cliente | None = None,
    ) -> None:
        self.repo = repo
        self.loja = loja
        self.credenciais = credenciais
        self.cliente = cliente or focusnfe.Cliente(
            focusnfe.Credenciais(credenciais.token, credenciais.producao)
        )

    @property
    def ambiente(self) -> str:
        return "producao" if self.credenciais.producao else "homologacao"

    @property
    def configurado(self) -> bool:
        return bool(self.credenciais.token.strip())

    # -------------------------------------------------------------- emitir

    def emitir_venda(self, venda: Venda) -> NotaFiscal:
        """A venda vira NF-e. O que a nota precisa já foi conferido antes."""
        referencia = nota.referencia_da_venda(venda)
        documento = nota.json_da_venda(self.repo, venda, self.loja)

        registro = self._registro(referencia, TipoNota.NFE, venda.total, venda_id=venda.id)
        resposta = self.cliente.emitir_nfe(referencia, documento)
        return self._guardar(registro, resposta)

    def emitir_ordem(self, ordem: OrdemServico) -> NotaFiscal:
        """A mão de obra da ordem vira NFS-e."""
        referencia = nota.referencia_da_ordem(ordem)
        documento = nota.json_da_ordem(self.repo, ordem, self.loja)

        registro = self._registro(referencia, TipoNota.NFSE, ordem.valor_servico, ordem_id=ordem.id)
        resposta = self.cliente.emitir_nfse(referencia, documento)
        return self._guardar(registro, resposta)

    # ----------------------------------------------------------- acompanhar

    def atualizar(self, registro: NotaFiscal) -> NotaFiscal:
        """Pergunta à Focus em que pé está — é o que tira do "processando"."""
        if registro.tipo is TipoNota.NFE:
            resposta = self.cliente.consultar_nfe(registro.referencia)
        else:
            resposta = self.cliente.consultar_nfse(registro.referencia)
        return self._guardar(registro, resposta)

    def atualizar_pendentes(self) -> list[NotaFiscal]:
        """Consulta tudo que ainda está processando.

        Chamado ao abrir a tela de notas: quem emitiu e fechou o sistema
        encontra o resultado esperando, sem precisar clicar em nada.
        """
        atualizadas = []
        for registro in self.repo.listar_notas(status=focusnfe.PROCESSANDO):
            try:
                atualizadas.append(self.atualizar(registro))
            except focusnfe.ErroDaFocus:
                # Internet fora não pode impedir a tela de abrir; a nota
                # continua pendente e será consultada na próxima vez.
                continue
        return atualizadas

    # ------------------------------------------------------------ cancelar

    def cancelar(self, registro: NotaFiscal, justificativa: str) -> NotaFiscal:
        if registro.tipo is TipoNota.NFE:
            resposta = self.cliente.cancelar_nfe(registro.referencia, justificativa)
        else:
            resposta = self.cliente.cancelar_nfse(registro.referencia, justificativa)

        atualizada = self._guardar(registro, resposta)
        if atualizada.cancelada or resposta.get("status") == focusnfe.CANCELADO:
            atualizada.status = focusnfe.CANCELADO
            atualizada.cancelada_em = date.today()
            self.repo.salvar_nota(atualizada)
        return atualizada

    # -------------------------------------------------------------- apoio

    def _registro(
        self,
        referencia: str,
        tipo: TipoNota,
        valor: int,
        venda_id: int | None = None,
        ordem_id: int | None = None,
    ) -> NotaFiscal:
        """Reaproveita o registro anterior desta referência, se houver."""
        existente = self.repo.nota_por_referencia(referencia)
        if existente is not None:
            existente.valor = valor
            return existente

        return NotaFiscal(
            referencia=referencia,
            tipo=tipo,
            venda_id=venda_id,
            ordem_id=ordem_id,
            valor=valor,
            ambiente=self.ambiente,
        )

    def _guardar(self, registro: NotaFiscal, resposta: dict) -> NotaFiscal:
        """Traz a resposta da Focus para o registro e grava.

        Campo que não veio na resposta fica como estava: a consulta simples
        devolve menos coisas que a emissão, e apagar o número da nota porque
        ele não veio desta vez seria perder o que já se sabia.
        """
        registro.status = resposta.get("status", registro.status)
        registro.mensagem = str(
            resposta.get("mensagem_sefaz")
            or resposta.get("mensagem")
            or resposta.get("erros")
            or registro.mensagem
        )
        registro.numero = str(resposta.get("numero") or registro.numero)
        registro.serie = str(resposta.get("serie") or registro.serie)
        registro.chave = str(resposta.get("chave_nfe") or resposta.get("chave") or registro.chave)
        registro.caminho_xml = str(
            resposta.get("caminho_xml_nota_fiscal")
            or resposta.get("caminho_xml")
            or registro.caminho_xml
        )
        registro.caminho_pdf = str(
            resposta.get("caminho_danfe") or resposta.get("caminho_pdf") or registro.caminho_pdf
        )
        registro.atualizada_em = datetime.now()

        self.repo.salvar_nota(registro)
        return registro

    # ------------------------------------------------------- conferência

    def pendencias_da_venda(self, venda: Venda) -> list[str]:
        return nota.pendencias_da_venda(self.repo, venda, self.loja)

    def pendencias_da_ordem(self, ordem: OrdemServico) -> list[str]:
        return nota.pendencias_da_ordem(self.repo, ordem, self.loja)


def endereco_do_arquivo(caminho: str, credenciais: ConfigFocus) -> str:
    """O endereço completo do XML ou do DANFE.

    A Focus devolve só o caminho; o servidor é o mesmo da emissão, e precisa
    ser o certo — baixar o DANFE de produção pelo endereço de homologação dá
    página em branco.
    """
    if not caminho:
        return ""
    if caminho.startswith("http"):
        return caminho

    base = focusnfe.BASE_PRODUCAO if credenciais.producao else focusnfe.BASE_HOMOLOGACAO
    return f"{base}{caminho}"


__all__ = ["Emissor", "endereco_do_arquivo"]
