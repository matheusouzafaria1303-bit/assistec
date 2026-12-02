"""A assinatura confere contra os vetores oficiais da RFC 8032.

Criptografia escrita à mão só vale se bater com a especificação, byte a byte.
Os três primeiros vetores da RFC 8032 §7.1 estão aqui: chave, mensagem e a
assinatura que o algoritmo tem de produzir. Se um dia alguém "otimizar" uma
conta e mudar o resultado, é aqui que aparece.
"""

from __future__ import annotations

import unittest

from assistec import ed25519

#: RFC 8032 §7.1 — semente, chave pública, mensagem e assinatura esperada.
VETORES = [
    (
        "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        "",
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a3"
        "3bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
    ),
    (
        "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
        "72",
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15"
        "996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
    ),
    (
        "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
        "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
        "af82",
        "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16"
        "f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a",
    ),
]


class TestVetoresDaRFC(unittest.TestCase):
    def test_a_chave_publica_bate(self) -> None:
        for semente, publica, _, _ in VETORES:
            with self.subTest(semente=semente[:8]):
                self.assertEqual(
                    ed25519.chave_publica(bytes.fromhex(semente)).hex(),
                    publica,
                )

    def test_a_assinatura_bate(self) -> None:
        for semente, _, mensagem, assinatura in VETORES:
            with self.subTest(semente=semente[:8]):
                self.assertEqual(
                    ed25519.assinar(bytes.fromhex(semente), bytes.fromhex(mensagem)).hex(),
                    assinatura,
                )

    def test_a_conferencia_aceita_o_vetor(self) -> None:
        for _, publica, mensagem, assinatura in VETORES:
            with self.subTest(publica=publica[:8]):
                self.assertTrue(
                    ed25519.conferir(
                        bytes.fromhex(publica),
                        bytes.fromhex(mensagem),
                        bytes.fromhex(assinatura),
                    )
                )


class TestRecusas(unittest.TestCase):
    """O que precisa ser recusado é mais importante do que o que é aceito."""

    def setUp(self) -> None:
        self.semente = ed25519.gerar_semente()
        self.publica = ed25519.chave_publica(self.semente)
        self.mensagem = b"loja=17;vale_ate=2026-12-31"
        self.assinatura = ed25519.assinar(self.semente, self.mensagem)

    def test_aceita_a_propria_assinatura(self) -> None:
        self.assertTrue(ed25519.conferir(self.publica, self.mensagem, self.assinatura))

    def test_recusa_mensagem_adulterada(self) -> None:
        adulterada = self.mensagem.replace(b"2026", b"2036")
        self.assertFalse(ed25519.conferir(self.publica, adulterada, self.assinatura))

    def test_recusa_assinatura_de_outra_chave(self) -> None:
        outra = ed25519.gerar_semente()
        self.assertFalse(
            ed25519.conferir(
                self.publica,
                self.mensagem,
                ed25519.assinar(outra, self.mensagem),
            )
        )

    def test_recusa_assinatura_com_um_bit_trocado(self) -> None:
        for posicao in (0, 31, 32, 63):
            with self.subTest(posicao=posicao):
                torta = bytearray(self.assinatura)
                torta[posicao] ^= 0x01
                self.assertFalse(ed25519.conferir(self.publica, self.mensagem, bytes(torta)))

    def test_recusa_lixo_sem_levantar_excecao(self) -> None:
        """Licença adulterada chega como bytes quaisquer; a resposta é "não"."""
        for publica, assinatura in (
            (b"", self.assinatura),
            (self.publica, b""),
            (b"\xff" * 32, self.assinatura),
            (self.publica, b"\xff" * 64),
        ):
            with self.subTest(tamanhos=(len(publica), len(assinatura))):
                self.assertFalse(ed25519.conferir(publica, self.mensagem, assinatura))

    def test_recusa_s_fora_da_faixa(self) -> None:
        """s ≥ ordem deixaria a assinatura maleável — outra válida para a mesma
        mensagem, o que quebraria qualquer controle por assinatura única."""
        s = int.from_bytes(self.assinatura[32:], "little") + ed25519.ORDEM
        esticada = self.assinatura[:32] + int.to_bytes(s, 32, "little", signed=False)
        self.assertFalse(ed25519.conferir(self.publica, self.mensagem, esticada))

    def test_semente_de_tamanho_errado_reclama(self) -> None:
        with self.assertRaises(ed25519.ErroDeChave):
            ed25519.chave_publica(b"curta")


class TestDeterminismo(unittest.TestCase):
    def test_assinar_duas_vezes_da_o_mesmo(self) -> None:
        """Ed25519 é determinístico: não há sorteio, nem risco de repetir nonce."""
        semente = ed25519.gerar_semente()
        mensagem = b"a mesma mensagem"
        self.assertEqual(
            ed25519.assinar(semente, mensagem),
            ed25519.assinar(semente, mensagem),
        )


if __name__ == "__main__":
    unittest.main()
