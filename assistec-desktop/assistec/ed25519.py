"""Assinatura digital Ed25519, seguindo a RFC 8032.

É a peça que separa quem pode emitir uma licença de quem só pode conferi-la. O
sistema da loja carrega apenas a **chave pública**: com ela dá para verificar
que a licença veio de quem diz ter vindo, mas não dá para fabricar outra. A
chave privada nunca sai do sistema de administração.

Escrito em Python puro de propósito. A alternativa seria a biblioteca
``cryptography``, que traz uma extensão compilada — e o sistema inteiro é
distribuído como executável do PyInstaller para duas máquinas de loja, onde
cada dependência binária a mais é uma chance a mais de o empacotamento quebrar.
Verificar uma assinatura leva dezenas de milissegundos aqui, e isso acontece
uma vez por abertura do programa.

A matemática segue a RFC 8032 §5.1: curva de Edwards torcida sobre o corpo
2²⁵⁵−19, pontos em coordenadas estendidas (X, Y, Z, T) com x = X/Z, y = Y/Z e
x·y = T/Z. As coordenadas estendidas evitam uma inversão modular por soma de
pontos, que é a operação cara.
"""

from __future__ import annotations

import hashlib
import secrets

#: O corpo primo da curva: 2²⁵⁵ − 19.
P = 2**255 - 19

#: A ordem do subgrupo gerado pelo ponto base.
ORDEM = 2**252 + 27742317777372353535851937790883648493

TAMANHO_SEMENTE = 32
TAMANHO_CHAVE = 32
TAMANHO_ASSINATURA = 64


class ErroDeChave(ValueError):
    """Chave ou assinatura com tamanho ou conteúdo inválido."""


def _inverso(valor: int) -> int:
    """O inverso multiplicativo módulo P, pelo pequeno teorema de Fermat."""
    return pow(valor, P - 2, P)


#: A constante d da curva, −121665/121666.
D = -121665 * _inverso(121666) % P

