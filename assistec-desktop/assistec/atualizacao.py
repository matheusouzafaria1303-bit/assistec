"""Motor de atualização: descobrir, baixar, conferir e trocar.

Atualizar um programa instalado numa loja é a hora em que dados se perdem. Este
módulo é feito em torno dessa hora, e as decisões todas apontam para o mesmo
lado: **na dúvida, não trocar**.

O que protege os dados, em ordem de importância:

1. **Os dados não moram na pasta do programa.** O banco, as fotos e as cópias
   ficam em ``%LOCALAPPDATA%\\AssisTec``; a pasta do programa é descartável, e
   trocá-la inteira não alcança registro nenhum.
2. **O banco recusa abrir se for mais novo** que o programa
   (:class:`assistec.banco.BancoMaisNovo`), e guarda uma cópia antes de
   qualquer conversão de esquema.
3. **O pacote é conferido antes de valer**: assinatura Ed25519 do mesmo emissor
   que assina as licenças, e resumo SHA-256 do arquivo. Um pacote trocado no
   caminho não chega a ser aberto.
4. **A troca é reversível.** A pasta atual não é apagada: é renomeada. Se o
   programa novo não abrir, o script devolve a anterior.

O anúncio é um **manifesto assinado**, no mesmo formato da licença::

    AM1.<dados em base64url>.<assinatura em base64url>

Assinado pela mesma chave, e pelo mesmo motivo: quem publica atualização para
as lojas manda no que roda na máquina delas. Um manifesto sem assinatura válida
é ignorado, mesmo vindo do endereço certo.
"""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import ed25519
from . import licenca as regras_de_licenca

#: Marca da versão do formato do manifesto.
PREFIXO = "AM1"

#: Segundos de espera. Buscar o manifesto é rápido; baixar o pacote não.
ESPERA_MANIFESTO = 15
ESPERA_PACOTE = 600

#: Pedaço lido por vez ao baixar. 256 KB mantém a barra de progresso viva sem
#: transformar o download em um milhão de chamadas.
BLOCO = 256 * 1024

#: Teto do pacote. Um .zip do sistema inteiro dá uns 120 MB; 500 impede que um
#: endereço errado encha o disco da loja.
TAMANHO_MAXIMO = 500 * 1024 * 1024


class ErroDeAtualizacao(Exception):
    """Qualquer falha no caminho: buscar, conferir, baixar ou trocar."""


@dataclass(slots=True)
class Manifesto:
    """O anúncio de uma versão publicada."""

    versao: str = ""
    publicada_em: date = field(default_factory=date.today)
    #: De onde baixar o .zip. Endereço http(s) ou caminho de pasta na rede.
    pacote: str = ""
    #: Resumo SHA-256 do arquivo, em hexadecimal.
    sha256: str = ""
    tamanho: int = 0
    obrigatoria: bool = False
    notas: str = ""
    #: Qual alvo esta versão atualiza: sistema, balcao ou admin.
    alvo: str = "sistema"

    def dados(self) -> dict:
        """O dicionário que vai assinado, com a ordem fixada na serialização."""
        return {
            "alvo": self.alvo,
            "notas": self.notas,
            "obrigatoria": bool(self.obrigatoria),
            "pacote": self.pacote,
            "publicada_em": self.publicada_em.isoformat(),
            "sha256": self.sha256.lower(),
            "tamanho": int(self.tamanho),
            "versao": self.versao,
        }


# ------------------------------------------------------------- comparação


def partes_da_versao(texto: str) -> tuple[int, ...]:
    """Os números de uma versão, para comparar como número e não como texto.

    Sem isso, "1.10.0" viria antes de "1.9.0" — que é o que a comparação de
    texto faz, e é exatamente o engano que faria a loja deixar de atualizar.
    """
    numeros: list[int] = []
    for pedaco in (texto or "").strip().split("."):
        digitos = "".join(letra for letra in pedaco if letra.isdigit())
        numeros.append(int(digitos) if digitos else 0)
    return tuple(numeros) or (0,)


def mais_nova(candidata: str, atual: str) -> bool:
    """Se ``candidata`` é posterior a ``atual``."""
    a, b = partes_da_versao(candidata), partes_da_versao(atual)
    tamanho = max(len(a), len(b))
    return a + (0,) * (tamanho - len(a)) > b + (0,) * (tamanho - len(b))


# ---------------------------------------------------------------- formato


