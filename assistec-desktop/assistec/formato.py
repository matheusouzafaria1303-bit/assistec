"""Formatação e leitura de valores em português do Brasil."""

from __future__ import annotations

import re
from datetime import date, datetime

MESES = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)


def reais(centavos: int | None) -> str:
    """123456 -> 'R$ 1.234,56'."""
    valor = (centavos or 0) / 100
    texto = f"{valor:,.2f}".replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    return f"R$ {texto}"


def centavos(valor: float | str | None) -> int:
    """Aceita float da interface ou texto digitado ('1.234,56') e devolve centavos."""
    if valor is None or valor == "":
        return 0
    if isinstance(valor, (int, float)):
        return round(float(valor) * 100)

    limpo = re.sub(r"[^\d,.-]", "", str(valor))
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    try:
        return round(float(limpo) * 100)
    except ValueError:
        return 0


def em_reais(centavos_valor: int | None) -> float:
    """Centavos para o float usado nos campos de valor da interface."""
    return (centavos_valor or 0) / 100


def data_curta(valor: date | datetime | None) -> str:
    if valor is None:
        return "—"
    return valor.strftime("%d/%m/%Y")


def data_hora(valor: datetime | None) -> str:
    if valor is None:
        return "—"
    return valor.strftime("%d/%m/%Y %H:%M")


def periodo_extenso(inicio: date, fim: date) -> str:
    if inicio.month == fim.month and inicio.year == fim.year:
        return f"{MESES[inicio.month - 1]} de {inicio.year}"
    return f"{data_curta(inicio)} a {data_curta(fim)}"


def desde(valor: date | None) -> str:
    """Tempo de bancada em linguagem de balcão."""
    if valor is None:
        return "—"
    dias = (date.today() - valor).days
    if dias <= 0:
        return "hoje"
    if dias == 1:
        return "ontem"
    return f"há {dias} dias"


def documento(valor: str | None) -> str:
    digitos = re.sub(r"\D", "", valor or "")
    if len(digitos) == 11:
        return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"
    if len(digitos) == 14:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"
    return valor or ""


def telefone(valor: str | None) -> str:
    digitos = re.sub(r"\D", "", valor or "")
    if len(digitos) == 11:
        return f"({digitos[:2]}) {digitos[2:7]}-{digitos[7:]}"
    if len(digitos) == 10:
        return f"({digitos[:2]}) {digitos[2:6]}-{digitos[6:]}"
    return valor or ""


def percentual(valor: float, casas: int = 1) -> str:
    """Percentual com vírgula decimal — "10,5%", não "10.5%"."""
    texto = f"{valor:.{casas}f}"
    # Só apara zeros quando há parte decimal: sem o ponto, "100" viraria "1".
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return f"{texto or '0'}%".replace(".", ",")


def normalizar(texto: str) -> str:
    """Minúsculo e sem acentos, para busca que perdoa digitação."""
    import unicodedata

    sem_acento = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn").lower()


def link_whatsapp(numero: str, mensagem: str) -> str:
    from urllib.parse import quote

    digitos = re.sub(r"\D", "", numero or "")
    if not digitos.startswith("55"):
        digitos = f"55{digitos}"
    return f"https://wa.me/{digitos}?text={quote(mensagem)}"