#: A raiz quadrada de −1 no corpo, usada para destravar a coordenada x.
RAIZ_DE_MENOS_UM = pow(2, (P - 1) // 4, P)

#: O elemento neutro do grupo, em coordenadas estendidas.
NEUTRO = (0, 1, 1, 0)


def _sha512(dados: bytes) -> bytes:
    return hashlib.sha512(dados).digest()


def _sha512_mod_ordem(dados: bytes) -> int:
    return int.from_bytes(_sha512(dados), "little") % ORDEM


def _somar(ponto_a: tuple, ponto_b: tuple) -> tuple:
    """Soma dois pontos da curva, na fórmula unificada da RFC 8032.

    Unificada quer dizer que a mesma conta serve para somar pontos diferentes e
    para dobrar um ponto — não há caso especial, e por isso não há desvio no
    código que dependa do valor secreto.
    """
    a = (ponto_a[1] - ponto_a[0]) * (ponto_b[1] - ponto_b[0]) % P
    b = (ponto_a[1] + ponto_a[0]) * (ponto_b[1] + ponto_b[0]) % P
    c = 2 * ponto_a[3] * ponto_b[3] * D % P
    e = 2 * ponto_a[2] * ponto_b[2] % P

    f, g, h, i = b - a, e - c, e + c, b + a
    return (f * g % P, h * i % P, g * h % P, f * i % P)


def _multiplicar(escalar: int, ponto: tuple) -> tuple:
    """O ponto somado a si mesmo ``escalar`` vezes, por dobra e soma."""
    resultado = NEUTRO
    while escalar > 0:
        if escalar & 1:
            resultado = _somar(resultado, ponto)
        ponto = _somar(ponto, ponto)
        escalar >>= 1
    return resultado


def _iguais(ponto_a: tuple, ponto_b: tuple) -> bool:
    """Compara dois pontos sem sair das coordenadas projetivas.

    Dois pares (X, Z) representam o mesmo x quando X₁·Z₂ = X₂·Z₁ — comparar
    X₁/Z₁ com X₂/Z₂ exigiria duas inversões modulares à toa.
    """
    if (ponto_a[0] * ponto_b[2] - ponto_b[0] * ponto_a[2]) % P != 0:
        return False
    return (ponto_a[1] * ponto_b[2] - ponto_b[1] * ponto_a[2]) % P == 0


def _recuperar_x(y: int, sinal: int) -> int | None:
    """A coordenada x que acompanha um y, ou ``None`` se não houver ponto.

    A curva guarda só o y e um bit de sinal: o x sai da equação da curva, e o
    bit escolhe entre as duas raízes.
    """
    if y >= P:
        return None

    x_ao_quadrado = (y * y - 1) * _inverso(D * y * y + 1) % P
    if x_ao_quadrado == 0:
        return None if sinal else 0

    x = pow(x_ao_quadrado, (P + 3) // 8, P)
    if (x * x - x_ao_quadrado) % P != 0:
        x = x * RAIZ_DE_MENOS_UM % P
    if (x * x - x_ao_quadrado) % P != 0:
        return None

    if (x & 1) != sinal:
        x = P - x
    return x


def _ponto_base() -> tuple:
    y = 4 * _inverso(5) % P
    x = _recuperar_x(y, 0)
    assert x is not None, "o ponto base da curva é fixo e sempre existe"
    return (x, y, 1, x * y % P)


BASE = _ponto_base()


def _comprimir(ponto: tuple) -> bytes:
    """Empacota um ponto em 32 bytes: o y, com o bit alto guardando o sinal do x."""
    inverso_z = _inverso(ponto[2])
    x = ponto[0] * inverso_z % P
    y = ponto[1] * inverso_z % P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _descomprimir(dados: bytes) -> tuple | None:
    if len(dados) != TAMANHO_CHAVE:
        return None

    y = int.from_bytes(dados, "little")
    sinal = y >> 255
    y &= (1 << 255) - 1

    x = _recuperar_x(y, sinal)
    if x is None:
        return None
    return (x, y, 1, x * y % P)


def _expandir_semente(semente: bytes) -> tuple[int, bytes]:
    """Deriva o escalar secreto e o prefixo, a partir da semente de 32 bytes.

    O ajuste de bits — zerar os três baixos, fixar o alto — prende o escalar ao
    subgrupo de ordem prima e mantém o comprimento constante. É o que a RFC
    chama de *clamping*, e sem ele a assinatura vaza informação da chave.
    """
    if len(semente) != TAMANHO_SEMENTE:
        raise ErroDeChave(f"A semente da chave tem de ter {TAMANHO_SEMENTE} bytes.")

    resumo = _sha512(semente)
    escalar = int.from_bytes(resumo[:32], "little")
    escalar &= (1 << 254) - 8
    escalar |= 1 << 254
    return escalar, resumo[32:]


# --------------------------------------------------------------------- uso


def gerar_semente() -> bytes:
    """Uma chave privada nova, do gerador do sistema operacional."""
    return secrets.token_bytes(TAMANHO_SEMENTE)


def chave_publica(semente: bytes) -> bytes:
    """A chave pública correspondente a uma semente privada."""
    escalar, _ = _expandir_semente(semente)
    return _comprimir(_multiplicar(escalar, BASE))


def assinar(semente: bytes, mensagem: bytes) -> bytes:
    """Assina a mensagem com a chave privada. Devolve 64 bytes."""
    escalar, prefixo = _expandir_semente(semente)
    publica = _comprimir(_multiplicar(escalar, BASE))

    # O r sai do prefixo secreto e da mensagem: é determinístico, e por isso
    # assinar duas vezes a mesma mensagem dá o mesmo resultado — não há gerador
    # de aleatórios envolvido, nem risco de repetir um nonce.
    r = _sha512_mod_ordem(prefixo + mensagem)
    ponto_r = _comprimir(_multiplicar(r, BASE))

    desafio = _sha512_mod_ordem(ponto_r + publica + mensagem)
    s = (r + desafio * escalar) % ORDEM
    return ponto_r + int.to_bytes(s, 32, "little")


def conferir(publica: bytes, mensagem: bytes, assinatura: bytes) -> bool:
    """Diz se a assinatura foi feita pela chave privada correspondente.

    Nunca levanta exceção por conteúdo malformado: uma licença adulterada chega
    aqui como bytes quaisquer, e a resposta certa para ela é "não confere".
    """
    if len(publica) != TAMANHO_CHAVE or len(assinatura) != TAMANHO_ASSINATURA:
        return False

    ponto_publico = _descomprimir(publica)
    if ponto_publico is None:
        return False

    ponto_r_bytes = assinatura[:32]
    ponto_r = _descomprimir(ponto_r_bytes)
    if ponto_r is None:
        return False

    s = int.from_bytes(assinatura[32:], "little")
    if s >= ORDEM:
        # s fora da faixa deixaria a assinatura maleável: dá para somar a ordem
        # e obter outra assinatura válida para a mesma mensagem.
        return False

    desafio = _sha512_mod_ordem(ponto_r_bytes + publica + mensagem)
    return _iguais(
        _multiplicar(s, BASE),
        _somar(ponto_r, _multiplicar(desafio, ponto_publico)),
    )


__all__ = [
    "TAMANHO_ASSINATURA",
    "TAMANHO_CHAVE",
    "TAMANHO_SEMENTE",
    "ErroDeChave",
    "assinar",
    "chave_publica",
    "conferir",
    "gerar_semente",
]
