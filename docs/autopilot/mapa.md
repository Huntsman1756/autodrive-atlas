# Mapa de páginas — Observatorio de Conducción Autónoma (`autodrive.h1756.es`)

Todas las páginas se sirven en HTML desde el servidor (legibles sin JavaScript), tienen URL fija permanente y existen en **español (`/es/`)** e **inglés (`/en/`)** enlazadas entre sí con `hreflang`.

| Tipo | URL Español | URL Inglés | Qué muestra |
|---|---|---|---|
| Raíz | `/` | `/` | Redirección 302 según idioma del navegador (o `/es/` por defecto) |
| **Portada comparativa** (piloto) | `/es/` | `/en/` | Semáforo y tabla comparativa Europa vs. Asia vs. EEUU por nivel SAE, últimas actualizaciones verificadas y cifra del mes |
| **Matriz comparativa** | `/es/comparativa/` | `/en/comparison/` | Comparativa país por país: qué es legal hoy (pruebas, L3, L4 comercial, responsabilidad, caja negra) con filtros sencillos |
| **Guía de niveles SAE** | `/es/niveles/` | `/en/levels/` | Explicación visual y muy sencilla de los niveles 0 a 5, con ejemplos reales y qué exige la ley en cada uno |
| **Región Europa** | `/es/europa/` | `/en/europe/` | Marco UNECE (R157, R171, GTR ADS 2026), UE (Reg. 2022/1426) y resumen de países |
| **Países Europa** | `/es/europa/espana/`, `/es/europa/alemania/`, `/es/europa/reino-unido/`, `/es/europa/francia/` | `/en/europe/spain/`, `/en/europe/germany/`, `/en/europe/uk/`, `/en/europe/france/` | Ficha oficial de cada país: leyes vigentes, permisos activos, enlaces a boletines oficiales y fecha de revisión |
| **Región Asia** | `/es/asia/` | `/en/asia/` | Comparativa de modelos en Asia (estándares nacionales y zonas piloto) |
| **Países Asia** | `/es/asia/china/`, `/es/asia/japon/`, `/es/asia/corea-del-sur/`, `/es/asia/singapur/` | `/en/asia/china/`, `/en/asia/japan/`, `/en/asia/south-korea/`, `/en/asia/singapore/` | Ficha oficial de cada país con enlace a MIIT, MLIT/NPA, MOLIT y LTA |
| **Región EEUU** | `/es/eeuu/` | `/en/us/` | Marco federal (NHTSA) vs. permisos estatales (California y resumen estatal) |
| **Países EEUU** | `/es/eeuu/estados-unidos/` | `/en/us/united-states/` | Ficha oficial del país: nivel SAE vigente, responsable legal y fuentes oficiales del catálogo |
| **Accidentes y seguridad** | `/es/accidentes/` | `/en/accidents/` | Datos oficiales de accidentes NHTSA SGO: cifra de incidentes con conducción asistida (ADAS) y con conducción autónoma (ADS), sección «Evolución mensual de accidentes» con gráfica SVG generada en el servidor, tabla accesible equivalente, filtro por nivel (`?nivel=ads` o `?nivel=adas`), botón de descarga CSV propio (`/data/accidentes.csv`, columnas mes, nivel e incidentes) y enlace a los CSV oficiales de la NHTSA |
| **Responsabilidad y seguros** | `/es/responsabilidad/` | `/en/liability/` | Quién es responsable legal si hay un accidente según el nivel (L2, L3, L4) en Europa, Reino Unido, EEUU y Asia, con enlace a cada ley |
| **Preguntas más buscadas (FAQ)** | `/es/preguntas/` | `/en/faq/` | Respuestas directas y verificadas a lo que más busca la gente en Google (seguridad frente a humanos, dónde hay robotaxis, cuándo se podrán comprar) |
| **Calendario regulatorio 2027** | `/es/2027/` | `/en/2027/` | Hitos regulatorios de 2027 con fecha o rango aproximado, estado, fuente oficial y JSON-LD Event |
| **Fuentes y metodología** | `/es/fuentes/` | `/en/sources/` | Lista completa de fuentes oficiales, fecha de última comprobación, licencias y cómo reportar un error en GitHub |
| **Glosario sencillo** | `/es/glosario/` | `/en/glossary/` | Diccionario corto de siglas (SAE, ODD, ADS, ALKS, DCAS, MRM, DSSAD) explicado para cualquier persona |
| **Aviso legal y privacidad** | `/es/legal/` | `/en/legal/` | Aviso legal estándar `h1756.es` (sin cookies, sin anuncios, sin seguimiento) |
| **Dato del mes para compartir** (fijo) | `/compartir/` | `/compartir/` | Página fija con el texto y el número del dato del mes (último mes cerrado de accidentes NHTSA SGO), cómo se calcula y enlace a `/compartir.json` y a la fuente oficial |
| **Comparador de opciones** | `/es/comparador/` | `/en/comparator/` | Tabla comparativa coche particular (L2+/L3) vs. robotaxi (L4 solo en flotas y zonas autorizadas) vs. transporte público: quién conduce, nivel SAE, disponibilidad, coste, supervisor y ejemplo real con fuente |
| **Mapa por país** | `/es/mapa/` | `/en/map/` | Mapa SVG del mundo dibujado en el servidor sobre el TopoJSON local de `world-atlas` (ISC), con un `<path>` por país, y el dataset de países embebido como JSON (código ISO, nivel L2+/L3/L4, robotaxi comercial y enlace oficial); al pulsar un país (ratón o teclado: Tab, flechas, Intro) se rellena su ficha con nivel legal, robotaxi comercial, responsable legal y enlace a la fuente oficial, y debajo sigue la tabla accesible equivalente sin JavaScript: país, nivel legal, robotaxi comercial, responsable legal y fuente oficial |
| **Datos abiertos / técnicos** | `/datos/descarga.csv`, `/data/paises.json`, `/data/paises.csv`, `/data/world-atlas-countries-110m.json`, `/estado`, `/estado.json`, `/status.json`, `/compartir.json`, `/llms.txt`, `/sitemap.xml`, `/robots.txt`, `/health` | (comunes) | Descarga abierta con licencia, estado y alertas de frescura o caída de las fuentes, dataset maestro de países del mapa (ISO-3166, nivel L2+/L3/L4, robotaxi comercial, fuente oficial) y archivos SEO/GEO |
