"""Servidor do aplicativo do técnico.

Roda dentro do próprio sistema da loja, ligado nas Configurações: o computador
do balcão passa a atender os celulares da oficina pela rede local. Não é preciso
contratar hospedagem — e os dados não saem da loja.

O mesmo módulo roda sozinho, se um dia a loja quiser hospedar fora:

    python -m assistec.servidor --banco caminho/do/assistec.db --token segredo
"""

from __future__ import annotations

import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import banco
from ..repositorio import Repositorio
from . import api


def pasta_web() -> Path:
    """Onde estão os arquivos do aplicativo do técnico.

    No executável gerado pelo PyInstaller eles são extraídos para uma pasta
    temporária apontada por ``sys._MEIPASS``; rodando pelo código-fonte, ficam
    ao lado deste módulo.
    """
    empacotado = getattr(sys, "_MEIPASS", None)
    if empacotado:
        return Path(empacotado) / "assistec" / "servidor" / "web"
    return Path(__file__).resolve().parent / "web"


TIPOS = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json",
}


class Contexto:
    """Estado compartilhado pelas requisições.

    Cada thread do servidor abre a própria conexão com o banco: o SQLite não
    aceita a mesma conexão em threads diferentes, e o modo WAL já permite
    leituras e escritas simultâneas com segurança.
    """

    def __init__(self, caminho_banco: Path | str, token: str = "") -> None:
        self.caminho_banco = str(caminho_banco)
        self.pasta_do_banco = Path(caminho_banco)
        self.token = token
        self._local = threading.local()

    @property
    def repo(self) -> Repositorio:
        if not hasattr(self._local, "repo"):
            conexao = banco.conectar(self.caminho_banco)
            self._local.repo = Repositorio(conexao)
        return self._local.repo

    def autorizado(self, enviado: str | None) -> bool:
        if not self.token:
            return True
        return enviado == self.token


