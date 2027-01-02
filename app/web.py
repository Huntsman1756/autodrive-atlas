"""Server-rendered Spanish and English pages with fixed URLs."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
from datetime import date
from html import escape
from typing import Any, Callable
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from app import status
from app.calendar import DEFAULT_CALENDAR_PATH, HitoCalendario, cargar_calendario, rango_fechas
from app.catalog import DEFAULT_CATALOG_PATH, Catalog, jurisdictions_for_country, load_catalog
from app.comparador import DEFAULT_COMPARADOR_PATH, Comparador, cargar_comparador
from app.map_data import (
    DEFAULT_WORLD_ATLAS_PATH,
    ISO_NUMERICO,
    RESPONSABLE_POR_NIVEL,
    ROBOTAXI_LABEL,
    SVG_ALTO,
    SVG_ANCHO,
    GeometriaSvg,
    PaisMapa,
    atributos_pais,
    cargar_mapa_svg,
    cargar_paises,
    paises_como_csv,
    paises_como_dicts,
)

BASE_URL = os.environ.get("AUTODRIVE_BASE_URL", "https://autodrive.h1756.es").rstrip("/")
TOPOJSON_PATH = "/data/world-atlas-countries-110m.json"

PAGES = (
    {"key": "home", "es": "/es/", "en": "/en/"},
    {"key": "status", "es": "/es/estado/", "en": "/en/estado/"},
    {"key": "calendar", "es": "/es/2027/", "en": "/en/2027/"},
    {"key": "comparador", "es": "/es/comparador/", "en": "/en/comparator/"},
    {"key": "map", "es": "/es/mapa/", "en": "/en/map/"},
    {"key": "accidents", "es": "/es/accidentes/", "en": "/en/accidents/"},
    {"key": "liability", "es": "/es/responsabilidad/", "en": "/en/liability/"},
    {"key": "comparison", "es": "/es/comparativa/", "en": "/en/comparison/"},
    {"key": "levels", "es": "/es/niveles/", "en": "/en/levels/"},
    {"key": "faq", "es": "/es/preguntas/", "en": "/en/faq/"},
    {"key": "glossary", "es": "/es/glosario/", "en": "/en/glossary/"},
)
SITE_URLS = tuple(page[lang] for page in PAGES for lang in ("es", "en"))
MONTHS_ES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)
MONTHS_EN = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
REGIONS = ("europe", "asia", "us")
REGION_PREFIX = {
    "es": {"europe": "/es/europa/", "asia": "/es/asia/", "us": "/es/eeuu/"},
    "en": {"europe": "/en/europe/", "asia": "/en/asia/", "us": "/en/us/"},
}
# One country fact sheet per country in data/catalog.json (US covers US-FED and US-CA).
COUNTRY_FICHAS = {
    "ES": {"region": "europe", "es": "espana", "en": "spain", "name_es": "España", "name_en": "Spain"},
    "DE": {"region": "europe", "es": "alemania", "en": "germany", "name_es": "Alemania", "name_en": "Germany"},
    "GB": {"region": "europe", "es": "reino-unido", "en": "uk", "name_es": "Reino Unido", "name_en": "United Kingdom"},
    "FR": {"region": "europe", "es": "francia", "en": "france", "name_es": "Francia", "name_en": "France"},
    "CN": {"region": "asia", "es": "china", "en": "china", "name_es": "China", "name_en": "China"},
    "JP": {"region": "asia", "es": "japon", "en": "japan", "name_es": "Japón", "name_en": "Japan"},
    "KR": {"region": "asia", "es": "corea-del-sur", "en": "south-korea", "name_es": "Corea del Sur", "name_en": "South Korea"},
    "SG": {"region": "asia", "es": "singapur", "en": "singapore", "name_es": "Singapur", "name_en": "Singapore"},
    "US": {"region": "us", "es": "estados-unidos", "en": "united-states", "name_es": "Estados Unidos", "name_en": "United States"},
}
# The NHTSA order only makes companies report crashes: it never allows a car to drive itself.
NOT_A_PERMISSION = frozenset({"us-federal-nhtsa-sgo-2021-01"})
ANSWER_PRIORITY = ("in_force", "pilot", "adopted", "framework")
ANSWER_CHIPS = {"in_force": "ok", "pilot": "warn"}
EASY_ANSWERS = {
    "es": {
        "in_force": "Sí, con condiciones",
        "pilot": "Solo en pruebas",
        "adopted": "Aún no aplica",
        "framework": "Hay ley, pero no se permite",
        "unconfirmed": "Sin confirmar",
        "none": "sin dato",
    },
    "en": {
        "in_force": "Yes, with conditions",
        "pilot": "Trials only",
        "adopted": "Not applied yet",
        "framework": "Law exists, not allowed yet",
        "unconfirmed": "Unconfirmed",
        "none": "no data",
    },
}
EASY_LEVELS = {
    "es": {"L2+": "Ayuda al conductor (nivel 2)", "L3": "Conduce solo en algunos tramos (nivel 3)", "L4": "Conduce solo en zonas concretas (nivel 4)"},
    "en": {"L2+": "Driver help (level 2)", "L3": "Drives alone on some roads (level 3)", "L4": "Drives alone in some areas (level 4)"},
}
MAPA_ORGANISMS = {
    "CN": "MIIT (China)",
    "US": "California DMV",
    "GB": "UK Parliament / legislation.gov.uk",
    "JP": "MLIT (Japan)",
    "DE": "KBA / Bundesministerium (AFGBV)",
    "ES": "DGT (Spain)",
    "FR": "Legifrance (France)",
    "AE": "ITC (United Arab Emirates)",
}
HOME_COUNTRY_ALIASES = {
    "US-CA": ("Estados Unidos", "EEUU", "United States", "USA"),
    "US-FED": ("Estados Unidos", "EEUU", "United States", "USA"),
    "UK": ("Reino Unido", "United Kingdom", "UK"),
}
HOME_FICHA_ISO = {"UK": "GB", "US-CA": "US"}

TEXT = {
    "es": {
        "home_title": "¿Puede conducir solo un coche hoy en mi país?",
        "status_title": "Estado de las fuentes — AutoDrive Atlas",
        "nav": '<a href="/es/">Inicio</a> · <a href="/es/estado/">Estado</a> · <a href="/es/mapa/">Mapa</a> · <a href="/es/comparativa/">Comparativa</a> · <a href="/es/niveles/">Niveles SAE</a> · <a href="/es/accidentes/">Accidentes</a> · <a href="/es/responsabilidad/">Responsabilidad</a> · <a href="/es/2027/">Calendario 2027</a> · <a href="/es/comparador/">Comparador</a> · <a href="/es/preguntas/">Preguntas frecuentes</a> · <a href="/es/glosario/">Glosario</a>',
        "comparador_title": "Coche particular vs. Robotaxi vs. Transporte público",
        "map_title": "Mapa del robotaxi y de la conducción autónoma por país",
        "map_country": "País",
        "map_level": "Nivel legal",
        "map_robotaxi": "Robotaxi comercial",
        "map_liability": "Responsable legal",
        "map_source": "Fuente oficial",
        "map_caption": "Países del mapa: nivel legal, robotaxi comercial, responsable legal y fuente oficial",
        "map_legend": "Colores por nivel SAE (L2+, L3, L4); los países con robotaxi comercial llevan contorno oscuro. El responsable legal se indica según el nivel SAE.",
        "map_card_hint": "Pulsa un país del mapa o selecciónalo con el teclado (Tab y flechas) para ver su ficha.",
        "search_label": "¿Es legal en mi país?",
        "search_placeholder": "Escribe el nombre de un país",
        "search_button": "Buscar",
        "no_results": "Ningún país coincide con la búsqueda.",
        "easy_read": "Lectura fácil",
        "easy_read_exit": "Salir de lectura fácil",
        "easy_legend": "Semáforo: verde se puede · amarillo solo en pruebas · rojo no se puede.",
        "verified_seal": "Fuente verificada",
        "checked_on": "Comprobado",
        "no_data": "sin dato",
        "comparador_source": "Fuente",
        "unconfirmed": "sin confirmar",
        "calendar_title": "Calendario regulatorio 2027",
        "calendar_status": {"confirmado": "confirmado", "previsto": "previsto"},
        "calendar_source": "Fuente",
        "calendar_date": "Fecha",
        "accidents_title": "Accidentes de conducción asistida (ADAS) y conducción autónoma (ADS)",
        "accidents_adas": "Conducción asistida (ADAS)",
        "accidents_ads": "Conducción autónoma (ADS)",
        "accidents_month": "Mes",
        "accidents_lead": "Incidentes notificados a la NHTSA en sus informes SGO, separados por nivel de automatización.",
        "accidents_totals": "Los informes SGO de la NHTSA registran {adas} incidentes con conducción asistida (ADAS) y {ads} con conducción autónoma (ADS).",
        "accidents_totals_adas": "Los informes SGO de la NHTSA registran {n} incidentes con conducción asistida (ADAS).",
        "accidents_totals_ads": "Los informes SGO de la NHTSA registran {n} incidentes con conducción autónoma (ADS).",
        "accidents_section": "Evolución mensual de accidentes",
        "accidents_csv": "Descargar CSV (mes, nivel, incidentes)",
        "accidents_caption_level": "Incidentes mensuales notificados a la NHTSA con {level}",
        "accidents_chart_aria": "Gráfica de barras: incidentes mensuales notificados a la NHTSA con conducción asistida (ADAS) frente a conducción autónoma (ADS). Los mismos datos están en la tabla siguiente.",
        "accidents_table_caption": "Incidentes mensuales notificados a la NHTSA con conducción asistida (ADAS) y con conducción autónoma (ADS)",
        "accidents_empty": "Sin datos todavía.",
        "accidents_source": "Fuente: informes de incidentes SGO de la NHTSA",
        "liability_title": "Responsabilidad legal en accidentes de conducción autónoma",
        "liability_lead": "Quién responde si hay un accidente, según el nivel SAE y la norma de cada país o jurisdicción.",
        "liability_place": "País o jurisdicción",
        "liability_levels": "Niveles SAE",
        "liability_party": "Responsable legal",
        "liability_rules": "Normas y fuentes oficiales",
        "liability_caption": "Responsable legal por país o jurisdicción y nivel SAE",
        "calendar_event": "Hito",
        "calendar_region": "Región",
        "calendar_estado": "Estado",
        "levels_title": "Niveles SAE de conducción autónoma (0 a 5)",
        "levels_lead": "La escala SAE indica cuánto conduce el coche y cuánto tiene que hacer la persona. De 0 a 5, cada nivel añade autonomía.",
        "levels_level": "Nivel",
        "levels_example": "Ejemplo",
        "levels_law": "Qué exige la ley",
        "levels": (
            ("0", "Sin automatización", "El conductor hace todo: acelerar, frenar y girar.", "Un coche sin ningún asistente.", "La ley no regula ningún sistema automatizado."),
            ("1", "Asistencia simple", "El coche ayuda en una tarea: avisar de salida de carril o mantener la velocidad.", "Control de crucero adaptativo o aviso de cambio de carril.", "El conductor vigila siempre y responde de todo."),
            ("2", "Asistencia parcial", "El coche acelera, frena y gira solo en algunos casos, pero el conductor debe vigilar y retomar el control.", "Ayuda a la conducción en un atasco de autopista.", "Regulado (UNECE R79, R157 y R171): el conductor responde."),
            ("3", "Conducción condicional", "El coche conduce solo en una zona o condición concreta y avisa cuando hay que volver a conducir.", "Tráfico lento en autopista con sistema de nivel 3 aprobado.", "Solo con homologación (UNECE R157 y Reg. UE 2022/1426): responde el fabricante mientras conduce el sistema."),
            ("4", "Conducción alta", "El coche conduce solo en zonas o servicios definidos, sin conductor a bordo.", "Robotaxi en una zona autorizada de California o China.", "Requiere permiso o autorización nacional: responde el operador."),
            ("5", "Conducción total", "El coche conduce en cualquier carretera y condición que una persona.", "Ningún coche a la venta hoy: solo prototipos.", "Ninguna ley lo permite hoy; la responsabilidad no está cerrada."),
        ),
        "comparison_title": "Comparativa de conducción autónoma por país",
        "comparison_lead": "Qué es legal hoy en cada país, nivel SAE, robotaxi comercial, responsable legal y caja negra, con filtros por región y nivel.",
        "comparison_region": "Región",
        "comparison_all_regions": "Todas",
        "comparison_sae": "Nivel SAE",
        "comparison_all_sae": "Todos",
        "comparison_filter": "Filtrar",
        "comparison_country": "País",
        "comparison_legal": "Qué es legal hoy",
        "comparison_robotaxi": "Robotaxi comercial",
        "comparison_liability": "Responsable legal",
        "comparison_blackbox": "Caja negra (DSSAD)",
        "comparison_source": "Fuente oficial",
        "comparison_caption": "Comparativa de regulación de conducción autónoma por país",
        "comparison_empty": "Ningún país coincide con esos filtros.",
        "comparison_regions": {"EU": "Europa", "ASIA": "Asia", "US": "EEUU"},
        "faq_title": "Preguntas frecuentes",
        "faq_lead": "Respuestas directas, con enlace a los datos y a la norma oficial de cada afirmación.",
        "faq": (
            ("¿Son seguros los coches autónomos?", "No hay una cifra oficial que compare accidentes evitados frente a una persona. La NHTSA publica los incidentes notificados de sistemas de asistencia (ADAS) y de conducción autónoma (ADS), con su fecha y su fuente; puedes ver la evolución mensual en <a href=\"/es/accidentes/\">Accidentes</a>."),
            ("¿Dónde hay robotaxis en funcionamiento?", "Solo en zonas y servicios autorizados. En el <a href=\"/es/mapa/\">mapa por país</a> figuran con robotaxi comercial China, Estados Unidos (California) y Emiratos Árabes Unidos; en el resto se permiten pruebas o hay normas sin vehículo autorizado."),
            ("¿Cuándo se podrán comprar coches autónomos?", "Hoy no hay ningún coche de nivel 5 a la venta: solo prototipos. Los niveles 3 y 4 dependen de homologación o permisos y funcionan solo en condiciones o zonas autorizadas. La <a href=\"/es/niveles/\">guía de niveles SAE</a> explica cada nivel y qué exige la ley."),
            ("¿Quién responde si hay un accidente?", "Depende del nivel SAE y de la norma de cada país: en nivel 2 responde el conductor; en nivel 3, el fabricante mientras conduce el sistema; en nivel 4, el operador autorizado. Está detallado en <a href=\"/es/responsabilidad/\">Responsabilidad</a>."),
            ("¿Qué es legal hoy en cada país?", "La <a href=\"/es/comparativa/\">comparativa por país</a> reúne qué es legal hoy, el nivel SAE, el robotaxi comercial y el responsable legal, con enlace a la fuente oficial de cada dato."),
            ("¿Qué significa cada sigla?", "El <a href=\"/es/glosario/\">glosario</a> explica en lenguaje sencillo SAE, ODD, ADS, ALKS, DCAS, MRM y DSSAD."),
        ),
        "glossary_title": "Glosario de conducción autónoma",
        "glossary_lead": "Siglas habituales explicadas para cualquier persona.",
        "glossary": (
            ("ADAS", "Sistemas avanzados de ayuda a la conducción: asisten al conductor (por ejemplo, mantener el carril o la velocidad), pero la persona sigue vigilando y conduce."),
            ("ADS", "Sistema de conducción automatizada: el coche conduce solo en las condiciones para las que está diseñado; corresponde a los niveles 3, 4 y 5 de la escala SAE."),
            ("ALKS", "Sistema de mantenimiento de carril automatizado: un sistema de nivel 3 homologado (UNECE R157) que conduce en condiciones definidas y avisa para que la persona retome el control."),
            ("DCAS", "Sistemas de asistencia al control del conductor: sistemas de nivel 2 (UNECE R171) que ayudan a dirigir y mantener el coche en su carril."),
            ("DSSAD", "Sistema de almacenamiento de datos de conducción automatizada: la «caja negra» que registra qué hacía el sistema y quién estaba al mando."),
            ("MRM", "Maniobra de riesgo mínimo: lo que hace el sistema para detenerse de forma segura si la persona no retoma el control a tiempo."),
            ("ODD", "Dominio de diseño operativo: carreteras, clima, velocidad y zonas concretas en las que el sistema está diseñado para funcionar."),
            ("SAE", "Sociedad de Ingenieros de Automoción (SAE International): define la escala de niveles 0 a 5 que mide cuánto conduce el coche y cuánto hace la persona."),
        ),
        "footer": "AutoDrive Atlas — datos abiertos con fuentes oficiales.",
        "entries": "Elementos del catálogo",
        "home_intro": "Depende del país: en unos ya hay normas en vigor, siempre con condiciones, y en otros solo se permite en pruebas. Busca el tuyo en la tabla.",
        "home_answers": {"in_force": "Norma en vigor, con condiciones", "pilot": "Solo en pruebas", "adopted": "Norma aprobada, aún sin aplicar", "framework": "Hay ley, pero ningún coche autorizado", "unconfirmed": "Sin confirmar", "none": "sin dato"},
        "home_countries": {"DE": "Alemania", "UK": "Reino Unido", "ES": "España", "FR": "Francia", "JP": "Japón", "CN": "China", "KR": "Corea del Sur", "SG": "Singapur", "US-CA": "California"},
        "home_levels": (("L3", "El coche conduce solo en algunos tramos, pero tienes que poder retomar el volante."), ("L4", "No hace falta conductor, pero solo en zonas o condiciones concretas."), ("L5", "Conduce solo en cualquier sitio, sin conductor.")),
        "home_levels_title": "Qué significa cada nivel",
        "home_regions": {"europe": "Europa", "asia": "Asia", "us": "EEUU"},
        "home_region": "País",
        "home_answer": "¿Puede conducir solo?",
        "home_level": "Niveles que cubre",
        "home_official_source": "Fuente oficial verificada",
        "home_source": "Fuente oficial",
        "country_region": "Región",
        "country_sae_level": "Nivel SAE vigente",
        "country_rules": "Normas y fuentes oficiales",
        "back_to_countries": "Volver al listado de países",
        "nav_label": "Navegación",
        "home_updated": "actualizado",
        "home_region_empty": "Sin registros en el catálogo.",
        "home_monthly_title": "Cifra del mes",
        "home_monthly_link": "Ver el dato del mes para compartir",
        "monthly_empty": "Sin cifra del mes disponible.",
        "version": "Versión",
        "overall": "Estado general",
        "updated": "Actualizado",
        "source": "Fuente",
        "last_verification": "Última verificación",
        "state": "Estado",
        "states": status.STATE_LABELS,
    },
    "en": {
        "home_title": "Can a car drive itself in my country today?",
        "status_title": "Source status — AutoDrive Atlas",
        "nav": '<a href="/en/">Home</a> · <a href="/en/estado/">Status</a> · <a href="/en/map/">Map</a> · <a href="/en/comparison/">Comparison</a> · <a href="/en/levels/">SAE levels</a> · <a href="/en/accidents/">Accidents</a> · <a href="/en/liability/">Liability</a> · <a href="/en/2027/">2027 calendar</a> · <a href="/en/comparator/">Comparator</a> · <a href="/en/faq/">Frequently asked questions</a> · <a href="/en/glossary/">Glossary</a>',
        "comparador_title": "Private car vs. robotaxi vs. public transport",
        "map_title": "Robotaxi and self-driving map by country",
        "map_country": "Country",
        "map_level": "Legal level",
        "map_robotaxi": "Commercial robotaxi",
        "map_liability": "Responsible party",
        "map_source": "Official source",
        "map_caption": "Map countries: legal level, commercial robotaxi, responsible party and official source",
        "map_legend": "Colours by SAE level (L2+, L3, L4); countries with a commercial robotaxi carry a dark outline. The responsible party is shown by SAE level.",
        "map_card_hint": "Select a country on the map, or focus it with the keyboard (Tab and arrow keys), to see its details.",
        "search_label": "Is it legal in my country?",
        "search_placeholder": "Type a country name",
        "search_button": "Search",
        "no_results": "No country matches your search.",
        "easy_read": "Easy Read",
        "easy_read_exit": "Leave Easy Read",
        "easy_legend": "Traffic light: green allowed · amber trials only · red not allowed.",
        "verified_seal": "Verified source",
        "checked_on": "Checked",
        "no_data": "no data",
        "comparador_source": "Source",
        "unconfirmed": "unconfirmed",
        "calendar_title": "2027 regulatory calendar",
        "calendar_status": {"confirmado": "confirmed", "previsto": "expected"},
        "calendar_source": "Source",
        "calendar_date": "Date",
        "accidents_title": "Crashes involving assisted driving (ADAS) and autonomous driving (ADS)",
        "accidents_adas": "Assisted driving (ADAS)",
        "accidents_ads": "Autonomous driving (ADS)",
        "accidents_month": "Month",
        "accidents_lead": "Crashes reported to NHTSA in its SGO reports, split by automation level.",
        "accidents_totals": "NHTSA SGO reports record {adas} crashes involving assisted driving (ADAS) and {ads} involving autonomous driving (ADS).",
        "accidents_totals_adas": "NHTSA SGO reports record {n} crashes involving assisted driving (ADAS).",
        "accidents_totals_ads": "NHTSA SGO reports record {n} crashes involving autonomous driving (ADS).",
        "accidents_section": "Monthly crash trend",
        "accidents_csv": "Download CSV (month, level, incidents)",
        "accidents_caption_level": "Monthly crashes reported to NHTSA involving {level}",
        "accidents_chart_aria": "Bar chart: monthly crashes reported to NHTSA involving assisted driving (ADAS) versus autonomous driving (ADS). The same figures are in the table below.",
        "accidents_table_caption": "Monthly crashes reported to NHTSA involving assisted driving (ADAS) and autonomous driving (ADS)",
        "accidents_empty": "No data yet.",
        "accidents_source": "Source: NHTSA SGO incident reports",
        "liability_title": "Legal liability in autonomous driving crashes",
        "liability_lead": "Who is liable after a crash, by SAE level and by each country's or jurisdiction's rules.",
        "liability_place": "Country or jurisdiction",
        "liability_levels": "SAE levels",
        "liability_party": "Responsible party",
        "liability_rules": "Rules and official sources",
        "liability_caption": "Responsible party by country or jurisdiction and SAE level",
        "calendar_event": "Milestone",
        "calendar_region": "Region",
        "calendar_estado": "Status",
        "levels_title": "SAE self-driving levels (0 to 5)",
        "levels_lead": "The SAE scale shows how much the car drives and how much the person must do. From 0 to 5, each level adds autonomy.",
        "levels_level": "Level",
        "levels_example": "Example",
        "levels_law": "What the law requires",
        "levels": (
            ("0", "No automation", "The driver does everything: accelerate, brake and steer.", "A car with no driving assistance.", "No automated system is regulated."),
            ("1", "Driver assistance", "The car helps with one task: warn about lane departure or keep a set speed.", "Adaptive cruise control or lane-departure warning.", "The driver always supervises and is fully liable."),
            ("2", "Partial driving automation", "The car accelerates, brakes and steers on its own in some cases, but the driver must supervise and take back control.", "Driving assistance in a motorway traffic jam.", "Regulated (UNECE R79, R157 and R171): the driver is liable."),
            ("3", "Conditional driving automation", "The car drives itself in a specific area or condition and tells the driver to take back control.", "Slow motorway traffic with an approved level 3 system.", "Only with type approval (UNECE R157 and EU Reg. 2022/1426): the manufacturer is liable while the system drives."),
            ("4", "High driving automation", "The car drives itself in defined areas or services, with no driver on board.", "Robotaxi in an authorised area of California or China.", "Requires a national permit or authorisation: the operator is liable."),
            ("5", "Full driving automation", "The car drives anywhere and in any conditions a person can.", "No car on sale today: prototypes only.", "No law allows it today; liability is not settled."),
        ),
        "comparison_title": "Self-driving comparison by country",
        "comparison_lead": "What is legal today in each country, SAE level, commercial robotaxi, legal liability and black box, with filters by region and level.",
        "comparison_region": "Region",
        "comparison_all_regions": "All",
        "comparison_sae": "SAE level",
        "comparison_all_sae": "All",
        "comparison_filter": "Filter",
        "comparison_country": "Country",
        "comparison_legal": "What is legal today",
        "comparison_robotaxi": "Commercial robotaxi",
        "comparison_liability": "Responsible party",
        "comparison_blackbox": "Black box (DSSAD)",
        "comparison_source": "Official source",
        "comparison_caption": "Self-driving regulation comparison by country",
        "comparison_empty": "No country matches those filters.",
        "comparison_regions": {"EU": "Europe", "ASIA": "Asia", "US": "US"},
        "faq_title": "Frequently asked questions",
        "faq_lead": "Direct answers, with links to the data and to the official rule behind each statement.",
        "faq": (
            ("Are self-driving cars safer than humans?", "There is no official figure comparing crashes avoided against a human driver. NHTSA publishes reported crashes involving assisted driving (ADAS) and autonomous driving (ADS), with their date and source; see the monthly trend in <a href=\"/en/accidents/\">Accidents</a>."),
            ("Where do robotaxis operate today?", "Only in authorised areas and services. The <a href=\"/en/map/\">country map</a> marks China, the United States (California) and the United Arab Emirates as having a commercial robotaxi; elsewhere there are trials or rules without an authorised vehicle."),
            ("When can I buy a self-driving car?", "No level 5 car is on sale today: prototypes only. Levels 3 and 4 require type approval or permits and only work in authorised conditions or areas. The <a href=\"/en/levels/\">SAE levels guide</a> explains each level and what the law requires."),
            ("Who is liable after a crash?", "It depends on the SAE level and each country's rules: at level 2 the driver is liable; at level 3, the manufacturer while the system drives; at level 4, the authorised operator. See <a href=\"/en/liability/\">Liability</a>."),
            ("What is legal in each country today?", "The <a href=\"/en/comparison/\">country comparison</a> gathers what is legal today, the SAE level, the commercial robotaxi and the responsible party, with a link to the official source for each fact."),
            ("What does each acronym mean?", "The <a href=\"/en/glossary/\">glossary</a> explains SAE, ODD, ADS, ALKS, DCAS, MRM and DSSAD in plain language."),
        ),
        "glossary_title": "Self-driving glossary",
        "glossary_lead": "Common acronyms explained in plain language.",
        "glossary": (
            ("ADAS", "Advanced driver assistance systems: they help the driver (for example, keeping the lane or speed), but the person still supervises and drives."),
            ("ADS", "Automated driving system: the car drives itself in the conditions it was designed for; covers levels 3, 4 and 5 on the SAE scale."),
            ("ALKS", "Automated lane keeping system: an approved level 3 system (UNECE R157) that drives in defined conditions and asks the person to take back control."),
            ("DCAS", "Driver control assistance systems: level 2 systems (UNECE R171) that help steer and keep the car in its lane."),
            ("DSSAD", "Data storage system for automated driving: the black box that records what the system was doing and who was in control."),
            ("MRM", "Minimal risk manoeuvre: what the system does to stop safely if the person does not take back control in time."),
            ("ODD", "Operational design domain: the roads, weather, speeds and areas where the system is designed to operate."),
            ("SAE", "Society of Automotive Engineers (SAE International): defines the 0 to 5 scale for how much the car drives and how much the person must do."),
        ),
        "footer": "AutoDrive Atlas — open data from official sources.",
        "entries": "Catalog entries",
        "home_intro": "It depends on the country: some already have rules in force, always with conditions, and others only allow trials. Find yours in the table.",
        "home_answers": {"in_force": "Rules in force, with conditions", "pilot": "Trials only", "adopted": "Adopted, not yet applied", "framework": "There is a law, but no authorised car", "unconfirmed": "Unconfirmed", "none": "no data"},
        "home_countries": {"DE": "Germany", "UK": "United Kingdom", "ES": "Spain", "FR": "France", "JP": "Japan", "CN": "China", "KR": "South Korea", "SG": "Singapore", "US-CA": "California"},
        "home_levels": (("L3", "The car drives itself on some stretches, but you must be able to take the wheel back."), ("L4", "No driver needed, but only in specific areas or conditions."), ("L5", "Drives itself anywhere, with no driver.")),
        "home_levels_title": "What each level means",
        "home_regions": {"europe": "Europe", "asia": "Asia", "us": "US"},
        "home_region": "Country",
        "home_answer": "Can it drive on its own?",
        "home_level": "Levels covered",
        "home_official_source": "Verified official source",
        "home_source": "Official source",
        "country_region": "Region",
        "country_sae_level": "SAE level in force",
        "country_rules": "Rules and official sources",
        "back_to_countries": "Back to the country list",
        "nav_label": "Navigation",
        "home_updated": "updated",
        "home_region_empty": "No catalog records yet.",
        "home_monthly_title": "Monthly figure",
        "home_monthly_link": "See the shareable monthly figure",
        "monthly_empty": "No monthly figure available.",
        "version": "Version",
        "overall": "Overall status",
        "updated": "Updated",
        "source": "Source",
        "last_verification": "Last verification",
        "state": "State",
        "states": {
            "ok": "ok",
            "stale": "stale freshness",
            "down": "source down",
            "unknown": "unchecked",
        },
    },
}
STYLE = """<style>
body { font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; color: #111; }
header, footer { border-bottom: 1px solid #ccc; margin-bottom: 1rem; padding-bottom: .5rem; }
footer { border-top: 1px solid #ccc; border-bottom: 0; margin-top: 1rem; padding-top: .5rem; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #ccc; padding: .4rem .6rem; text-align: left; font-size: .95rem; }
/* Native CSS: @layer, @container, light-dark() and @view-transition. */
@layer tokens, base, components;
@layer base {
  :where(a, button, input, select, summary, [tabindex]):focus-visible { outline: 3px solid light-dark(#1f5fbf, #74abf2); outline-offset: 3px; box-shadow: 0 0 0 5px light-dark(rgba(31,95,191,.25), rgba(116,171,242,.32)); }
  .seal-pop { background: light-dark(#ffffff, #131a22); color: light-dark(#0f1720, #e7edf3); border: 1px solid light-dark(#c3cbd5, #384656); border-radius: 8px; padding: 12px 14px; max-width: min(90vw, 420px); box-shadow: 0 12px 32px rgba(15,23,32,.18); }
  .seal-pop strong, .seal-pop span, .seal-pop a { display: block; margin: 2px 0; }
  .semaforo { display: inline-block; width: 12px; height: 12px; border-radius: 50%; margin-right: 6px; vertical-align: middle; }
  .semaforo-verde { background: #11703f; }
  .semaforo-amarillo { background: #b7791f; }
  .semaforo-rojo { background: #b42318; }
  .semaforo-neutro { background: light-dark(#4b5665, #aab6c3); }
  .search { container-type: inline-size; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 16px 0; }
  .search label { font-weight: 600; }
  .search input { min-height: 44px; padding: 0 10px; border: 1px solid var(--border-strong, #c3cbd5); border-radius: 6px; background: light-dark(#ffffff, #19212b); color: inherit; font: inherit; flex: 1 1 220px; }
  .search button, .seal, .easy-read-toggle { min-height: 44px; min-width: 44px; padding: 0 12px; border: 1px solid var(--border-strong, #c3cbd5); border-radius: 6px; background: light-dark(#ffffff, #19212b); color: inherit; font: 500 13px system-ui, sans-serif; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; }
  @container (max-width: 420px) { .search button { width: 100%; } }
}
@view-transition { navigation: auto; }
@media (prefers-contrast: more) {
  :root { --border: #000; --border-strong: #000; --text: #000; --text-2: #000; --text-3: #000; }
  a { text-decoration: underline; }
  :focus-visible { outline: 3px solid #000 !important; box-shadow: 0 0 0 5px #ff0 !important; }
  .seal, .search input, .search button { border: 2px solid #000; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; }
  ::view-transition-group(*), ::view-transition-old(*), ::view-transition-new(*) { animation: none !important; }
}
</style>"""

HOME_STYLE = """<style>
:root {
  color-scheme: light;
  --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI Variable Text", "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: ui-monospace, "Cascadia Mono", "SF Mono", Menlo, Consolas, "Liberation Mono", monospace;
  --bg: #f5f6f8; --surface: #ffffff; --surface-2: #f1f3f6; --surface-3: #e8ebf0;
  --border: #dde2e8; --border-strong: #c3cbd5;
  --text: #0f1720; --text-2: #435061; --text-3: #5f6b7a;
  --accent: #1f5fbf; --accent-hover: #1a51a2; --accent-soft: #edf2fa; --accent-deco: #2a78d6;
  --accent-text: #ffffff;
  --ok: #11703f; --ok-bg: #e5f4eb;
  --warn: #855400; --warn-bg: #fcf1d7;
  --bad: #b42318; --bad-bg: #fdeceb;
  --neutral: #4b5665; --neutral-bg: #eceff3;
  --focus: var(--accent);
  --cat-1: #2563eb; --cat-2: #ea580c; --cat-3: #059669;
  --radius-sm: 6px; --gutter: clamp(16px, 3vw, 32px);
  --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px; --space-5: 24px; --space-6: 32px;
  --fs-xs: 12px; --fs-sm: 12.5px; --fs-table: 13px; --fs-base: 15px; --fs-h2: 18px;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --bg: #0c1016; --surface: #131a22; --surface-2: #19212b; --surface-3: #212b37;
    --border: #273240; --border-strong: #384656;
    --text: #e7edf3; --text-2: #aab6c3; --text-3: #8b98a7;
    --accent: #5b9cf0; --accent-hover: #74abf2; --accent-soft: rgba(91,156,240,.14);
    --accent-text: #0b1420;
    --ok: #57c98f; --ok-bg: rgba(87,201,143,.13);
    --warn: #e3b448; --warn-bg: rgba(227,180,72,.13);
    --bad: #f47b72; --bad-bg: rgba(244,123,114,.13);
    --neutral: #aab6c3; --neutral-bg: rgba(170,182,195,.12);
    --cat-1: #60a5fa; --cat-2: #fb923c; --cat-3: #34d399;
  }
}
* { box-sizing: border-box; }
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
body { font: var(--fs-base)/1.6 var(--font-sans); margin: 0 auto; max-width: 1200px; padding: 24px var(--gutter) 48px; background: var(--bg); color: var(--text); }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
:focus-visible { outline: 3px solid var(--focus); outline-offset: 3px; box-shadow: 0 0 0 5px var(--accent-soft); }
header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-2); border-bottom: 1px solid var(--border); padding-bottom: var(--space-3); margin-bottom: var(--space-5); }
nav { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1); }
nav a { padding: 7px 10px; color: var(--text-2); border-radius: var(--radius-sm); font-weight: 500; }
nav a:hover { background: var(--surface-2); text-decoration: none; }
nav a[aria-current="page"], nav a[aria-current="true"] { background: var(--surface-3); color: var(--text); }
.lang-switch { border: 1px solid var(--border); border-radius: var(--radius-sm); padding: 2px; }
h1 { font-size: clamp(22px, 1.4vw + 16px, 30px); line-height: 1.2; letter-spacing: -0.02em; text-wrap: balance; margin: 0 0 var(--space-3); }
h2 { font-size: var(--fs-h2); line-height: 1.3; margin: var(--space-6) 0 var(--space-3); }
p { margin: 0 0 var(--space-3); }
.lead { color: var(--text-2); max-width: 68ch; }
.table-wrap { overflow-x: auto; max-width: 100%; margin: var(--space-4) 0 var(--space-5); }
.countries-grid { display: grid; grid-template-columns: minmax(0, 1fr); width: 100%; max-width: 760px; }
.countries-grid .search { margin: 0 0 var(--space-4); }
.countries-grid .table-wrap { margin-top: 0; }
.countries-grid table { max-width: none; }
.country-facts { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: var(--space-1) var(--space-4); margin: 0 0 var(--space-5); font-size: var(--fs-table); }
.country-facts dt { color: var(--text-3); font-weight: 600; }
.country-facts dd { margin: 0; }
.world-map { display: block; width: 100%; height: auto; }
.map-table { max-width: none; }
table { width: 100%; max-width: 760px; border-collapse: collapse; font-size: var(--fs-table); }
th, td { padding: 9px 14px; border: 0; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }
th { background: var(--surface-2); color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; white-space: nowrap; }
tbody tr:hover td { background: var(--surface-2); }
.chip { display: inline-flex; align-items: center; gap: 6px; padding: 2px 8px; border-radius: 999px; font-size: var(--fs-xs); font-weight: 500; line-height: 18px; color: var(--neutral); background: var(--neutral-bg); white-space: nowrap; }
.chip::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.chip.ok { color: var(--ok); background: var(--ok-bg); }
.chip.warn { color: var(--warn); background: var(--warn-bg); }
.chip.warn::before { border-radius: 1px; transform: rotate(45deg); }
.chip.bad { color: var(--bad); background: var(--bad-bg); }
.chip.bad::before { border-radius: 1px; }
.chip.neutral { background: transparent; border: 1.5px solid currentColor; }
.chip.neutral::before { display: none; }
section.region { border-top: 1px solid var(--border); padding-top: var(--space-4); }
section.region h2 { margin-top: 0; display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.answers .group th { background: transparent; color: var(--text); font-size: var(--fs-base); padding-top: var(--space-5); }
.answers tbody th { background: transparent; color: var(--text); font-size: var(--fs-table); }
.levels { display: grid; grid-template-columns: max-content 1fr; gap: var(--space-2) var(--space-4); margin: 0 0 var(--space-6); max-width: 68ch; }
.levels dt { font-weight: 600; }
.levels dd { margin: 0; color: var(--text-2); }
.entries { list-style: none; padding: 0; margin: 0; }
.entries li { padding: var(--space-3) 0; border-bottom: 1px solid var(--border); }
.entries li:last-child { border-bottom: 0; }
.cell-label { display: none; }
.fresh { display: block; margin-top: var(--space-1); color: var(--text-3); font-size: var(--fs-sm); }
a.fresh { text-decoration: underline; text-underline-offset: 2px; }
.fresh strong { color: var(--text-2); }
.monthly { border-top: 1px solid var(--border); margin-top: var(--space-6); padding-top: var(--space-4); }
footer { border-top: 1px solid var(--border); color: var(--text-3); font-size: var(--fs-xs); margin-top: var(--space-6); padding: 14px var(--gutter); }
@media (pointer: coarse) { nav a, button, .seal, .search input, .search button, .easy-read-toggle { min-height: 44px; min-width: 44px; display: inline-flex; align-items: center; justify-content: center; } }
@media (max-width: 760px) {
  body { padding-top: 16px; }
  th, td { padding: 8px 10px; }
  .answers .chip { white-space: normal; border-radius: var(--radius-sm); }
  .stack table, .stack tbody, .stack tr, .stack th, .stack td { display: block; width: auto; max-width: none; }
  .stack thead { display: none; }
  .stack tr { border-bottom: 1px solid var(--border); padding: var(--space-3) 0; }
  .stack th, .stack td { border: 0; padding: 2px 0; text-align: left; white-space: normal; background: transparent; }
  .stack tbody tr:hover td { background: transparent; }
  .stack .cell-label { display: block; font-size: var(--fs-xs); font-weight: 600; color: var(--text-3); }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }
@media print { header, footer, .lang-switch { display: none; } body { color: #000; background: #fff; } }
</style>"""

MAP_STYLE = """<style>
.world-map path[data-country] { cursor: pointer; }
.world-map path[data-country]:focus-visible { outline: 3px solid var(--focus); outline-offset: 3px; }
.map-card { background: var(--surface); border: 1px solid var(--border-strong); border-radius: var(--radius-sm); margin: var(--space-4) 0; padding: var(--space-3) var(--space-4); container-type: inline-size; }
@container (max-width: 420px) { .map-card dl { grid-template-columns: 1fr; } }
.map-card p { margin: 0; color: var(--text-3); font-size: var(--fs-sm); }
.map-card strong { display: block; font-size: var(--fs-h2); }
.map-card dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: var(--space-1) var(--space-4); margin: var(--space-2) 0 0; font-size: var(--fs-table); }
.map-card dt { color: var(--text-3); font-weight: 600; }
.map-card dd { margin: 0; }
</style>"""

# Vanilla JS, no dependencies: it only reads the data-* attributes already in the SVG.
MAP_SCRIPT = """<script>
(function () {
  var card = document.getElementById("map-card");
  if (!card) return;
  var paises = document.querySelectorAll(".world-map path[data-country]");
  if (!paises.length) return;
  var sinMovimiento = window.matchMedia("(prefers-reduced-motion: reduce)");
  function etiqueta(campo) { return card.getAttribute("data-label-" + campo) || ""; }
  function fila(dl, campo, valor) {
    var dt = document.createElement("dt");
    dt.textContent = etiqueta(campo);
    var dd = document.createElement("dd");
    dd.textContent = valor;
    dl.appendChild(dt);
    dl.appendChild(dd);
  }
  function mostrar(path) {
    var datos = path.dataset;
    var dl = document.createElement("dl");
    fila(dl, "nivel", datos.nivel);
    fila(dl, "robotaxis", datos.robotaxis);
    fila(dl, "responsable", datos.responsable);
    var dt = document.createElement("dt");
    dt.textContent = etiqueta("fuente");
    var dd = document.createElement("dd");
    var enlace = document.createElement("a");
    enlace.setAttribute("href", datos.fuente);
    enlace.textContent = datos.fuente.split("/")[2] || datos.fuente;
    dd.appendChild(enlace);
    dl.appendChild(dt);
    dl.appendChild(dd);
    var nombre = document.createElement("strong");
    nombre.textContent = datos.country;
    card.textContent = "";
    card.appendChild(nombre);
    card.appendChild(dl);
    card.scrollIntoView({ block: "nearest", behavior: sinMovimiento.matches ? "auto" : "smooth" });
  }
  Array.prototype.forEach.call(paises, function (path, indice) {
    path.addEventListener("click", function () { mostrar(path); });
    path.addEventListener("keydown", function (evento) {
      var tecla = evento.key;
      if (tecla === "Enter" || tecla === " " || tecla === "Spacebar") {
        evento.preventDefault();
        mostrar(path);
      } else if (tecla === "ArrowRight" || tecla === "ArrowDown") {
        evento.preventDefault();
        paises[(indice + 1) % paises.length].focus();
      } else if (tecla === "ArrowLeft" || tecla === "ArrowUp") {
        evento.preventDefault();
        paises[(indice + paises.length - 1) % paises.length].focus();
      }
    });
  });
  var buscador = document.querySelector('.search input[name="q"]');
  if (buscador) {
    var normalizar = function (texto) {
      return (texto || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    };
    var filtrar = function () {
      var q = normalizar(buscador.value);
      var filas = document.querySelectorAll(".map-table tbody tr");
      Array.prototype.forEach.call(filas, function (fila) {
        fila.hidden = Boolean(q) && normalizar(fila.textContent).indexOf(q) === -1;
      });
      Array.prototype.forEach.call(paises, function (path) {
        path.style.display = !q || normalizar(path.dataset.country).indexOf(q) !== -1 ? "" : "none";
      });
    };
    buscador.addEventListener("input", filtrar);
  }
})();
</script>"""

HOME_SEARCH_SCRIPT = """<script>
(function () {
  var buscador = document.querySelector('.search input[name="q"]');
  if (!buscador) return;
  var normalizar = function (texto) {
    return (texto || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  };
  var filtrar = function () {
    var q = normalizar(buscador.value);
    var filas = document.querySelectorAll(".answers tbody tr:not(.group)");
    Array.prototype.forEach.call(filas, function (fila) {
      fila.hidden = Boolean(q) && normalizar(fila.textContent).indexOf(q) === -1;
    });
    var items = document.querySelectorAll(".entries li");
    Array.prototype.forEach.call(items, function (item) {
      item.hidden = Boolean(q) && normalizar(item.textContent).indexOf(q) === -1;
    });
  };
  buscador.addEventListener("input", filtrar);
})();
</script>"""


def page_paths(key: str) -> dict[str, str]:
    for page in PAGES:
        if page["key"] == key:
            return page
    raise KeyError(key)


def country_paths(iso: str) -> dict[str, str]:
    spec = COUNTRY_FICHAS[iso]
    return {lang: f"{REGION_PREFIX[lang][spec['region']]}{spec[lang]}/" for lang in ("es", "en")}


def absolute_url(path: str) -> str:
    return f"{BASE_URL}{path}"


def hreflang_links(paths: dict[str, str]) -> str:
    return (
        f'<link rel="alternate" hreflang="es" href="{escape(absolute_url(paths["es"]))}">\n'
        f'<link rel="alternate" hreflang="en" href="{escape(absolute_url(paths["en"]))}">\n'
    )


def _norm(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold().strip()


def _matches(query: str, *candidates: str) -> bool:
    if not query:
        return True
    return any(query in _norm(candidate) for candidate in candidates if candidate)


def _verified_seal(
    seal_id: str, organism: str, verified_at: str, url: str, text: dict[str, Any]
) -> str:
    return (
        f'<button type="button" class="seal" popovertarget="{escape(seal_id)}">'
        f"{escape(text['verified_seal'])}</button>"
        f'<div class="seal-pop" id="{escape(seal_id)}" popover>'
        f"<strong>{escape(organism)}</strong>"
        + (
            f"<span>{escape(text['checked_on'])}: "
            f'<time datetime="{escape(verified_at)}">{escape(_iso_date(verified_at))}</time></span>'
            if verified_at
            else f"<span>{escape(text['checked_on'])}: {escape(text['no_data'])}</span>"
        )
        + f'<a href="{escape(url)}">{escape(url)}</a></div>'
    )


def _search_form(action: str, text: dict[str, Any], q: str = "", easy_read: bool = False) -> str:
    hidden = '<input type="hidden" name="lectura-facil" value="1">' if easy_read else ""
    return (
        f'<form class="search" role="search" method="get" action="{escape(action)}">'
        f'<label for="q">{escape(text["search_label"])}</label>'
        f'<input id="q" name="q" type="search" value="{escape(q)}" '
        f'placeholder="{escape(text["search_placeholder"])}" autocomplete="off">'
        f'{hidden}<button type="submit">{escape(text["search_button"])}</button></form>'
    )


def render_page(
    *,
    title: str,
    body: str,
    lang: str = "es",
    paths: dict[str, str] | None = None,
    extra_style: str = "",
    easy_read: bool = False,
) -> str:
    """Common layout shared by every SSR page in both languages."""
    text = TEXT[lang]
    nav = text["nav"]
    if easy_read:
        nav = nav.replace(">Niveles SAE<", ">Niveles<").replace(">SAE levels<", ">Levels<")
    if paths is None:
        paths = page_paths("home")
    es_current = ' aria-current="page"' if lang == "es" else ""
    en_current = ' aria-current="page"' if lang == "en" else ""
    lang_switch = (
        '<nav class="lang-switch" aria-label="Idioma / Language">'
        f'<a href="{escape(paths["es"])}" hreflang="es" lang="es"{es_current}>ES</a>'
        f'<a href="{escape(paths["en"])}" hreflang="en" lang="en"{en_current}>EN</a></nav>'
    )
    toggle_href = f"{paths[lang]}?lectura-facil={'0' if easy_read else '1'}"
    easy_link = (
        f'<a class="easy-read-toggle" href="{escape(toggle_href)}">'
        f"{escape(text['easy_read_exit'] if easy_read else text['easy_read'])}</a>"
    )
    return (
        "<!doctype html>\n"
        f'<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n{STYLE}{extra_style}\n{hreflang_links(paths)}</head>\n<body>\n"
        f"<header><nav aria-label=\"{text['nav_label']}\">{nav}</nav>"
        f"<div class=\"header-tools\">{easy_link}{lang_switch}</div></header>\n"
        f"<main>\n<h1>{escape(title)}</h1>\n{body}\n</main>\n"
        f"<footer>{text['footer']}</footer>\n"
        "</body>\n</html>\n"
    )


def _country_answer(entries: tuple[Any, ...]) -> str:
    """Strongest status a country has; an unverified record never counts as an answer."""
    if not entries:
        return "none"
    statuses = {entry.payload.status for entry in entries if entry.provenance.verificado}
    return next((status for status in ANSWER_PRIORITY if status in statuses), "unconfirmed")


def _chip(answer: str, text: dict[str, Any], easy: bool = False) -> str:
    labels = EASY_ANSWERS["es"] if text is TEXT["es"] else EASY_ANSWERS["en"]
    label = labels[answer] if easy else text["home_answers"][answer]
    return (
        f'<span class="chip {ANSWER_CHIPS.get(answer, "neutral")}">'
        f"{escape(label)}</span>"
    )


def _semaforo(answer: str, text: dict[str, Any]) -> str:
    color = {"in_force": "verde", "pilot": "amarillo", "adopted": "rojo", "framework": "rojo"}.get(
        answer, "neutro"
    )
    if answer == "none":
        aviso = text["no_data"]
    elif answer == "unconfirmed":
        aviso = text["home_answers"]["unconfirmed"]
    else:
        aviso = f"Semáforo {color}"
    return (
        f'<span class="semaforo semaforo-{color}" aria-hidden="true"></span>'
        f'<span class="sr-only">{escape(aviso)}. </span>'
    )


def _region_rows(
    entries: tuple[Any, ...], region: str, text: dict[str, Any], query: str = "", easy: bool = False
) -> str:
    """One row per country; the region keeps a neutral row when it has no country records."""
    rows = []
    region_label = escape(text["home_regions"][region])
    for code, name in text["home_countries"].items():
        iso = HOME_FICHA_ISO.get(code, code)
        if COUNTRY_FICHAS.get(iso, {}).get("region") not in (None, region):
            continue
        aliases = HOME_COUNTRY_ALIASES.get(code, ())
        if query and not _matches(query, name, code, text["home_regions"][region], *aliases):
            continue
        allowed = set(jurisdictions_for_country(code))
        own = tuple(
            e
            for e in entries
            if e.payload.jurisdiction in allowed and e.payload.id not in NOT_A_PERMISSION
        )
        answer = _country_answer(own)
        levels = ", ".join(sorted({level for e in own for level in e.payload.sae_levels}))
        levels = levels or text["no_data"]
        extra = ""
        if query and aliases:
            extra = f'<span class="sr-only"> {escape(" ".join(aliases))}</span>'
        lang = "es" if text is TEXT["es"] else "en"
        name_html = escape(name)
        if iso in COUNTRY_FICHAS:
            name_html = (
                f'<a href="{escape(country_paths(iso)[lang])}">{escape(name)}</a>'
            )
        semaforo = _semaforo(answer, text)
        rows.append(
            f'<tr><th scope="row">{name_html}{extra}{semaforo}</th>'
            f"<td>{_chip(answer, text, easy)}</td>"
            f"<td>{escape(levels)}</td></tr>"
        )
    if not rows:
        if query:
            return ""
        rows.append(
            f'<tr><th scope="row">{region_label}</th>'
            f'<td>{_chip("none", text, easy)}</td><td>{escape(text["no_data"])}</td></tr>'
        )
    return (
        f'<tbody><tr class="group"><th scope="rowgroup" colspan="3">{region_label}</th></tr>'
        f'{"".join(rows)}</tbody>'
    )


def _iso_date(value: str | None) -> str:
    if not value:
        return "—"
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
    return f"{match.group(3)}/{match.group(2)}/{match.group(1)}" if match else value


def _fecha_larga(day: date, lang: str) -> str:
    if lang == "es":
        return f"{day.day:02d}/{day.month:02d}/{day.year}"
    return f"{day.day} {MONTHS_EN[day.month - 1][:3]} {day.year}"


def _rango_texto(start: date, end: date, lang: str) -> str:
    inicio, fin = _fecha_larga(start, lang), _fecha_larga(end, lang)
    if start == end:
        return inicio
    return f"de {inicio} a {fin}" if lang == "es" else f"from {inicio} to {fin}"


def _monthly_sentence(monthly: dict[str, Any] | None, lang: str, text: dict[str, Any]) -> str:
    if not monthly:
        return text["monthly_empty"]
    if monthly.get("texto"):
        return str(monthly["texto"])
    mes = str(monthly.get("mes", ""))
    count = monthly.get("cifras", {}).get("incidentes")
    match = re.fullmatch(r"(\d{4})-(\d{2})", mes)
    if not match or not isinstance(count, int) or not 1 <= int(match.group(2)) <= 12:
        return text["monthly_empty"]
    year, month = int(match.group(1)), int(match.group(2))
    if lang == "es":
        noun = "incidente" if count == 1 else "incidentes"
        return (
            f"En {MONTHS_ES[month - 1]} de {year}, la NHTSA registró {count} {noun} "
            "con conducción automatizada o asistida en sus informes SGO."
        )
    noun = "incident" if count == 1 else "incidents"
    return (
        f"In {MONTHS_EN[month - 1]} {year}, NHTSA recorded {count} {noun} "
        "in its SGO crash reports."
    )


def _entry_matches(entry: Any, lang: str, text: dict[str, Any], query: str) -> bool:
    code = entry.payload.jurisdiction
    return _matches(
        query,
        text["home_countries"].get(code, ""),
        code,
        text["home_regions"][entry.payload.region],
        entry.payload.instrument,
        entry.payload.summary,
        entry.payload.summary_es,
        entry.provenance.authority,
        *HOME_COUNTRY_ALIASES.get(code, ()),
    )


def _entry_item(entry: Any, lang: str, text: dict[str, Any], seal_prefix: str = "seal-home-") -> str:
    summary = (lang == "es" and entry.payload.summary_es) or entry.payload.summary
    if entry.provenance.verificado:
        source_html = " " + _verified_seal(
            f"{seal_prefix}{entry.payload.id}",
            entry.provenance.authority,
            entry.provenance.verified_at,
            entry.provenance.source_url,
            text,
        )
    else:
        source_html = (
            f'<a class="fresh" href="{escape(entry.provenance.source_url)}">'
            f"{escape(text['home_source'])}: <strong>{escape(entry.provenance.authority)}</strong>"
            f" · {escape(text['home_updated'])} "
            f'<time datetime="{escape(entry.provenance.verified_at)}">'
            f"{escape(_iso_date(entry.provenance.verified_at))}</time></a>"
        )
    return (
        f'<li id="{escape(entry.payload.id)}"><strong>{escape(entry.payload.instrument)}</strong>: '
        f"{escape(summary)}"
        + ("" if entry.provenance.verificado else f" <em>{escape(text['unconfirmed'])}</em>")
        + source_html
        + "</li>"
    )


def render_home(
    catalog: Catalog,
    lang: str = "es",
    monthly: dict[str, Any] | None = None,
    q: str = "",
    easy_read: bool = False,
) -> str:
    text = TEXT[lang]
    paths = page_paths("home")
    query = _norm(q)
    groups = []
    sections = []
    for region in REGIONS:
        entries = tuple(entry for entry in catalog.entries if entry.payload.region == region)
        if query:
            entries = tuple(entry for entry in entries if _entry_matches(entry, lang, text, query))
        group = _region_rows(entries, region, text, query=query, easy=easy_read)
        if group:
            groups.append(group)
        items = [_entry_item(entry, lang, text) for entry in entries]
        if not entries and not query:
            items = [f'<li><span class="fresh">{escape(text["home_region_empty"])}</span></li>']
        if query and not entries:
            continue
        sections.append(
            f'<section class="region" aria-labelledby="region-{region}">'
            f'<h2 id="region-{region}">{escape(text["home_regions"][region])}</h2>'
            f'<ul class="entries">{"".join(items)}</ul></section>'
        )
    levels = "".join(
        f"<dt>{level}</dt><dd>{escape(meaning)}</dd>" for level, meaning in text["home_levels"]
    )
    empty_row = (
        f'<tbody><tr><td colspan="3">{escape(text["no_results"])}</td></tr></tbody>'
        if query and not groups
        else ""
    )
    table = (
        '<div class="table-wrap"><table class="answers">'
        f'<caption class="sr-only">{escape(text["home_title"])}</caption>'
        f'<thead><tr><th scope="col">{escape(text["home_region"])}</th>'
        f'<th scope="col">{escape(text["home_answer"])}</th>'
        f'<th scope="col">{escape(text["home_level"])}</th></tr></thead>'
        f'{"".join(groups) if groups else empty_row}</table></div>'
    )
    sentence = _monthly_sentence(monthly, lang, text)
    monthly_html = (
        '<section class="monthly" aria-labelledby="monthly-title">'
        f'<h2 id="monthly-title">{escape(text["home_monthly_title"])}</h2>'
        f"<p>{escape(sentence)}</p>"
        f'<p><a href="/compartir/">{escape(text["home_monthly_link"])}</a></p></section>'
    )
    easy_lead = (
        f'<p class="lead easy-read-lead"><span class="semaforo semaforo-verde"></span>'
        f"{escape(text['easy_legend'])}</p>\n"
        if easy_read
        else ""
    )
    search = _search_form(paths[lang], text, q=q, easy_read=easy_read)
    body = (
        f'<p class="lead">{escape(text["home_intro"])}</p>\n'
        f"{easy_lead}"
        f'<div class="countries-grid">{search}\n{table}</div>\n'
        f'<h2>{escape(text["home_levels_title"])}</h2><dl class="levels">{levels}</dl>\n'
        f'<p>{escape(text["entries"])}: <strong>{len(catalog.entries)}</strong> · '
        f'{escape(text["version"])}: {escape(catalog.catalog_version)}</p>\n'
        f'{"".join(sections)}\n'
        f"{monthly_html}\n"
        f"{HOME_SEARCH_SCRIPT}"
    )
    return render_page(
        title=text["home_title"],
        body=body,
        lang=lang,
        paths=paths,
        extra_style=HOME_STYLE,
        easy_read=easy_read,
    )

def render_status(payload: dict[str, Any], lang: str = "es") -> str:
    text = TEXT[lang]
    rows = "".join(
        "<tr>"
        f"<td>{escape(source['name'])}</td>"
        f"<td>{escape(source['last_verified_at'] or '—')}</td>"
        f"<td>{escape(text['states'][source['state']])}</td>"
        "</tr>"
        for source in payload["sources"]
    )
    body = (
        f"<p>{text['overall']}: <strong>{escape(payload['status'])}</strong> · "
        f"{text['updated']}: {escape(payload['generated_at'])}</p>\n"
        f"<table>\n<thead><tr><th>{text['source']}</th><th>{text['last_verification']}</th>"
        f"<th>{text['state']}</th></tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table>"
    )
    return render_page(title=text["status_title"], body=body, lang=lang, paths=page_paths("status"))


def _calendar_events(hitos: tuple[HitoCalendario, ...], lang: str) -> list[dict[str, object]]:
    events = []
    for hito in hitos:
        start, end = rango_fechas(hito)
        events.append(
            {
                "@context": "https://schema.org",
                "@type": "Event",
                "name": hito.titulo if lang == "es" else hito.titulo_en,
                "description": hito.resumen_es if lang == "es" else hito.resumen_en,
                "startDate": start.isoformat(),
                "endDate": end.isoformat(),
                "eventStatus": "https://schema.org/EventScheduled",
                "location": {"@type": "Place", "name": hito.region},
                "url": hito.fuente,
            }
        )
    return events


def render_calendar(hitos: tuple[HitoCalendario, ...], lang: str = "es") -> str:
    text = TEXT[lang]
    rows = "".join(
        "<tr>"
        f'<td><span class="cell-label">{escape(text["calendar_date"])}</span>'
        f'{escape(_rango_texto(*rango_fechas(hito), lang))}</td>'
        f'<td><span class="cell-label">{escape(text["calendar_event"])}</span>'
        f"<strong>{escape(hito.titulo if lang == 'es' else hito.titulo_en)}</strong>: "
        f"{escape(hito.resumen_es if lang == 'es' else hito.resumen_en)}</td>"
        f'<td><span class="cell-label">{escape(text["calendar_region"])}</span>'
        f"{escape(hito.region)}</td>"
        f'<td><span class="cell-label">{escape(text["calendar_estado"])}</span>'
        f"{escape(text['calendar_status'][hito.estado])}"
        + ("" if hito.verificado else f" · {escape(text['unconfirmed'])}")
        + "</td>"
        f'<td><span class="cell-label">{escape(text["calendar_source"])}</span>'
        f'<a href="{escape(hito.fuente)}">{escape(text["calendar_source"])}</a></td>'
        "</tr>"
        for hito in hitos
    )
    jsonld = json.dumps(_calendar_events(hitos, lang), ensure_ascii=False).replace("</", "<\\/")
    body = (
        '<div class="table-wrap stack"><table>\n'
        f"<thead><tr><th>{text['calendar_date']}</th><th>{text['calendar_event']}</th>"
        f"<th>{text['calendar_region']}</th><th>{text['calendar_estado']}</th>"
        f"<th>{text['calendar_source']}</th></tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table></div>\n"
        f'<script type="application/ld+json">{jsonld}</script>'
    )
    return render_page(
        title=text["calendar_title"],
        body=body,
        lang=lang,
        paths=page_paths("calendar"),
        extra_style=HOME_STYLE,
    )


def render_comparador(comparador: Comparador, lang: str = "es") -> str:
    text = TEXT[lang]
    headers = "".join(
        f'<th scope="col">{escape(columna.es if lang == "es" else columna.en)}</th>'
        for columna in comparador.columnas
    )
    rows = "".join(
        "<tr>"
        f'<th scope="row">{escape(fila.etiqueta.es if lang == "es" else fila.etiqueta.en)} '
        f'<a href="{escape(fila.fuente)}">{escape(text["comparador_source"])}</a>'
        + ("" if fila.verificado else f" · <em>{escape(text['unconfirmed'])}</em>")
        + "</th>"
        + "".join(
            f'<td><span class="cell-label">'
            f'{escape(columna.es if lang == "es" else columna.en)}</span>'
            f"{escape(getattr(fila, columna.id).es if lang == 'es' else getattr(fila, columna.id).en)}</td>"
            for columna in comparador.columnas
        )
        + "</tr>"
        for fila in comparador.filas
    )
    body = (
        '<div class="table-wrap stack">\n'
        f"<table>\n"
        f"<thead><tr><td></td>{headers}</tr></thead>\n"
        f"<tbody>{rows}</tbody>\n</table></div>"
    )
    return render_page(
        title=text["comparador_title"],
        body=body,
        lang=lang,
        paths=page_paths("comparador"),
        extra_style=HOME_STYLE,
    )


def _country_entries(catalog: Catalog, iso: str) -> tuple[Any, ...]:
    jurisdictions = jurisdictions_for_country(iso)
    return tuple(
        entry for entry in catalog.entries if entry.payload.jurisdiction in jurisdictions
    )


def render_map(
    paises: tuple[PaisMapa, ...],
    lang: str = "es",
    geometrias: tuple[GeometriaSvg, ...] | None = None,
    q: str = "",
    easy_read: bool = False,
    catalog: Catalog | None = None,
) -> str:
    text = TEXT[lang]
    paths_lang = page_paths("map")
    if catalog is None:
        catalog = load_catalog(DEFAULT_CATALOG_PATH)
    query = _norm(q)
    if geometrias is None:
        geometrias = cargar_mapa_svg()
    visibles = (
        tuple(pais for pais in paises if _matches(query, pais.nombre_es, pais.nombre_en, pais.iso))
        if query
        else paises
    )
    por_numero = {ISO_NUMERICO[pais.iso]: pais for pais in visibles if pais.iso in ISO_NUMERICO}
    geometrias_visibles = (
        tuple(geometria for geometria in geometrias if geometria.id in por_numero)
        if query
        else geometrias
    )
    color_nivel = {"L2+": "var(--cat-1)", "L3": "var(--cat-2)", "L4": "var(--cat-3)"}
    paths = []
    for geometria in geometrias_visibles:
        pais = por_numero.get(geometria.id)
        nombre = (pais.nombre_es if lang == "es" else pais.nombre_en) if pais else geometria.nombre
        relleno = color_nivel.get(pais.nivel, "var(--surface-3)") if pais else "var(--surface-3)"
        contorno = "var(--text)" if pais and pais.robotaxi_comercial else "var(--border)"
        ancho = "1.2" if pais and pais.robotaxi_comercial else "0.3"
        data_iso = f' data-iso="{escape(pais.iso)}"' if pais else ""
        atributos = ""
        if pais:
            atributos = "".join(
                f' {campo}="{escape(valor)}"' for campo, valor in atributos_pais(pais, lang).items()
            ) + ' role="button" tabindex="0"'
        paths.append(
            f'<path{data_iso}{atributos} d="{geometria.path}" fill="{relleno}" stroke="{contorno}"'
            f' stroke-width="{ancho}" aria-label="{escape(nombre)}"><title>{escape(nombre)}</title></path>'
        )
    svg = (
        f'<svg class="world-map" viewBox="0 0 {SVG_ANCHO} {SVG_ALTO}" role="group"'
        f' aria-label="{escape(text["map_title"])}">'
        f'<title>{escape(text["map_title"])}</title>{"".join(paths)}</svg>'
    )
    card = (
        '<div class="map-card" id="map-card" role="status" aria-live="polite"'
        f' data-label-nivel="{escape(text["map_level"])}"'
        f' data-label-robotaxis="{escape(text["map_robotaxi"])}"'
        f' data-label-responsable="{escape(text["map_liability"])}"'
        f' data-label-fuente="{escape(text["map_source"])}">'
        f"<p>{escape(text['map_card_hint'])}</p></div>"
    )
    rows = []
    for pais in visibles:
        nombre = pais.nombre_es if lang == "es" else pais.nombre_en
        semaforo = ""
        entradas = _country_entries(catalog, pais.iso)
        verified_at = max((entry.provenance.verified_at for entry in entradas), default="")
        if easy_read:
            propias = tuple(
                entry for entry in entradas if entry.payload.id not in NOT_A_PERMISSION
            )
            semaforo = _semaforo(_country_answer(propias), text)
        nivel = EASY_LEVELS[lang][pais.nivel] if easy_read else pais.nivel
        robotaxi = (
            ("Sí, hay robotaxi" if lang == "es" else "Yes, robotaxi available")
            if easy_read and pais.robotaxi_comercial
            else (
                ("No hay robotaxi" if lang == "es" else "No robotaxi")
                if easy_read
                else ROBOTAXI_LABEL[lang][pais.robotaxi_comercial]
            )
        )
        organismo = MAPA_ORGANISMS.get(
            pais.iso, urlparse(pais.fuente_oficial).netloc or pais.fuente_oficial
        )
        sello = _verified_seal(
            f"seal-map-{pais.iso}", organismo, verified_at, pais.fuente_oficial, text
        )
        rows.append(
            "<tr>"
            f'<th scope="row">{semaforo}{escape(nombre)}</th>'
            f"<td>{escape(nivel)}</td>"
            f"<td>{escape(robotaxi)}</td>"
            f"<td>{escape(RESPONSABLE_POR_NIVEL[lang][pais.nivel])}</td>"
            f'<td><a href="{escape(pais.fuente_oficial)}">{escape(text["map_source"])}</a> {sello}</td>'
            "</tr>"
        )
    if not rows:
        rows.append(f'<tr><td colspan="5">{escape(text["no_results"])}</td></tr>')
    tabla = (
        '<div class="table-wrap"><table class="map-table">'
        f'<caption class="sr-only">{escape(text["map_caption"])}</caption>'
        f'<thead><tr><th scope="col">{escape(text["map_country"])}</th>'
        f'<th scope="col">{escape(text["map_level"])}</th>'
        f'<th scope="col">{escape(text["map_robotaxi"])}</th>'
        f'<th scope="col">{escape(text["map_liability"])}</th>'
        f'<th scope="col">{escape(text["map_source"])}</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )
    leyenda = (
        '<p class="easy-legend">'
        '<span class="semaforo semaforo-verde" aria-hidden="true"></span>'
        '<span class="semaforo semaforo-amarillo" aria-hidden="true"></span>'
        '<span class="semaforo semaforo-rojo" aria-hidden="true"></span>'
        f"{escape(text['easy_legend'])}</p>"
        if easy_read
        else f"<p>{escape(text['map_legend'])}</p>"
    )
    datos = json.dumps(paises_como_dicts(visibles), ensure_ascii=False).replace("</", "<\\/")
    busqueda = _search_form(paths_lang[lang], text, q=q, easy_read=easy_read)
    body = (
        f"{busqueda}\n"
        f"{svg}\n"
        f"{card}\n"
        f"{leyenda}\n"
        f"{tabla}\n"
        f'<script type="application/json" id="map-countries">{datos}</script>\n'
        f"{MAP_SCRIPT}"
    )
    return render_page(
        title=text["map_title"],
        body=body,
        lang=lang,
        paths=paths_lang,
        extra_style=HOME_STYLE + MAP_STYLE,
        easy_read=easy_read,
    )

def _country_sae_level(entries: tuple[Any, ...]) -> str | None:
    """Highest SAE level covered by the country's verified rules in force or on trial."""
    levels = [
        level
        for entry in entries
        if entry.payload.id not in NOT_A_PERMISSION
        and entry.provenance.verificado
        and entry.payload.status in ("in_force", "pilot")
        for level in entry.payload.sae_levels
    ]
    return max(levels, key=lambda level: int(level[1:])) if levels else None


def _country_liability(level: str | None, lang: str) -> str:
    key = {"L0": "L2+", "L1": "L2+", "L2": "L2+", "L3": "L3", "L4": "L4"}.get(level or "")
    return RESPONSABLE_POR_NIVEL[lang][key] if key else TEXT[lang]["no_data"]


def render_country(catalog: Catalog, iso: str, lang: str = "es") -> str:
    spec = COUNTRY_FICHAS[iso]
    text = TEXT[lang]
    paths = country_paths(iso)
    own = _country_entries(catalog, iso)
    verified = tuple(entry for entry in own if entry.provenance.verificado)
    level = _country_sae_level(own)
    answer = _country_answer(tuple(e for e in own if e.payload.id not in NOT_A_PERMISSION))
    name = spec[f"name_{lang}"]
    facts = (
        '<dl class="country-facts">'
        f'<dt>{escape(text["country_region"])}</dt><dd>{escape(text["home_regions"][spec["region"]])}</dd>'
        f'<dt>{escape(text["country_sae_level"])}</dt><dd>{escape(level or text["no_data"])}</dd>'
        f'<dt>{escape(text["map_liability"])}</dt><dd>{escape(_country_liability(level, lang))}</dd>'
        f'<dt>{escape(text["home_answer"])}</dt><dd>{_chip(answer, text)}</dd>'
        "</dl>"
    )
    items = "".join(_entry_item(entry, lang, text, "seal-country-") for entry in verified or own)
    if not items:
        items = f'<li><span class="fresh">{escape(text["home_region_empty"])}</span></li>'
    body = (
        f'<p><a href="{escape(page_paths("home")[lang])}">'
        f'{escape(text["back_to_countries"])}</a></p>\n'
        f"{facts}\n"
        f'<h2>{escape(text["country_rules"])}</h2>\n'
        f'<ul class="entries">{items}</ul>'
    )
    return render_page(
        title=name,
        body=body,
        lang=lang,
        paths=paths,
        extra_style=HOME_STYLE,
    )


JURISDICTION_NAMES = {
    "UNECE": {"es": "UNECE", "en": "UNECE"},
    "EU": {"es": "Unión Europea", "en": "European Union"},
    "US-FED": {"es": "EEUU (federal)", "en": "United States (federal)"},
    "US-CA": {"es": "California", "en": "California"},
}
# SAE levels as written in the catalog -> key of the liability wording per level.
LIABILITY_BY_LEVEL = {"L0": "L2+", "L1": "L2+", "L2": "L2+", "L3": "L3", "L4": "L4", "L5": "L4"}

ACCIDENTS_STYLE = """<style>
.accidents-chart { display: block; width: 100%; height: auto; max-width: 760px; }
.chart-key { display: flex; flex-wrap: wrap; gap: var(--space-2) var(--space-4); margin: var(--space-3) 0 0; font-size: var(--fs-sm); color: var(--text-2); }
.chart-key span::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; }
.chart-key .key-adas::before { background: var(--cat-1); }
.chart-key .key-ads::before { background: var(--cat-2); }
</style>"""


def _month_parts(month: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d{4})-(\d{2})", month)
    if not match or not 1 <= int(match.group(2)) <= 12:
        return None
    return int(match.group(1)), int(match.group(2))


def _month_label(month: str, lang: str, short: bool = False) -> str:
    parts = _month_parts(month)
    if not parts:
        return month
    year, number = parts
    names = MONTHS_ES if lang == "es" else MONTHS_EN
    name = names[number - 1]
    if lang == "en":
        return f"{name[:3] if short else name} {year}"
    return f"{name[:3]} {year}" if short else f"{name} de {year}"


def _accident_level(value: str) -> str:
    return {"ads": "ADS", "adas": "ADAS"}.get((value or "").strip().lower(), "")


def _record_level(record: dict[str, Any], payload: dict[str, Any]) -> str:
    """Automation level from the report column, or from the source CSV it came from."""
    from app import collector

    level = str(payload.get(collector.AUTOMATION_SYSTEM) or "").strip().upper()
    if level:
        return level
    source = str(record.get("source_url") or "").strip().upper()
    if source.endswith("_ADAS.CSV"):
        return "ADAS"
    if source.endswith("_ADS.CSV"):
        return "ADS"
    return ""


def _accident_counts(
    records: Any, level: str = ""
) -> tuple[list[dict[str, Any]], dict[str, int], str]:
    """Distinct incidents per month and automation level (ADS vs ADAS)."""
    from app import collector, share

    per_month: dict[str, dict[str, set[str]]] = {}
    verified_at = ""
    for record in records:
        payload = record.get("payload", {})
        verified_at = max(verified_at, str(record.get("verified_at") or ""))
        month = share._month(record, "Incident Date")
        record_level = _record_level(record, payload)
        if not month or record_level not in {"ADAS", "ADS"}:
            continue
        if level and record_level != level:
            continue
        incident = str(
            payload.get(collector.SAME_INCIDENT_ID) or payload.get(collector.REPORT_ID) or ""
        ).strip()
        if not incident:
            continue
        per_month.setdefault(month, {"ADAS": set(), "ADS": set()})[record_level].add(incident)
    months = sorted(per_month)
    rows = [
        {
            "month": month,
            "adas": len(per_month[month]["ADAS"]),
            "ads": len(per_month[month]["ADS"]),
        }
        for month in months
    ]
    totals = {
        name: sum(len(per_month[month][name]) for month in months) for name in ("ADAS", "ADS")
    }
    return rows, totals, verified_at


def _accidents_svg(
    rows: list[dict[str, Any]], lang: str, text: dict[str, Any], level: str = ""
) -> str:
    width, height = 640, 240
    left, right, top, bottom = 44, 12, 18, 34
    plot = height - top - bottom
    baseline = top + plot
    max_value = max((max(row["adas"], row["ads"]) for row in rows), default=0) or 1
    adas_bars: list[str] = []
    ads_bars: list[str] = []
    labels: list[str] = []
    if rows:
        group = (width - left - right) / len(rows)
        bar = max(4.0, min(14.0, group * 0.28))
        step = max(1, len(rows) // 6)
        for index, row in enumerate(rows):
            center = left + group * (index + 0.5)
            for key, bars, offset in (("adas", adas_bars, -(bar + 1)), ("ads", ads_bars, 1)):
                if level and key.upper() != level:
                    continue
                h = round(row[key] / max_value * plot, 1)
                bars.append(
                    f'<rect x="{round(center + offset, 1)}" y="{round(baseline - h, 1)}"'
                    f' width="{round(bar, 1)}" height="{h}"/>'
                )
            if index % step == 0 or index == len(rows) - 1:
                labels.append(
                    f'<text x="{round(center, 1)}" y="{baseline + 16}" text-anchor="middle"'
                    f' font-size="10" fill="var(--text-3)">'
                    f'{escape(_month_label(row["month"], lang, short=True))}</text>'
                )
    else:
        labels.append(
            f'<text x="{width // 2}" y="{height // 2}" text-anchor="middle"'
            f' font-size="12" fill="var(--text-3)">{escape(text["accidents_empty"])}</text>'
        )
    axis = (
        f'<line x1="{left}" y1="{baseline}" x2="{width - right}" y2="{baseline}"'
        ' stroke="var(--border-strong)" stroke-width="1"/>'
    )
    series = (
        ("" if level == "ADS" else f'<g fill="var(--cat-1)"><title>{escape(text["accidents_adas"])}</title>{"".join(adas_bars)}</g>')
        + ("" if level == "ADAS" else f'<g fill="var(--cat-2)"><title>{escape(text["accidents_ads"])}</title>{"".join(ads_bars)}</g>')
    )
    return (
        f'<svg class="accidents-chart" viewBox="0 0 {width} {height}" role="img"'
        f' aria-label="{escape(text["accidents_chart_aria"])}">'
        f'<title>{escape(text["accidents_title"])}</title>'
        f'{axis}{series}{"".join(labels)}</svg>'
    )


def render_accidents(records: Any, lang: str = "es", nivel: str = "") -> str:
    """Monthly ADS vs ADAS crash evolution: server SVG plus the equivalent table."""
    from app import collector

    text = TEXT[lang]
    selected = _accident_level(nivel)
    all_rows, totals, verified_at = _accident_counts(records, selected)
    rows = all_rows[-12:]
    if selected == "ADS":
        totals_line = text["accidents_totals_ads"].format(n=f'<strong>{totals["ADS"]}</strong>')
    elif selected == "ADAS":
        totals_line = text["accidents_totals_adas"].format(n=f'<strong>{totals["ADAS"]}</strong>')
    else:
        totals_line = text["accidents_totals"].format(
            adas=f'<strong>{totals["ADAS"]}</strong>', ads=f'<strong>{totals["ADS"]}</strong>'
        )
    key_parts = []
    if selected != "ADS":
        key_parts.append(f'<span class="key-adas">{escape(text["accidents_adas"])}</span>')
    if selected != "ADAS":
        key_parts.append(f'<span class="key-ads">{escape(text["accidents_ads"])}</span>')
    key = f'<p class="chart-key">{"".join(key_parts)}</p>'
    columns = [("adas", text["accidents_adas"]), ("ads", text["accidents_ads"])]
    if selected:
        columns = [col for col in columns if col[0].upper() == selected]
    caption = (
        text["accidents_caption_level"].format(level=columns[0][1])
        if selected
        else text["accidents_table_caption"]
    )
    if rows:
        table_rows = "".join(
            "<tr>"
            f'<th scope="row">{escape(_month_label(row["month"], lang))}</th>'
            + "".join(
                f'<td><span class="cell-label">{escape(label)}</span>{row[key_]}</td>'
                for key_, label in columns
            )
            + "</tr>"
            for row in rows
        )
    else:
        table_rows = (
            f'<tr><td colspan="{len(columns) + 1}">{escape(text["accidents_empty"])}</td></tr>'
        )
    table = (
        '<div class="table-wrap stack"><table>'
        f'<caption class="sr-only">{escape(caption)}</caption>'
        f'<thead><tr><th scope="col">{escape(text["accidents_month"])}</th>'
        + "".join(f'<th scope="col">{escape(label)}</th>' for _, label in columns)
        + f"</tr></thead><tbody>{table_rows}</tbody></table></div>"
    )
    ads_url, adas_url = collector.NHTSA_SGO_URLS
    csv_url = "/data/accidentes.csv" + (f"?nivel={selected.lower()}" if selected else "")
    updated = (
        f' · {escape(text["home_updated"])} <time datetime="{escape(verified_at)}">'
        f"{escape(_iso_date(verified_at))}</time>"
        if verified_at
        else ""
    )
    source = (
        f'<p class="fresh">{escape(text["accidents_source"])}: '
        f'<a href="{escape(ads_url)}">CSV ADS</a> · <a href="{escape(adas_url)}">CSV ADAS</a>'
        f"{updated}</p>"
    )
    download = f'<p><a class="btn" href="{escape(csv_url)}">{escape(text["accidents_csv"])}</a></p>'
    body = (
        f'<p class="lead">{escape(text["accidents_lead"])}</p>\n'
        f"<p>{totals_line}</p>\n"
        f'<h2>{escape(text["accidents_section"])}</h2>\n'
        f"{_accidents_svg(rows, lang, text, selected)}\n"
        f"{key}\n"
        f"{table}\n"
        f"{download}\n"
        f"{source}"
    )
    return render_page(
        title=text["accidents_title"],
        body=body,
        lang=lang,
        paths=page_paths("accidents"),
        extra_style=HOME_STYLE + ACCIDENTS_STYLE,
    )


def render_accidents_csv(records: Any, nivel: str = "") -> str:
    """Monthly incidents per automation level, same figures the accidents page shows."""
    selected = _accident_level(nivel)
    rows, _, _ = _accident_counts(records, selected)
    lines = ["mes,nivel,incidentes"]
    for row in rows:
        for key, label in (("adas", "ADAS"), ("ads", "ADS")):
            if selected and selected != label:
                continue
            lines.append(f'{row["month"]},{label},{row[key]}')
    return "\n".join(lines) + "\n"


def _jurisdiction_name(code: str, text: dict[str, Any], lang: str) -> str:
    if code in text["home_countries"]:
        return text["home_countries"][code]
    return JURISDICTION_NAMES.get(code, {}).get(lang, code)


def render_liability(catalog: Catalog, lang: str = "es") -> str:
    """Who is liable after a crash, per country or jurisdiction in the catalog."""
    text = TEXT[lang]
    order = {region: index for index, region in enumerate(REGIONS)}
    groups: dict[str, list[Any]] = {}
    for entry in catalog.entries:
        groups.setdefault(entry.payload.jurisdiction, []).append(entry)
    ordered = sorted(
        groups.items(), key=lambda item: order.get(item[1][0].payload.region, len(REGIONS))
    )
    rows = []
    for code, entries in ordered:
        verified = [entry for entry in entries if entry.provenance.verificado] or entries
        levels = sorted(
            {level for entry in verified for level in entry.payload.sae_levels},
            key=lambda level: int(level[1:]) if level[1:].isdigit() else 99,
        )
        liability = " · ".join(
            f"{level}: {RESPONSABLE_POR_NIVEL[lang][LIABILITY_BY_LEVEL[level]]}"
            for level in levels
            if level in LIABILITY_BY_LEVEL
        ) or text["no_data"]
        sources = " · ".join(
            f'<a href="{escape(entry.provenance.source_url)}">{escape(entry.payload.instrument)}</a>'
            + ("" if entry.provenance.verificado else f' <em>{escape(text["unconfirmed"])}</em>')
            for entry in entries
        )
        place = _jurisdiction_name(code, text, lang)
        place_html = escape(place)
        liability_iso = HOME_FICHA_ISO.get(code, code)
        if liability_iso in COUNTRY_FICHAS:
            place_html = (
                f'<a href="{escape(country_paths(liability_iso)[lang])}">{escape(place)}</a>'
            )
        rows.append(
            "<tr>"
            f'<th scope="row">{place_html}</th>'
            f'<td><span class="cell-label">{escape(text["liability_levels"])}</span>'
            f'{escape(", ".join(levels) or text["no_data"])}</td>'
            f'<td><span class="cell-label">{escape(text["liability_party"])}</span>{escape(liability)}</td>'
            f'<td><span class="cell-label">{escape(text["liability_rules"])}</span>{sources}</td>'
            "</tr>"
        )
    updated = max((entry.provenance.verified_at for entry in catalog.entries), default="")
    updated_html = (
        f' · {escape(text["home_updated"])} <time datetime="{escape(updated)}">'
        f"{escape(_iso_date(updated))}</time>"
        if updated
        else ""
    )
    table = (
        '<div class="table-wrap stack"><table>'
        f'<caption class="sr-only">{escape(text["liability_caption"])}</caption>'
        f'<thead><tr><th scope="col">{escape(text["liability_place"])}</th>'
        f'<th scope="col">{escape(text["liability_levels"])}</th>'
        f'<th scope="col">{escape(text["liability_party"])}</th>'
        f'<th scope="col">{escape(text["liability_rules"])}</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )
    body = (
        f'<p class="lead">{escape(text["liability_lead"])}</p>\n'
        f"{table}\n"
        f'<p class="fresh">{escape(text["entries"])}: <strong>{len(catalog.entries)}</strong>'
        f"{updated_html}</p>"
    )
    return render_page(
        title=text["liability_title"],
        body=body,
        lang=lang,
        paths=page_paths("liability"),
        extra_style=HOME_STYLE,
    )


SAE_STYLE = """<style>
.sae-ladder { list-style: none; padding: 0; margin: var(--space-5) 0; max-width: 820px; }
.sae-step { display: grid; grid-template-columns: 76px minmax(0, 1fr); gap: var(--space-4); padding: var(--space-4) 0; border-bottom: 1px solid var(--border); }
.sae-step:last-child { border-bottom: 0; }
.sae-level { display: flex; align-items: center; justify-content: center; text-align: center; padding: var(--space-2); border-radius: var(--radius-sm); background: var(--accent-soft); color: var(--accent); font-size: var(--fs-sm); font-weight: 600; font-variant-numeric: tabular-nums; }
.sae-step h2 { margin: 0 0 var(--space-1); font-size: var(--fs-base); }
.sae-step p { margin: 0 0 var(--space-1); color: var(--text-2); }
.sae-step .sae-example { color: var(--text-3); font-size: var(--fs-sm); }
.sae-step .sae-law { font-size: var(--fs-sm); }
.filters { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--space-3); margin: var(--space-4) 0; }
.filters .filter-field { display: flex; flex-direction: column; gap: var(--space-1); }
.filters label { font-size: var(--fs-sm); font-weight: 600; color: var(--text-3); }
.filters select { min-height: 40px; padding: 0 10px; border: 1px solid var(--border-strong); border-radius: var(--radius-sm); background: var(--surface); color: var(--text); font: inherit; font-size: var(--fs-base); }
.filters button { min-height: 40px; padding: 0 14px; border: 1px solid var(--border-strong); border-radius: var(--radius-sm); background: var(--accent); color: var(--accent-text); font: 500 var(--fs-table) var(--font-sans); cursor: pointer; }
@media (pointer: coarse) { .filters select, .filters button { min-height: 44px; } }
@media (max-width: 760px) {
  .sae-step { grid-template-columns: 1fr; gap: var(--space-2); }
  .sae-level { justify-content: flex-start; }
  .filters .filter-field { flex: 1 1 100%; }
  .filters select, .filters button { width: 100%; }
}
</style>"""


def render_levels(lang: str = "es") -> str:
    """Visual SAE levels 0 to 5 guide with short description, example and legal note."""
    text = TEXT[lang]
    items = []
    for number, name, description, example, law in text["levels"]:
        items.append(
            f'<li class="sae-step" id="nivel-{number}">'
            f'<span class="sae-level">{escape(text["levels_level"])} {number}</span>'
            f'<div><h2>{escape(name)}</h2>'
            f'<p>{escape(description)}</p>'
            f'<p class="sae-example"><strong>{escape(text["levels_example"])}:</strong> {escape(example)}</p>'
            f'<p class="sae-law"><strong>{escape(text["levels_law"])}:</strong> {escape(law)}</p></div>'
            "</li>"
        )
    body = (
        f'<p class="lead">{escape(text["levels_lead"])}</p>\n'
        f'<ol class="sae-ladder">{"".join(items)}</ol>'
    )
    return render_page(
        title=text["levels_title"],
        body=body,
        lang=lang,
        paths=page_paths("levels"),
        extra_style=HOME_STYLE + SAE_STYLE,
    )


def _comparison_region(value: str) -> str:
    normalized = _norm(value)
    return {
        "eu": "EU",
        "europe": "EU",
        "europa": "EU",
        "asia": "ASIA",
        "us": "US",
        "eeuu": "US",
        "us-ca": "US",
    }.get(normalized, "")


def _comparison_sae(value: str) -> str:
    raw = (value or "").strip().upper()
    if raw.startswith("L"):
        raw = raw[1:]
    return raw if raw in {"0", "1", "2", "3", "4", "5"} else ""


def _filter_options(values: tuple[tuple[str, str], ...], selected: str) -> str:
    options = []
    for value, label in values:
        attr = " selected" if value == selected else ""
        options.append(f'<option value="{escape(value)}"{attr}>{escape(label)}</option>')
    return "".join(options)


def render_comparison(
    catalog: Catalog,
    lang: str = "es",
    region: str = "",
    sae: str = "",
    paises: tuple[PaisMapa, ...] | None = None,
) -> str:
    """Country-by-country comparison filterable by region and SAE level via GET."""
    text = TEXT[lang]
    selected_region = _comparison_region(region)
    selected_sae = _comparison_sae(sae)
    internal_region = {"EU": "europe", "ASIA": "asia", "US": "us"}.get(selected_region, "")
    if paises is None:
        paises = cargar_paises()
    by_iso = {pais.iso: pais for pais in paises}
    region_order = {slug: index for index, slug in enumerate(REGIONS)}
    countries = sorted(
        COUNTRY_FICHAS.items(),
        key=lambda item: (region_order.get(item[1]["region"], len(REGIONS)), item[1][f"name_{lang}"]),
    )
    rows = []
    for iso, spec in countries:
        country_region = spec["region"]
        if internal_region and country_region != internal_region:
            continue
        own = _country_entries(catalog, iso)
        legal = tuple(
            entry for entry in own if entry.payload.id not in NOT_A_PERMISSION
        )
        levels = sorted(
            {level for entry in legal for level in entry.payload.sae_levels},
            key=lambda level: int(level[1:]) if level[1:].isdigit() else 99,
        )
        if selected_sae and f"L{selected_sae}" not in levels:
            continue
        name = spec[f"name_{lang}"]
        answer = _country_answer(legal)
        highest = levels[-1] if levels else None
        liability = _country_liability(highest, lang)
        map_country = by_iso.get(iso)
        robotaxi = (
            ROBOTAXI_LABEL[lang][map_country.robotaxi_comercial]
            if map_country
            else text["no_data"]
        )
        sources = " · ".join(
            f'<a href="{escape(entry.provenance.source_url)}">{escape(entry.payload.instrument)}</a>'
            + ("" if entry.provenance.verificado else f' <em>{escape(text["unconfirmed"])}</em>')
            for entry in own
        ) or text["no_data"]
        rows.append(
            "<tr>"
            f'<th scope="row"><a href="{escape(country_paths(iso)[lang])}">{escape(name)}</a></th>'
            f'<td><span class="cell-label">{escape(text["comparison_region"])}</span>'
            f'{escape(text["comparison_regions"][selected_region or {"europe": "EU", "asia": "ASIA", "us": "US"}[country_region]])}</td>'
            f'<td><span class="cell-label">{escape(text["comparison_sae"])}</span>{escape(", ".join(levels) or text["no_data"])}</td>'
            f'<td><span class="cell-label">{escape(text["comparison_legal"])}</span>{_chip(answer, text)}</td>'
            f'<td><span class="cell-label">{escape(text["comparison_robotaxi"])}</span>{escape(robotaxi)}</td>'
            f'<td><span class="cell-label">{escape(text["comparison_liability"])}</span>{escape(liability)}</td>'
            f'<td><span class="cell-label">{escape(text["comparison_blackbox"])}</span>{escape(text["no_data"])}</td>'
            f'<td><span class="cell-label">{escape(text["comparison_source"])}</span>{sources}</td>'
            "</tr>"
        )
    if not rows:
        rows.append(f'<tr><td colspan="8">{escape(text["comparison_empty"])}</td></tr>')
    region_values = (("", text["comparison_all_regions"]),) + tuple(
        (key, text["comparison_regions"][key]) for key in ("EU", "ASIA", "US")
    )
    sae_values = (("", text["comparison_all_sae"]),) + tuple(
        (str(number), f'L{number}') for number in range(6)
    )
    form = (
        f'<form class="filters" method="get" action="{escape(page_paths("comparison")[lang])}">'
        '<div class="filter-field">'
        f'<label for="region">{escape(text["comparison_region"])}</label>'
        f'<select id="region" name="region">{_filter_options(region_values, selected_region)}</select>'
        '</div><div class="filter-field">'
        f'<label for="sae">{escape(text["comparison_sae"])}</label>'
        f'<select id="sae" name="sae">{_filter_options(sae_values, selected_sae)}</select>'
        '</div>'
        f'<button type="submit">{escape(text["comparison_filter"])}</button></form>'
    )
    table = (
        '<div class="table-wrap stack"><table>'
        f'<caption class="sr-only">{escape(text["comparison_caption"])}</caption>'
        f'<thead><tr><th scope="col">{escape(text["comparison_country"])}</th>'
        f'<th scope="col">{escape(text["comparison_region"])}</th>'
        f'<th scope="col">{escape(text["comparison_sae"])}</th>'
        f'<th scope="col">{escape(text["comparison_legal"])}</th>'
        f'<th scope="col">{escape(text["comparison_robotaxi"])}</th>'
        f'<th scope="col">{escape(text["comparison_liability"])}</th>'
        f'<th scope="col">{escape(text["comparison_blackbox"])}</th>'
        f'<th scope="col">{escape(text["comparison_source"])}</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )
    body = (
        f'<p class="lead">{escape(text["comparison_lead"])}</p>\n'
        f"{form}\n{table}\n"
        f'<p class="fresh">{escape(text["entries"])}: <strong>{len(catalog.entries)}</strong></p>'
    )
    return render_page(
        title=text["comparison_title"],
        body=body,
        lang=lang,
        paths=page_paths("comparison"),
        extra_style=HOME_STYLE + SAE_STYLE,
    )


INFO_STYLE = """<style>
.faq section { padding: var(--space-4) 0; border-bottom: 1px solid var(--border); max-width: 68ch; }
.faq section:last-child { border-bottom: 0; }
.faq h2 { margin: 0 0 var(--space-2); font-size: var(--fs-base); }
.faq p { margin: 0; color: var(--text-2); }
.glossary { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: var(--space-2) var(--space-4); margin: var(--space-5) 0; max-width: 68ch; }
.glossary dt { font-weight: 600; font-family: var(--font-mono); }
.glossary dd { margin: 0; color: var(--text-2); }
@media (max-width: 760px) { .glossary { grid-template-columns: 1fr; gap: var(--space-1); } .glossary dd { margin-bottom: var(--space-3); } }
</style>"""


def render_faq(lang: str = "es") -> str:
    """Frequently asked questions with direct answers and links to the evidence pages."""
    text = TEXT[lang]
    items = "".join(
        f'<section aria-labelledby="faq-{index}"><h2 id="faq-{index}">{escape(question)}</h2>'
        f"<p>{answer}</p></section>"
        for index, (question, answer) in enumerate(text["faq"], 1)
    )
    body = f'<p class="lead">{escape(text["faq_lead"])}</p>\n<div class="faq">{items}</div>'
    return render_page(
        title=text["faq_title"],
        body=body,
        lang=lang,
        paths=page_paths("faq"),
        extra_style=HOME_STYLE + INFO_STYLE,
    )


def render_glossary(lang: str = "es") -> str:
    """Alphabetically ordered glossary of self-driving acronyms in plain language."""
    text = TEXT[lang]
    terms = "".join(
        f"<dt>{escape(term)}</dt><dd>{escape(definition)}</dd>"
        for term, definition in sorted(text["glossary"], key=lambda item: item[0].casefold())
    )
    body = (
        f'<p class="lead">{escape(text["glossary_lead"])}</p>\n'
        f'<dl class="glossary">{terms}</dl>'
    )
    return render_page(
        title=text["glossary_title"],
        body=body,
        lang=lang,
        paths=page_paths("glossary"),
        extra_style=HOME_STYLE + INFO_STYLE,
    )


def render_sitemap() -> str:
    urls = "".join(f"  <url><loc>{escape(absolute_url(path))}</loc></url>\n" for path in SITE_URLS)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}</urlset>\n"
    )


def render_llms() -> str:
    lines = [
        "# AutoDrive Atlas",
        "",
        "Observatory of autonomous driving regulation, safety data and source status "
        "(available in Spanish and English).",
        "",
        "## Pages",
        "",
    ]
    lines.extend(f"- {absolute_url(path)}" for path in SITE_URLS)
    return "\n".join(lines) + "\n"


def build_router(conn_dependency: Callable[..., Any]) -> APIRouter:
    router = APIRouter()
    home_paths = page_paths("home")
    status_paths = page_paths("status")

    @router.get(home_paths["es"], response_class=HTMLResponse)
    def home(
        q: str = "",
        lectura_facil: bool = Query(False, alias="lectura-facil"),
        conn: sqlite3.Connection = Depends(conn_dependency),
    ) -> HTMLResponse:
        from app import share, storage

        monthly = share.build_share(storage.iter_incidents(conn), base_url=BASE_URL)
        return HTMLResponse(
            render_home(
                load_catalog(DEFAULT_CATALOG_PATH),
                lang="es",
                monthly=monthly,
                q=q,
                easy_read=lectura_facil,
            )
        )

    @router.get(home_paths["en"], response_class=HTMLResponse)
    def home_en(
        q: str = "",
        lectura_facil: bool = Query(False, alias="lectura-facil"),
        conn: sqlite3.Connection = Depends(conn_dependency),
    ) -> HTMLResponse:
        from app import share, storage

        monthly = share.monthly_figure(storage.iter_incidents(conn))
        return HTMLResponse(
            render_home(
                load_catalog(DEFAULT_CATALOG_PATH),
                lang="en",
                monthly=monthly,
                q=q,
                easy_read=lectura_facil,
            )
        )

    @router.get(status_paths["es"], response_class=HTMLResponse)
    def estado(conn: sqlite3.Connection = Depends(conn_dependency)) -> HTMLResponse:
        return HTMLResponse(render_status(status.build_status(conn), lang="es"))

    @router.get(status_paths["en"], response_class=HTMLResponse)
    def estado_en(conn: sqlite3.Connection = Depends(conn_dependency)) -> HTMLResponse:
        return HTMLResponse(render_status(status.build_status(conn), lang="en"))

    calendar_paths = page_paths("calendar")

    @router.get(calendar_paths["es"], response_class=HTMLResponse)
    def calendario() -> HTMLResponse:
        return HTMLResponse(render_calendar(cargar_calendario(DEFAULT_CALENDAR_PATH), lang="es"))

    @router.get(calendar_paths["en"], response_class=HTMLResponse)
    def calendar_en() -> HTMLResponse:
        return HTMLResponse(render_calendar(cargar_calendario(DEFAULT_CALENDAR_PATH), lang="en"))

    comparador_paths = page_paths("comparador")

    @router.get(comparador_paths["es"], response_class=HTMLResponse)
    def comparador_es() -> HTMLResponse:
        return HTMLResponse(render_comparador(cargar_comparador(DEFAULT_COMPARADOR_PATH), lang="es"))

    @router.get(comparador_paths["en"], response_class=HTMLResponse)
    def comparador_en() -> HTMLResponse:
        return HTMLResponse(render_comparador(cargar_comparador(DEFAULT_COMPARADOR_PATH), lang="en"))

    map_paths = page_paths("map")

    @router.get(map_paths["es"], response_class=HTMLResponse)
    def mapa(
        q: str = "",
        lectura_facil: bool = Query(False, alias="lectura-facil"),
    ) -> HTMLResponse:
        return HTMLResponse(
            render_map(cargar_paises(), lang="es", q=q, easy_read=lectura_facil)
        )

    @router.get(map_paths["en"], response_class=HTMLResponse)
    def mapa_en(
        q: str = "",
        lectura_facil: bool = Query(False, alias="lectura-facil"),
    ) -> HTMLResponse:
        return HTMLResponse(
            render_map(cargar_paises(), lang="en", q=q, easy_read=lectura_facil)
        )

    def country_route(iso: str, lang: str) -> Callable[[], HTMLResponse]:
        def ficha() -> HTMLResponse:
            return HTMLResponse(render_country(load_catalog(DEFAULT_CATALOG_PATH), iso, lang))

        return ficha

    for iso, spec in COUNTRY_FICHAS.items():
        for lang in ("es", "en"):
            path = f"{REGION_PREFIX[lang][spec['region']]}{spec[lang]}/"
            router.add_api_route(path, country_route(iso, lang), response_class=HTMLResponse)

    accidents_paths = page_paths("accidents")

    @router.get(accidents_paths["es"], response_class=HTMLResponse)
    def accidentes(
        nivel: str = "", conn: sqlite3.Connection = Depends(conn_dependency)
    ) -> HTMLResponse:
        from app import storage

        return HTMLResponse(
            render_accidents(storage.iter_incidents(conn), lang="es", nivel=nivel)
        )

    @router.get(accidents_paths["en"], response_class=HTMLResponse)
    def accidents_en(
        nivel: str = "", conn: sqlite3.Connection = Depends(conn_dependency)
    ) -> HTMLResponse:
        from app import storage

        return HTMLResponse(
            render_accidents(storage.iter_incidents(conn), lang="en", nivel=nivel)
        )

    @router.get("/data/accidentes.csv")
    def accidentes_csv(
        nivel: str = "", conn: sqlite3.Connection = Depends(conn_dependency)
    ) -> Response:
        from app import storage

        return Response(
            render_accidents_csv(storage.iter_incidents(conn), nivel),
            media_type="text/csv; charset=utf-8",
        )

    liability_paths = page_paths("liability")

    @router.get(liability_paths["es"], response_class=HTMLResponse)
    def responsabilidad() -> HTMLResponse:
        return HTMLResponse(render_liability(load_catalog(DEFAULT_CATALOG_PATH), lang="es"))

    @router.get(liability_paths["en"], response_class=HTMLResponse)
    def liability_en() -> HTMLResponse:
        return HTMLResponse(render_liability(load_catalog(DEFAULT_CATALOG_PATH), lang="en"))

    comparison_paths = page_paths("comparison")

    @router.get(comparison_paths["es"], response_class=HTMLResponse)
    def comparativa(
        region: str = "",
        sae: str = "",
    ) -> HTMLResponse:
        return HTMLResponse(
            render_comparison(
                load_catalog(DEFAULT_CATALOG_PATH), lang="es", region=region, sae=sae
            )
        )

    @router.get(comparison_paths["en"], response_class=HTMLResponse)
    def comparison_en(
        region: str = "",
        sae: str = "",
    ) -> HTMLResponse:
        return HTMLResponse(
            render_comparison(
                load_catalog(DEFAULT_CATALOG_PATH), lang="en", region=region, sae=sae
            )
        )

    levels_paths = page_paths("levels")

    @router.get(levels_paths["es"], response_class=HTMLResponse)
    def niveles() -> HTMLResponse:
        return HTMLResponse(render_levels(lang="es"))

    @router.get(levels_paths["en"], response_class=HTMLResponse)
    def levels_en() -> HTMLResponse:
        return HTMLResponse(render_levels(lang="en"))

    faq_paths = page_paths("faq")

    @router.get(faq_paths["es"], response_class=HTMLResponse)
    def preguntas() -> HTMLResponse:
        return HTMLResponse(render_faq(lang="es"))

    @router.get(faq_paths["en"], response_class=HTMLResponse)
    def faq_en() -> HTMLResponse:
        return HTMLResponse(render_faq(lang="en"))

    glossary_paths = page_paths("glossary")

    @router.get(glossary_paths["es"], response_class=HTMLResponse)
    def glosario() -> HTMLResponse:
        return HTMLResponse(render_glossary(lang="es"))

    @router.get(glossary_paths["en"], response_class=HTMLResponse)
    def glossary_en() -> HTMLResponse:
        return HTMLResponse(render_glossary(lang="en"))

    @router.get(TOPOJSON_PATH)
    def world_atlas() -> Response:
        return Response(DEFAULT_WORLD_ATLAS_PATH.read_text(encoding="utf-8"), media_type="application/json")

    @router.get("/sitemap.xml")
    def sitemap() -> Response:
        return Response(render_sitemap(), media_type="application/xml")

    @router.get("/llms.txt", response_class=PlainTextResponse)
    def llms() -> PlainTextResponse:
        return PlainTextResponse(render_llms())

    @router.get("/data/paises.json")
    def paises_json() -> list[dict[str, object]]:
        return paises_como_dicts(cargar_paises())

    @router.get("/data/paises.csv")
    def paises_csv() -> Response:
        return Response(paises_como_csv(cargar_paises()), media_type="text/csv; charset=utf-8")

    return router
