"""Home page data: the country road, entry sentence, check date and next milestones.

Every country followed on the home page falls into one of three road segments
according to the strongest verified status in the catalog. A country with no
verified record stays out of every segment and is returned apart so the page
can say how many there are. All texts live in TEXTOS, in Spanish and English.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, NamedTuple, Sequence

from app.calendar import HitoCalendario, cargar_calendario, rango_fechas
from app.catalog import Catalog, jurisdictions_for_country

# The nine places followed on the home page, in catalog jurisdiction codes.
SITIOS = ("DE", "UK", "ES", "FR", "JP", "CN", "KR", "SG", "US-CA")
# The NHTSA order only makes companies report crashes: it never allows a car to drive itself.
NOT_A_PERMISSION = frozenset({"us-federal-nhtsa-sgo-2021-01"})
ANSWER_PRIORITY = ("in_force", "pilot", "adopted", "framework")

TRAMO_PRUEBAS = "pruebas"
TRAMO_NORMA = "norma"
TRAMO_LEGAL = "legal"
TRAMOS = (TRAMO_PRUEBAS, TRAMO_NORMA, TRAMO_LEGAL)
TRAMO_POR_ESTADO = {
    "pilot": TRAMO_PRUEBAS,
    "adopted": TRAMO_NORMA,
    "framework": TRAMO_NORMA,
    "in_force": TRAMO_LEGAL,
}
SIGUIENTES = 3

TEXTOS: dict[str, dict[str, Any]] = {
    "es": {
        "frase_entrada": (
            "Depende del país. En {legal} de los {total} sitios que seguimos "
            "ya es legal, siempre con condiciones."
        ),
        "comprobado": "Comprobado en la norma oficial de cada sitio el {fecha}.",
        "sin_dato": "sin dato",
        "tramos": {
            TRAMO_PRUEBAS: ("Solo pruebas", "Con permiso especial, no para el público."),
            TRAMO_NORMA: ("Hay norma, pero aún no", "La ley existe y todavía no se puede usar."),
            TRAMO_LEGAL: ("Legal con condiciones", "En zonas, vías o flotas autorizadas."),
        },
        "estados": {"confirmado": "Confirmado", "previsto": "Previsto"},
        "sitios": {
            "DE": "Alemania",
            "UK": "Reino Unido",
            "ES": "España",
            "FR": "Francia",
            "JP": "Japón",
            "CN": "China",
            "KR": "Corea del Sur",
            "SG": "Singapur",
            "US-CA": "California",
        },
        "numeros": (
            "cero", "uno", "dos", "tres", "cuatro", "cinco", "seis",
            "siete", "ocho", "nueve", "diez", "once", "doce",
        ),
        "meses": (
            "enero", "febrero", "marzo", "abril", "mayo", "junio",
            "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
        ),
        "meses_cortos": (
            "ene", "feb", "mar", "abr", "may", "jun",
            "jul", "ago", "sep", "oct", "nov", "dic",
        ),
        "fecha_corta": "{dia} {mes} {ano}",
        "fecha_larga": "{dia} de {mes} de {ano}",
        "todo_ano": "Durante {ano}",
        "semestre": ("{n}.er semestre {ano}", "{n}.º semestre {ano}"),
        "trimestre": (
            "{n}.er trimestre {ano}",
            "{n}.º trimestre {ano}",
            "{n}.er trimestre {ano}",
            "{n}.º trimestre {ano}",
        ),
    },
    "en": {
        "frase_entrada": (
            "It depends on the country. In {legal} of the {total} places we follow "
            "it is already legal, always with conditions."
        ),
        "comprobado": "Checked against each place's official rules on {fecha}.",
        "sin_dato": "no data",
        "tramos": {
            TRAMO_PRUEBAS: ("Trials only", "With a special permit, not for the public."),
            TRAMO_NORMA: ("A law exists, but not yet", "The law exists and it cannot be used yet."),
            TRAMO_LEGAL: ("Legal with conditions", "In authorised areas, roads or fleets."),
        },
        "estados": {"confirmado": "Confirmed", "previsto": "Expected"},
        "sitios": {
            "DE": "Germany",
            "UK": "United Kingdom",
            "ES": "Spain",
            "FR": "France",
            "JP": "Japan",
            "CN": "China",
            "KR": "South Korea",
            "SG": "Singapore",
            "US-CA": "California",
        },
        "numeros": (
            "zero", "one", "two", "three", "four", "five", "six",
            "seven", "eight", "nine", "ten", "eleven", "twelve",
        ),
        "meses": (
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ),
        "meses_cortos": (
            "Jan", "Feb", "Mar", "Apr", "May", "Jun",
            "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
        ),
        "fecha_corta": "{dia} {mes} {ano}",
        "fecha_larga": "{dia} {mes} {ano}",
        "todo_ano": "During {ano}",
        "semestre": ("First half of {ano}", "Second half of {ano}"),
        "trimestre": (
            "Q{n} {ano}",
            "Q{n} {ano}",
            "Q{n} {ano}",
            "Q{n} {ano}",
        ),
    },
}


class Carretera(NamedTuple):
    pruebas: tuple[str, ...]
    norma: tuple[str, ...]
    legal: tuple[str, ...]
    sin_dato: tuple[str, ...]


def tramo_de_estado(estado: str | None) -> str | None:
    """Road segment for a catalog status, or None when there is no data."""
    return TRAMO_POR_ESTADO.get((estado or "").strip())


def _estado_sitio(entries: Sequence[Any], sitio: str) -> str | None:
    allowed = set(jurisdictions_for_country(sitio))
    propias = [
        entry
        for entry in entries
        if entry.payload.jurisdiction in allowed
        and entry.payload.id not in NOT_A_PERMISSION
        and entry.provenance.verificado
    ]
    estados = {entry.payload.status for entry in propias}
    return next((estado for estado in ANSWER_PRIORITY if estado in estados), None)


def clasificar_paises(catalog: Catalog) -> Carretera:
    """Split the followed countries into the three road segments plus no data."""
    tramos: dict[str, list[str]] = {clave: [] for clave in TRAMOS}
    sin_dato: list[str] = []
    for sitio in SITIOS:
        estado = _estado_sitio(catalog.entries, sitio)
        tramo = tramo_de_estado(estado)
        if tramo is None:
            sin_dato.append(sitio)
        else:
            tramos[tramo].append(sitio)
    return Carretera(
        pruebas=tuple(tramos[TRAMO_PRUEBAS]),
        norma=tuple(tramos[TRAMO_NORMA]),
        legal=tuple(tramos[TRAMO_LEGAL]),
        sin_dato=tuple(sin_dato),
    )


def fecha_comprobacion(catalog: Catalog) -> date:
    """Latest verification date across the catalog entries."""
    fechas = [_fecha(entry.provenance.verified_at) for entry in catalog.entries]
    if not fechas:
        raise ValueError("catalog has no entries to take a check date from")
    return max(fechas)


def _fecha(value: str) -> date:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    if len(text) == 10:
        return date.fromisoformat(text)
    parsed = datetime.fromisoformat(text)
    return parsed.astimezone(UTC).date() if parsed.tzinfo else parsed.date()


def _en_palabras(n: int, lang: str) -> str:
    numeros = TEXTOS[lang]["numeros"]
    return numeros[n] if 0 <= n < len(numeros) else str(n)


def frase_entrada(carretera: Carretera, lang: str = "es") -> str:
    """Entry sentence: countries where self-driving is legal out of those with data."""
    legal = len(carretera.legal)
    total = legal + len(carretera.norma) + len(carretera.pruebas)
    return TEXTOS[lang]["frase_entrada"].format(
        legal=_en_palabras(legal, lang), total=_en_palabras(total, lang)
    )


def proximos_cambios(
    hoy: date,
    hitos: Sequence[HitoCalendario] | None = None,
) -> tuple[HitoCalendario, ...]:
    """First three calendar milestones not yet past today; a past date never shows."""
    if hitos is None:
        hitos = cargar_calendario()
    futuros = [hito for hito in hitos if rango_fechas(hito)[1] > hoy]
    futuros.sort(key=lambda hito: (rango_fechas(hito)[0], rango_fechas(hito)[1], hito.titulo))
    return tuple(futuros[:SIGUIENTES])


def formatear_fecha(fecha: date, lang: str = "es") -> str:
    """Long date for the check line: '31 de diciembre de 2026' / '31 December 2026'."""
    textos = TEXTOS[lang]
    return textos["fecha_larga"].format(
        dia=fecha.day, mes=textos["meses"][fecha.month - 1], ano=fecha.year
    )


def formatear_hito(hito: HitoCalendario, lang: str = "es") -> str:
    """Short label for a milestone date: '1 jul 2027', '2.º semestre 2027', 'Durante 2027'."""
    textos = TEXTOS[lang]
    inicio, fin = rango_fechas(hito)

    def corta(day: date) -> str:
        return textos["fecha_corta"].format(
            dia=day.day, mes=textos["meses_cortos"][day.month - 1], ano=day.year
        )

    if inicio == fin:
        return corta(inicio)
    if inicio.year == fin.year:
        if (inicio.month, inicio.day, fin.month, fin.day) == (1, 1, 12, 31):
            return textos["todo_ano"].format(ano=inicio.year)
        if inicio.day == 1 and fin.day in (30, 31):
            if fin.month - inicio.month == 5:
                return textos["semestre"][0 if inicio.month == 1 else 1].format(
                    n=1 if inicio.month == 1 else 2, ano=inicio.year
                )
            if fin.month - inicio.month == 2:
                n = (inicio.month - 1) // 3 + 1
                return textos["trimestre"][n - 1].format(n=n, ano=inicio.year)
    # ponytail: only year/semester/quarter ranges exist today; add a pattern if another one appears.
    return f"{corta(inicio)} – {corta(fin)}"