class Manipulador(BaseHTTPRequestHandler):
    contexto: Contexto

    server_version = "AssisTec"
    sys_version = ""

    # ------------------------------------------------------------- respostas

    def _responder_json(self, dados: dict, codigo: int = 200) -> None:
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _responder_erro(self, mensagem: str, codigo: int = 400) -> None:
        self._responder_json({"erro": mensagem}, codigo)

    def _servir_arquivo(self, caminho: str) -> None:
        raiz = pasta_web().resolve()
        nome = "index.html" if caminho in ("", "/") else caminho.lstrip("/")
        arquivo = (raiz / nome).resolve()

        # Impede que um caminho com ".." alcance arquivos fora da pasta do app.
        if not arquivo.is_file() or raiz not in arquivo.parents:
            self.send_error(404, "Arquivo não encontrado")
            return

        conteudo = arquivo.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TIPOS.get(arquivo.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(conteudo)))
        self.end_headers()
        self.wfile.write(conteudo)

    def _servir_foto(self, repo, foto_id: int) -> None:
        """Entrega o arquivo da foto para o aplicativo exibir."""
        from .. import fotos as arquivo_de_fotos

        foto = repo.obter_foto(foto_id)
        if foto is None:
            self._responder_erro("Foto não encontrada.", 404)
            return

        caminho = arquivo_de_fotos.caminho_da_foto(self.contexto.pasta_do_banco, foto.arquivo)
        if not caminho.is_file():
            self._responder_erro("O arquivo desta foto não está mais no computador.", 404)
            return

        conteudo = caminho.read_bytes()
        self.send_response(200)
        self.send_header(
            "Content-Type", "image/jpeg" if caminho.suffix == ".jpg" else "application/octet-stream"
        )
        self.send_header("Content-Length", str(len(conteudo)))
        # A imagem nunca muda depois de gravada.
        self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        self.wfile.write(conteudo)

    #: Limite do corpo de uma requisição. Uma foto de celular em base64 fica
    #: em torno de 7 MB; acima disso é engano ou abuso.
    LIMITE_DO_CORPO = 24 * 1024 * 1024

    def _corpo(self) -> dict:
        tamanho = int(self.headers.get("Content-Length") or 0)
        if not tamanho:
            return {}
        if tamanho > self.LIMITE_DO_CORPO:
            raise api.ErroDaApi("Arquivo grande demais.", 413)
        try:
            return json.loads(self.rfile.read(tamanho).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as erro:
            raise api.ErroDaApi("Corpo da requisição inválido.") from erro

    # ---------------------------------------------------------------- rotas

    def do_GET(self) -> None:
        endereco = urlparse(self.path)

        if not endereco.path.startswith("/api/"):
            self._servir_arquivo(endereco.path)
            return

        if not self.contexto.autorizado(self.headers.get("X-Token")):
            self._responder_erro("Senha da oficina incorreta.", 401)
            return

        repo = self.contexto.repo
        partes = [p for p in endereco.path.split("/") if p][1:]
        consulta = parse_qs(endereco.query)

        try:
            if partes == ["sessao"]:
                self._responder_json(api.abrir_sessao(repo))
            elif partes == ["ordens"]:
                self._responder_json(
                    api.listar_ordens(
                        repo,
                        consulta.get("filtro", ["bancada"])[0],
                        consulta.get("tecnico", [""])[0],
                    )
                )
            elif len(partes) == 2 and partes[0] == "ordens":
                self._responder_json(api.detalhar_ordem(repo, int(partes[1])))
            elif len(partes) == 2 and partes[0] == "fotos":
                self._servir_foto(repo, int(partes[1]))
            else:
                self._responder_erro("Endereço não encontrado.", 404)
        except api.ErroDaApi as erro:
            self._responder_erro(erro.mensagem, erro.codigo)
        except (ValueError, KeyError) as erro:
            self._responder_erro(f"Requisição inválida: {erro}")

    def do_POST(self) -> None:
        endereco = urlparse(self.path)

        if not self.contexto.autorizado(self.headers.get("X-Token")):
            self._responder_erro("Senha da oficina incorreta.", 401)
            return

        repo = self.contexto.repo
        partes = [p for p in endereco.path.split("/") if p][1:]

        try:
            dados = self._corpo()

            if len(partes) == 3 and partes[0] == "ordens":
                ordem_id = int(partes[1])
                acao = partes[2]

                if acao == "etapa":
                    self._responder_json(api.mudar_etapa(repo, ordem_id, dados))
                elif acao == "laudo":
                    self._responder_json(api.salvar_laudo(repo, ordem_id, dados))
                elif acao == "orcamento":
                    self._responder_json(api.revisar_orcamento(repo, ordem_id, dados))
                elif acao == "checklist":
                    self._responder_json(api.acrescentar_item(repo, ordem_id, dados))
                elif acao == "foto":
                    self._responder_json(
                        api.registrar_foto(repo, self.contexto.pasta_do_banco, ordem_id, dados)
                    )
                else:
                    self._responder_erro("Ação desconhecida.", 404)

            elif len(partes) == 3 and partes[0] == "fotos":
                foto_id = int(partes[1])
                if partes[2] == "descricao":
                    self._responder_json(api.descrever_foto(repo, foto_id, dados))
                elif partes[2] == "remover":
                    self._responder_json(
                        api.remover_foto(repo, self.contexto.pasta_do_banco, foto_id)
                    )
                else:
                    self._responder_erro("Ação desconhecida.", 404)

            elif len(partes) == 2 and partes[0] == "checklist":
                dados.setdefault("ordem_id", dados.get("ordem"))
                self._responder_json(api.responder_checklist(repo, int(partes[1]), dados))

            else:
                self._responder_erro("Endereço não encontrado.", 404)

        except api.ErroDaApi as erro:
            self._responder_erro(erro.mensagem, erro.codigo)
        except (ValueError, KeyError, TypeError) as erro:
            self._responder_erro(f"Requisição inválida: {erro}")

    def log_message(self, formato: str, *argumentos) -> None:
        """Silencia o registro no console: o servidor roda dentro do aplicativo."""


class ServidorDoTecnico:
    """Liga e desliga o servidor sem travar a interface."""

    def __init__(self, caminho_banco: Path | str, porta: int = 8800, token: str = "") -> None:
        self.contexto = Contexto(caminho_banco, token)
        self.porta = porta
        self._servidor: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def ligado(self) -> bool:
        return self._servidor is not None

    def iniciar(self) -> None:
        if self.ligado:
            return

        manipulador = type("ManipuladorLigado", (Manipulador,), {"contexto": self.contexto})

        self._servidor = ThreadingHTTPServer(("0.0.0.0", self.porta), manipulador)
        self._servidor.daemon_threads = True

        self._thread = threading.Thread(
            target=self._servidor.serve_forever, name="assistec-servidor", daemon=True
        )
        self._thread.start()

    def parar(self) -> None:
        if self._servidor is None:
            return

        self._servidor.shutdown()
        self._servidor.server_close()
        self._servidor = None

        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def endereco(self) -> str:
        """Endereço para digitar no celular, na mesma rede da loja."""
        return f"http://{endereco_na_rede()}:{self.porta}"


def endereco_na_rede() -> str:
    """IP deste computador na rede local.

    O truque do socket não envia nada: serve só para o sistema dizer qual
    placa de rede ele usaria para sair — que é a que o celular enxerga.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as teste:
            teste.settimeout(0.2)
            teste.connect(("10.255.255.255", 1))
            return teste.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def main(argumentos: list[str] | None = None) -> int:
    """Execução avulsa, para quem quiser hospedar o servidor fora da loja."""
    import argparse

    analisador = argparse.ArgumentParser(description="Servidor do aplicativo do técnico")
    analisador.add_argument("--banco", default=str(banco.caminho_padrao()))
    analisador.add_argument("--porta", type=int, default=8800)
    analisador.add_argument("--token", default="")
    opcoes = analisador.parse_args(argumentos)

    servidor = ServidorDoTecnico(opcoes.banco, opcoes.porta, opcoes.token)
    servidor.iniciar()
    print(f"Aplicativo do técnico em {servidor.endereco()}")
    print("Ctrl+C para encerrar.")

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        servidor.parar()

    return 0
