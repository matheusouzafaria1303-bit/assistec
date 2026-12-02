"""Conversa com a Focus NFe — quem realmente emite a nota.

O AssisTec monta os dados e a Focus faz o resto: assina com o certificado
digital, fala com a SEFAZ do estado ou com a prefeitura, e devolve o XML e o
DANFE. É por isso que o sistema continua sem precisar de certificado instalado
no computador da loja.

Duas coisas moldam este módulo:

* **A autorização é assíncrona.** O envio é aceito e o processamento segue; a
  nota fica em ``processando_autorizacao`` até virar ``autorizado`` ou
  ``erro_autorizacao``. Quem chama precisa consultar depois — não existe
  "emitiu, pronto".
* **A referência é nossa.** Cada nota vai com um ``ref`` escolhido pelo
  sistema, e é por ele que se consulta e se cancela. Reenviar o mesmo ``ref``
  não duplica a nota, o que torna seguro tentar de novo depois de uma queda de
  internet.

Feito com a biblioteca padrão de propósito: o sistema é offline por natureza e
não vale acrescentar dependência para três chamadas HTTP.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from base64 import b64encode
from dataclasses import dataclass

#: As duas bases da API. Homologação existe para testar sem emitir nota de
#: verdade — e é onde toda loja deve começar.
BASE_HOMOLOGACAO = "https://homologacao.focusnfe.com.br"
BASE_PRODUCAO = "https://api.focusnfe.com.br"

#: Prefixo de todas as rotas REST.
VERSAO = "v2"

#: Segundos de espera por resposta. A emissão devolve rápido porque o
#: processamento continua do outro lado.
ESPERA = 30

# ------------------------------------------------------------------ estados

#: Ainda na fila da SEFAZ ou da prefeitura.
PROCESSANDO = "processando_autorizacao"
AUTORIZADO = "autorizado"
ERRO = "erro_autorizacao"
CANCELADO = "cancelado"

#: O que cada estado quer dizer, em português de balcão.
ROTULO_DO_ESTADO: dict[str, str] = {
    PROCESSANDO: "Processando",
    AUTORIZADO: "Autorizada",
    ERRO: "Recusada",
    CANCELADO: "Cancelada",
    "": "Não enviada",
}


class ErroDaFocus(Exception):
    """Falha na emissão, com o que a Focus ou a SEFAZ respondeu.

    Guarda o texto original porque é ele que diz o que consertar — "NCM
    inválido", "certificado vencido" — e é isso que precisa chegar à tela.
    """

    def __init__(self, mensagem: str, codigo: str = "", resposta: dict | None = None) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo
        self.resposta = resposta or {}


@dataclass(slots=True)
class Credenciais:
    """O token da empresa e em qual ambiente ele vale."""

    token: str = ""
    producao: bool = False

    @property
    def base(self) -> str:
        return BASE_PRODUCAO if self.producao else BASE_HOMOLOGACAO

    @property
    def configurado(self) -> bool:
        return bool(self.token.strip())

    @property
    def ambiente(self) -> str:
        return "produção" if self.producao else "homologação"


class Cliente:
    """As quatro operações que a loja usa: emitir, consultar, cancelar e corrigir."""

    def __init__(self, credenciais: Credenciais, abrir=None) -> None:
        self.credenciais = credenciais
        #: Injetável para o teste trocar o transporte sem tocar na internet.
        self._abrir = abrir or urllib.request.urlopen

    # ------------------------------------------------------------- produto

    def emitir_nfe(self, referencia: str, dados: dict) -> dict:
        return self._chamar("POST", f"nfe?ref={referencia}", dados)

    def consultar_nfe(self, referencia: str) -> dict:
        return self._chamar("GET", f"nfe/{referencia}?completa=1")

    def cancelar_nfe(self, referencia: str, justificativa: str) -> dict:
        return self._chamar(
            "DELETE", f"nfe/{referencia}", {"justificativa": _justificativa(justificativa)}
        )

    # ------------------------------------------------------------- serviço

    def emitir_nfse(self, referencia: str, dados: dict) -> dict:
        return self._chamar("POST", f"nfse?ref={referencia}", dados)

    def consultar_nfse(self, referencia: str) -> dict:
        return self._chamar("GET", f"nfse/{referencia}")

    def cancelar_nfse(self, referencia: str, justificativa: str) -> dict:
        return self._chamar(
            "DELETE", f"nfse/{referencia}", {"justificativa": _justificativa(justificativa)}
        )

    # --------------------------------------------------------------- rede

    def _chamar(self, metodo: str, caminho: str, corpo: dict | None = None) -> dict:
        if not self.credenciais.configurado:
            raise ErroDaFocus(
                "Falta o token da Focus NFe.\n\n"
                "Ele é gerado no painel da Focus e vai em Configurações → Nota fiscal."
            )

        url = f"{self.credenciais.base}/{VERSAO}/{caminho}"
        dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None

        pedido = urllib.request.Request(url, data=dados, method=metodo)
        pedido.add_header("Authorization", self._autorizacao())
        pedido.add_header("Content-Type", "application/json")

        try:
            with self._abrir(pedido, timeout=ESPERA) as resposta:
                return _ler(resposta.read())
        except urllib.error.HTTPError as erro:
            # A Focus explica a recusa no corpo, e é essa frase que resolve o
            # problema de quem está no balcão. Engolir e mostrar "erro 422"
            # obrigaria a loja a ligar para o suporte.
            resposta = _ler(erro.read())
            raise ErroDaFocus(
                resposta.get("mensagem") or resposta.get("erros") or f"Erro {erro.code}",
                codigo=str(resposta.get("codigo") or erro.code),
                resposta=resposta,
            ) from erro
        except urllib.error.URLError as erro:
            raise ErroDaFocus(
                "Não deu para falar com a Focus NFe.\n\n"
                f"{erro.reason}\n\n"
                "Confira a internet da loja. A nota não foi emitida, e tentar de "
                "novo com a mesma referência não duplica nada."
            ) from erro

    def _autorizacao(self) -> str:
        """Token como usuário do Basic Auth, senha em branco — os dois pontos ficam."""
        credencial = f"{self.credenciais.token}:".encode()
        return "Basic " + b64encode(credencial).decode("ascii")


def _ler(bruto: bytes) -> dict:
    try:
        lido = json.loads(bruto.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"mensagem": bruto.decode("utf-8", "replace")[:400]}
    return lido if isinstance(lido, dict) else {"resposta": lido}


def _justificativa(texto: str) -> str:
    """A SEFAZ exige de 15 a 255 caracteres; recusar antes poupa uma viagem."""
    limpo = (texto or "").strip()
    if len(limpo) < 15:
        raise ErroDaFocus(
            "A justificativa do cancelamento precisa de pelo menos 15 letras — "
            "é a SEFAZ que exige, e ela fica gravada na nota."
        )
    return limpo[:255]


def esta_pronta(estado: str) -> bool:
    """Acabou o processamento — para o bem ou para o mal."""
    return estado in (AUTORIZADO, ERRO, CANCELADO)


__all__ = [
    "AUTORIZADO",
    "BASE_HOMOLOGACAO",
    "BASE_PRODUCAO",
    "CANCELADO",
    "ERRO",
    "PROCESSANDO",
    "ROTULO_DO_ESTADO",
    "Cliente",
    "Credenciais",
    "ErroDaFocus",
    "esta_pronta",
]