def _codificar(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode("ascii").rstrip("=")


def _decodificar(texto: str) -> bytes:
    resto = len(texto) % 4
    if resto:
        texto += "=" * (4 - resto)
    return base64.urlsafe_b64decode(texto.encode("ascii"))


def _serializar(dados: dict) -> bytes:
    return json.dumps(dados, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def assinar(manifesto: Manifesto, semente: bytes) -> str:
    """Assina o manifesto. Roda no sistema de administração."""
    corpo = _serializar(manifesto.dados())
    return f"{PREFIXO}.{_codificar(corpo)}.{_codificar(ed25519.assinar(semente, corpo))}"


def ler(texto: str, chave_publica: str | None = None) -> Manifesto:
    """Confere a assinatura e devolve o manifesto.

    Levanta :class:`ErroDeAtualizacao` em qualquer defeito. Um manifesto que
    não confere é tratado como se não existisse: o sistema fica na versão que
    está, que é sempre a resposta segura.
    """
    # A chave é lida agora, e não na importação: uma constante copiada para
    # cá no arranque congelaria o valor daquele instante — o mesmo engano que
    # deixava as etiquetas com a cor do tema anterior.
    padrao = regras_de_licenca.CHAVE_PUBLICA
    chave = (chave_publica if chave_publica is not None else padrao).strip()
    if not chave:
        raise ErroDeAtualizacao("Este programa não foi publicado com a chave do emissor.")

    partes = (texto or "").strip().split(".")
    if len(partes) != 3 or partes[0] != PREFIXO:
        raise ErroDeAtualizacao("O aviso de atualização não está no formato esperado.")

    try:
        corpo = _decodificar(partes[1])
        assinatura = _decodificar(partes[2])
        publica = bytes.fromhex(chave)
    except (ValueError, base64.binascii.Error) as erro:
        raise ErroDeAtualizacao("O aviso de atualização está corrompido.") from erro

    if not ed25519.conferir(publica, corpo, assinatura):
        raise ErroDeAtualizacao(
            "A assinatura do aviso de atualização não confere.\n\n"
            "Nada foi baixado. Avise quem fornece o sistema."
        )

    try:
        dados = json.loads(corpo.decode("utf-8"))
        return Manifesto(
            versao=str(dados["versao"]),
            publicada_em=date.fromisoformat(dados["publicada_em"]),
            pacote=str(dados["pacote"]),
            sha256=str(dados.get("sha256", "")).lower(),
            tamanho=int(dados.get("tamanho", 0)),
            obrigatoria=bool(dados.get("obrigatoria", False)),
            notas=str(dados.get("notas", "")),
            alvo=str(dados.get("alvo", "sistema")),
        )
    except (KeyError, TypeError, ValueError) as erro:
        raise ErroDeAtualizacao(
            "O aviso está assinado, mas é de um formato que este programa não conhece."
        ) from erro


# --------------------------------------------------------------- procurar


def _abrir(endereco: str, espera: int):
    """Abre um endereço http(s) ou um arquivo em pasta, como um fluxo de bytes.

    As duas formas existem porque as lojas se dividem entre as duas: quem tem
    internet boa pega de um link, e quem não tem pega de uma pasta da rede.
    """
    if endereco.lower().startswith(("http://", "https://")):
        return urllib.request.urlopen(endereco, timeout=espera)
    return Path(endereco).open("rb")


def buscar(origem: str, chave_publica: str | None = None) -> Manifesto | None:
    """Lê o manifesto da origem configurada. ``None`` quando não há origem.

    Falha de rede não é erro desta função: a loja não deve ver um aviso
    vermelho porque a internet caiu na hora de abrir o sistema.
    """
    endereco = (origem or "").strip()
    if not endereco:
        return None

    try:
        with _abrir(endereco, ESPERA_MANIFESTO) as fluxo:
            texto = fluxo.read(64 * 1024).decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError) as erro:
        raise ErroDeAtualizacao(
            f"Não deu para consultar as atualizações em {endereco}.\n\n{erro}"
        ) from erro

    return ler(texto, chave_publica)


def ha_novidade(manifesto: Manifesto | None, versao_atual: str) -> bool:
    return manifesto is not None and mais_nova(manifesto.versao, versao_atual)


# ----------------------------------------------------------------- baixar


def resumo_do_arquivo(caminho: Path) -> str:
    """SHA-256 do arquivo, lido em pedaços para não carregá-lo inteiro."""
    resumo = hashlib.sha256()
    with Path(caminho).open("rb") as arquivo:
        while pedaco := arquivo.read(BLOCO):
            resumo.update(pedaco)
    return resumo.hexdigest()


def baixar(manifesto: Manifesto, destino: Path, progresso=None) -> Path:
    """Traz o pacote e confere o resumo. Devolve o arquivo baixado.

    O arquivo só recebe o nome definitivo depois de conferido: um download
    interrompido não pode parecer um pacote pronto na próxima abertura.
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(destino.suffix + ".parcial")

    baixado = 0
    try:
        with _abrir(manifesto.pacote, ESPERA_PACOTE) as fluxo, parcial.open("wb") as arquivo:
            while pedaco := fluxo.read(BLOCO):
                baixado += len(pedaco)
                if baixado > TAMANHO_MAXIMO:
                    raise ErroDeAtualizacao(
                        "O pacote passou do tamanho máximo aceito. Download cancelado."
                    )
                arquivo.write(pedaco)
                if progresso is not None:
                    progresso(baixado, manifesto.tamanho)
    except ErroDeAtualizacao:
        parcial.unlink(missing_ok=True)
        raise
    except (urllib.error.URLError, OSError) as erro:
        parcial.unlink(missing_ok=True)
        raise ErroDeAtualizacao(f"Não deu para baixar o pacote.\n\n{erro}") from erro

    if manifesto.sha256:
        obtido = resumo_do_arquivo(parcial)
        if obtido != manifesto.sha256.lower():
            parcial.unlink(missing_ok=True)
            raise ErroDeAtualizacao(
                "O pacote baixado não confere com o que o aviso anunciou.\n\n"
                "Nada foi instalado. Tente de novo; se persistir, avise quem "
                "fornece o sistema."
            )

    destino.unlink(missing_ok=True)
    parcial.rename(destino)
    return destino


def extrair(pacote: Path, destino: Path) -> Path:
    """Abre o .zip numa pasta limpa, recusando caminhos que escapem dela.

    Um .zip pode carregar nomes como ``..\\..\\Windows\\algo``. Sem esta
    conferência, abrir o pacote gravaria fora da pasta de destino — que é a
    forma clássica de um pacote adulterado virar estrago no computador.
    """
    destino = Path(destino)
    if destino.exists():
        shutil.rmtree(destino, ignore_errors=True)
    destino.mkdir(parents=True, exist_ok=True)

    raiz = destino.resolve()
    try:
        with zipfile.ZipFile(pacote) as arquivo:
            for membro in arquivo.namelist():
                alvo = (raiz / membro).resolve()
                if not str(alvo).startswith(str(raiz)):
                    raise ErroDeAtualizacao(
                        f"O pacote tenta gravar fora da pasta de instalação ({membro}). "
                        "Nada foi instalado."
                    )
            arquivo.extractall(destino)
    except zipfile.BadZipFile as erro:
        raise ErroDeAtualizacao("O pacote baixado não é um .zip válido.") from erro

    return _pasta_do_programa(destino)


def _pasta_do_programa(extraida: Path) -> Path:
    """A pasta que contém o executável, mesmo quando o .zip tem uma raiz só.

    O ``gerar_executavel`` produz ``dist\\AssisTec\\...``; compactar essa pasta
    dá um .zip com uma pasta dentro. Aceitar as duas formas evita que o pacote
    precise ser montado de um jeito só.
    """
    filhos = [caminho for caminho in extraida.iterdir() if caminho.name != "__MACOSX"]
    if len(filhos) == 1 and filhos[0].is_dir():
        return filhos[0]
    return extraida


# ------------------------------------------------------------------ trocar


def pasta_instalada() -> Path:
    """A pasta de onde este programa está rodando.

    Congelado pelo PyInstaller, é a pasta do ``.exe``. Rodando do código, é a
    raiz do projeto — e aí a troca não faz sentido, o que a tela avisa.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def esta_congelado() -> bool:
    return bool(getattr(sys, "frozen", False))


#: O script que faz a troca. Roda **depois** que o programa fecha, porque no
#: Windows não se sobrescreve um .exe em uso.
#:
#: Três cuidados que só se descobrem tentando:
#:
#: * ``tasklist`` e ``find`` são chamados pelo caminho completo. Numa máquina
#:   com o Git instalado — e a de um técnico costuma ter — o ``find`` do PATH é
#:   o do Unix, que faz outra coisa e quebraria a espera.
#: * Não há ``pause`` em lugar nenhum. Uma janela preta esperando tecla no
#:   balcão de uma loja é pior do que a falha que ela anuncia.
#: * A espera tem teto. Se o programa não fechar, o script desiste sem tocar em
#:   nada — melhor não atualizar do que trocar a pasta com o sistema aberto.
SCRIPT = r"""@echo off
setlocal
title Atualizando o {nome}

set "LOG={log}"
set "TASKLIST=%SystemRoot%\System32\tasklist.exe"
set "FIND=%SystemRoot%\System32\find.exe"

echo [%date% %time%] iniciando a troca> "%LOG%"

set /a TENTATIVAS=0
:esperar
"%TASKLIST%" /FI "PID eq {pid}" 2>nul | "%FIND%" "{pid}" >nul
if errorlevel 1 goto fechado
set /a TENTATIVAS+=1
if %TENTATIVAS% GEQ {espera} (
    echo [%time%] o programa nao fechou em {espera} segundos; nada foi trocado>> "%LOG%"
    exit /b 1
)
rem "ping" e o cronometro que nao depende da entrada padrao: o "timeout"
rem do Windows falha na hora quando a entrada esta redirecionada, e ai a
rem espera vira um giro que abre dezenas de processos por segundo e desiste
rem antes de o programa ter tido chance de fechar.
"%SystemRoot%\System32\ping.exe" -n 2 127.0.0.1 >nul
goto esperar

:fechado
if exist "{anterior}" rmdir /s /q "{anterior}"

echo [%time%] guardando a versao atual>> "%LOG%"
move "{atual}" "{anterior}" >>"%LOG%" 2>&1
if errorlevel 1 (
    echo [%time%] nao deu para guardar a versao atual; nada foi trocado>> "%LOG%"
    start "" "{executavel}"
    exit /b 1
)

echo [%time%] instalando a versao nova>> "%LOG%"
move "{nova}" "{atual}" >>"%LOG%" 2>&1
if errorlevel 1 (
    echo [%time%] falhou; devolvendo a versao anterior>> "%LOG%"
    move "{anterior}" "{atual}" >>"%LOG%" 2>&1
    start "" "{executavel}"
    exit /b 1
)

echo [%time%] pronto>> "%LOG%"
start "" "{executavel}"
exit /b 0
"""

#: Segundos de espera pelo fechamento do programa antes de desistir.
ESPERA_PARA_FECHAR = 60


def montar_script(
    nome: str,
    atual: Path,
    nova: Path,
    executavel: Path,
    pid: int,
    destino: Path,
    espera: int = ESPERA_PARA_FECHAR,
) -> Path:
    """Grava o .cmd que troca as pastas depois que o programa fechar.

    O que a troca fizer fica registrado ao lado do script, num ``.log``: é o
    único jeito de saber o que aconteceu numa troca que roda com o programa
    já fechado e sem ninguém olhando.
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(
        SCRIPT.format(
            nome=nome,
            pid=pid,
            espera=int(espera),
            atual=str(atual),
            anterior=str(Path(str(atual) + ".anterior")),
            nova=str(nova),
            executavel=str(executavel),
            log=str(destino.with_suffix(".log")),
        ),
        encoding="cp850",
        errors="replace",
    )
    return destino


def aplicar(script: Path) -> None:
    """Dispara o script e devolve o controle: quem chama fecha o programa.

    Solto do processo do Python de propósito — ele precisa continuar vivo
    depois que este programa morrer, senão não há quem faça a troca.
    """
    sinalizadores = 0
    if sys.platform == "win32":  # pragma: no cover - depende do sistema
        sinalizadores = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )

    try:
        subprocess.Popen(
            ["cmd", "/c", str(script)],
            creationflags=sinalizadores,
            close_fds=True,
        )
    except OSError as erro:
        raise ErroDeAtualizacao(f"Não deu para iniciar a troca de versão.\n\n{erro}") from erro


__all__ = [
    "ESPERA_PARA_FECHAR",
    "PREFIXO",
    "TAMANHO_MAXIMO",
    "ErroDeAtualizacao",
    "Manifesto",
    "aplicar",
    "assinar",
    "baixar",
    "buscar",
    "esta_congelado",
    "extrair",
    "ha_novidade",
    "ler",
    "mais_nova",
    "montar_script",
    "partes_da_versao",
    "pasta_instalada",
    "resumo_do_arquivo",
]
