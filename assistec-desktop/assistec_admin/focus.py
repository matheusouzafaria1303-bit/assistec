"""Cadastro das lojas na Focus NFe.

Quem vende o sistema também cadastra cada loja na Focus, envia o certificado
digital A1 e recebe de volta **os tokens daquela empresa** — um de produção e
um de homologação. São esses tokens que a loja põe no AssisTec para emitir.
Guardá-los aqui é o que permite reenviar quando a loja formata o computador.

Três coisas moldam este módulo:

* **A API de empresas só existe em produção.** Não há ambiente de teste; o que
  existe é ``dry_run``, que valida tudo — inclusive o certificado — sem criar
  a empresa. Toda tela que cria empresa passa por ele antes.
* **O token é outro.** Aqui vale o token da conta (o do parceiro), e não o
  token da empresa que a própria API devolve.
* **O certificado vai em base64.** O arquivo .pfx é lido, codificado e enviado
  no corpo, com a senha em campo separado.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from base64 import b64encode
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from assistec.focusnfe import ErroDaFocus

#: A API de empresas opera exclusivamente em produção — não há homologação.
BASE = "https://api.focusnfe.com.br"
VERSAO = "v2"

#: Enviar um certificado leva mais tempo que emitir uma nota: o arquivo sobe
#: junto com o pedido e a Focus ainda o valida com a Receita.
ESPERA = 90

#: Regimes aceitos pela Focus, com o rótulo que a tela mostra.
REGIMES: list[tuple[str, str]] = [
    ("1", "Simples Nacional"),
    ("2", "Simples Nacional — excesso de sublimite"),
    ("3", "Regime Normal (Lucro Presumido ou Real)"),
]


@dataclass(slots=True)
class DadosDaEmpresa:
    """O que a Focus precisa saber para cadastrar uma loja.

    Os nomes dos campos são os da API, e não os do nosso domínio: este é o
    ponto em que os dois vocabulários se encontram, e traduzir aqui é melhor
    do que traduzir espalhado.
    """

    nome: str = ""
    nome_fantasia: str = ""
    cnpj: str = ""
    inscricao_estadual: str = ""
    inscricao_municipal: str = ""
    regime_tributario: str = "1"
    email: str = ""
    telefone: str = ""
    logradouro: str = ""
    numero: str = ""
    complemento: str = ""
    bairro: str = ""
    municipio: str = ""
    uf: str = ""
    cep: str = ""
    #: Código do município no IBGE, com 7 dígitos. A NFS-e não sai sem ele.
    codigo_municipio: str = ""
    habilita_nfe: bool = True
    habilita_nfse: bool = True
    habilita_nfce: bool = False
    #: Só para NFC-e, e entregues pela SEFAZ do estado à própria loja.
    csc_nfce: str = ""
    id_token_nfce: str = ""

    def como_json(self) -> dict:
        dados = {
            "nome": self.nome.strip(),
            "nome_fantasia": self.nome_fantasia.strip() or self.nome.strip(),
            "cnpj": _so_digitos(self.cnpj),
            "inscricao_estadual": self.inscricao_estadual.strip(),
            "inscricao_municipal": self.inscricao_municipal.strip(),
            "regime_tributario": self.regime_tributario,
            "email": self.email.strip(),
            "telefone": _so_digitos(self.telefone),
            "logradouro": self.logradouro.strip(),
            "numero": self.numero.strip(),
            "complemento": self.complemento.strip(),
            "bairro": self.bairro.strip(),
            "municipio": self.municipio.strip(),
            "uf": self.uf.strip().upper(),
            "cep": _so_digitos(self.cep),
            "habilita_nfe": self.habilita_nfe,
            "habilita_nfse": self.habilita_nfse,
            "habilita_nfce": self.habilita_nfce,
        }

        if self.codigo_municipio.strip():
            dados["codigo_municipio"] = _so_digitos(self.codigo_municipio)
        if self.csc_nfce.strip():
            dados["csc_nfce_producao"] = self.csc_nfce.strip()
        if self.id_token_nfce.strip():
            dados["id_token_nfce_producao"] = self.id_token_nfce.strip()

        # Campos vazios são retirados: a Focus recusa string vazia em alguns
        # deles, e mandar o que não se tem só rende erro de validação.
        return {chave: valor for chave, valor in dados.items() if valor not in ("", None)}


def pendencias(dados: DadosDaEmpresa, com_certificado: bool = True) -> list[str]:
    """O que falta antes de tentar cadastrar. Conferir aqui poupa uma viagem."""
    faltando: list[str] = []

    if not dados.nome.strip():
        faltando.append("Razão social")
    if len(_so_digitos(dados.cnpj)) != 14:
        faltando.append("CNPJ com 14 dígitos")
    if not dados.logradouro.strip():
        faltando.append("Logradouro")
    if not dados.numero.strip():
        faltando.append("Número")
    if not dados.bairro.strip():
        faltando.append("Bairro")
    if not dados.municipio.strip():
        faltando.append("Município")
    if len(dados.uf.strip()) != 2:
        faltando.append("UF")
    if len(_so_digitos(dados.cep)) != 8:
        faltando.append("CEP com 8 dígitos")
    if dados.habilita_nfe and not dados.inscricao_estadual.strip():
        faltando.append("Inscrição estadual (exigida para NF-e)")
    if dados.habilita_nfse and len(_so_digitos(dados.codigo_municipio)) != 7:
        faltando.append("Código do município no IBGE (7 dígitos, exigido para NFS-e)")
    if com_certificado and not dados.email.strip():
        faltando.append("E-mail")

    return faltando


def certificado_em_base64(caminho: str | Path) -> str:
    """Lê o arquivo .pfx/.p12 e devolve o conteúdo em base64."""
    arquivo = Path(caminho)
    try:
        return b64encode(arquivo.read_bytes()).decode("ascii")
    except OSError as erro:
        raise ErroDaFocus(f"Não deu para ler o certificado em {arquivo}.\n\n{erro}") from erro


class Empresas:
    """As cinco operações do cadastro de empresas."""

    def __init__(self, token: str, abrir=None) -> None:
        self.token = (token or "").strip()
        #: Injetável para o teste trocar o transporte sem tocar na internet.
        self._abrir = abrir or urllib.request.urlopen

    @property
    def configurado(self) -> bool:
        return bool(self.token)

    def criar(
        self,
        dados: DadosDaEmpresa,
        certificado_base64: str = "",
        senha_certificado: str = "",
        ensaio: bool = False,
    ) -> dict:
        """Cadastra a empresa. Com ``ensaio``, valida sem criar de verdade."""
        corpo = dados.como_json()
        if certificado_base64:
            corpo["arquivo_certificado_base64"] = certificado_base64
            corpo["senha_certificado"] = senha_certificado

        caminho = "empresas?dry_run=1" if ensaio else "empresas"
        return self._chamar("POST", caminho, corpo)

    def listar(self) -> list[dict]:
        resposta = self._chamar("GET", "empresas")
        if isinstance(resposta, list):
            return resposta
        for chave in ("empresas", "resposta", "dados"):
            valor = resposta.get(chave)
            if isinstance(valor, list):
                return valor
        return []

    def consultar(self, empresa_id: str) -> dict:
        return self._chamar("GET", f"empresas/{empresa_id}")

    def atualizar(self, empresa_id: str, campos: dict) -> dict:
        return self._chamar("PUT", f"empresas/{empresa_id}", campos)

    def excluir(self, empresa_id: str) -> dict:
        return self._chamar("DELETE", f"empresas/{empresa_id}")

    def trocar_certificado(self, empresa_id: str, certificado_base64: str, senha: str) -> dict:
        """O certificado A1 vale um ano; trocar é rotina, não exceção."""
        return self.atualizar(
            empresa_id,
            {
                "arquivo_certificado_base64": certificado_base64,
                "senha_certificado": senha,
            },
        )

    # --------------------------------------------------------------- rede

    def _chamar(self, metodo: str, caminho: str, corpo: dict | None = None):
        if not self.configurado:
            raise ErroDaFocus(
                "Falta o token da conta na Focus NFe.\n\n"
                "É o token do painel da Focus — o mesmo com que se administra a "
                "conta, e não o de uma empresa. Vai em Configurações."
            )

        url = f"{BASE}/{VERSAO}/{caminho}"
        dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None

        pedido = urllib.request.Request(url, data=dados, method=metodo)
        pedido.add_header("Authorization", self._autorizacao())
        pedido.add_header("Content-Type", "application/json")

        try:
            with self._abrir(pedido, timeout=ESPERA) as resposta:
                return _ler(resposta.read())
        except urllib.error.HTTPError as erro:
            resposta = _ler(erro.read())
            raise ErroDaFocus(
                _mensagem(resposta) or f"Erro {erro.code}",
                codigo=str(resposta.get("codigo") or erro.code),
                resposta=resposta if isinstance(resposta, dict) else {},
            ) from erro
        except urllib.error.URLError as erro:
            raise ErroDaFocus(
                "Não deu para falar com a Focus NFe.\n\n"
                f"{erro.reason}\n\n"
                "Confira a internet. Nada foi cadastrado."
            ) from erro

    def _autorizacao(self) -> str:
        return "Basic " + b64encode(f"{self.token}:".encode()).decode("ascii")


# ------------------------------------------------------------- respostas


def _ler(bruto: bytes):
    try:
        return json.loads(bruto.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"mensagem": bruto.decode("utf-8", "replace")[:400]}


def _mensagem(resposta) -> str:
    """A frase que explica a recusa, venha ela em que campo vier.

    A Focus responde de formas diferentes conforme o erro — ``mensagem``,
    ``erros``, uma lista de campos. O que resolve o problema de quem está
    cadastrando é a frase, e ela precisa chegar inteira à tela.
    """
    if isinstance(resposta, list):
        return "; ".join(str(item) for item in resposta)[:600]
    if not isinstance(resposta, dict):
        return str(resposta)[:600]

    for chave in ("mensagem", "message", "erro", "error"):
        if resposta.get(chave):
            return str(resposta[chave])[:600]

    erros = resposta.get("erros") or resposta.get("errors")
    if isinstance(erros, list) and erros:
        partes = []
        for item in erros:
            if isinstance(item, dict):
                campo = item.get("campo") or item.get("field") or ""
                texto = item.get("mensagem") or item.get("message") or str(item)
                partes.append(f"{campo}: {texto}" if campo else str(texto))
            else:
                partes.append(str(item))
        return "; ".join(partes)[:600]
    if erros:
        return str(erros)[:600]

    return ""


def _so_digitos(texto: str) -> str:
    return "".join(letra for letra in (texto or "") if letra.isdigit())


def data_da_resposta(resposta: dict, chave: str) -> date | None:
    """Uma data da resposta da Focus, tolerante ao formato.

    A validade do certificado volta ora como data, ora com hora junto. Ler o
    que dá e ignorar o resto é melhor do que quebrar o cadastro inteiro por
    causa de um sufixo.
    """
    bruto = str(resposta.get(chave) or "").strip()
    if not bruto:
        return None
    try:
        return date.fromisoformat(bruto[:10])
    except ValueError:
        return None


__all__ = [
    "BASE",
    "REGIMES",
    "DadosDaEmpresa",
    "Empresas",
    "ErroDaFocus",
    "certificado_em_base64",
    "data_da_resposta",
    "pendencias",
]
