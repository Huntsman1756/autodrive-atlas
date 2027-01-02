# AutoDrive Atlas (`autodrive.h1756.es`)

Observatorio abierto del estado de la conducción autónoma: qué es legal hoy, qué permisos
hay activos y qué datos oficiales de accidentes publican las autoridades. Cada dato enlaza
al documento oficial que lo respalda.

- **Web:** <https://autodrive.h1756.es/es/> (español) · <https://autodrive.h1756.es/en/> (English)
- **Para quién:** periodistas, investigadores, conductores curiosos y desarrolladores que
  quieren un punto de partida con fuentes oficiales, no anuncios de marcas.
- **Qué cubre de verdad hoy:** el mapa y las descargas de países traen **8 países** (China,
  Estados Unidos, Reino Unido, Japón, Alemania, España, Francia y Emiratos Árabes Unidos) y
  el catálogo regulatorio (`data/catalog.json`) trae **15 normas o permisos** de **12
  jurisdicciones** (UNECE, UE, Alemania, Reino Unido, España, Francia, Japón, China, Corea
  del Sur, Singapur, EE. UU. federal y California). No hay fichas por país ni cobertura del
  resto de estados de EE. UU.
- **Independiente de marcas:** sin anuncios, sin cookies y sin rastreadores.

## English summary

An open, source-verified observatory of autonomous driving regulation and official safety
data for **Europe, Asia and the United States**, published in Spanish and English at
<https://autodrive.h1756.es>. Today it covers 8 countries in the map dataset and 15
regulatory entries across 12 jurisdictions, and every datum links to the official document
that backs it. The code is MIT-licensed, while each third-party dataset keeps its own
licence (see "Usar los datos"). You can run it locally with Python or Docker (commands
below).

## Usar los datos

Descargas servidas por la web (rutas relativas a `https://autodrive.h1756.es`):

| URL | Formato | Qué trae |
|---|---|---|
| `/data/paises.csv` | CSV | Dataset maestro de países del mapa: una fila por país |
| `/data/paises.json` | JSON | El mismo dataset, como lista de objetos |
| `/estado.json` | JSON | Estado de frescura y caídas de cada fuente oficial |
| `/api/v1/records` | JSON | Registros oficiales guardados (informes de incidentes NHTSA) con su procedencia; de 100 en 100, con `limit` (hasta 500) y `offset` |
| `/compartir.json` | JSON | Cifra del mes cerrado con su texto; responde 404 si aún no hay mes cerrado |
| `/llms.txt`, `/sitemap.xml` | texto / XML | Índice para agentes y mapa del sitio |

Los ficheros del repo `data/catalog.json`, `data/calendar_2027.json`,
`data/comparador.json` y `data/map_countries.json` son las fuentes de los datos servidos.

### Campos de `/data/paises.csv` y `/data/paises.json`

| Campo | Significado |
|---|---|
| `iso` | Código ISO-3166 alfa-2 del país (`ES`, `US`, `GB`…) |
| `nombre_es` | Nombre del país en español |
| `nombre_en` | Nombre del país en inglés |
| `nivel` | Nivel máximo permitido hoy: `L2+`, `L3` o `L4` |
| `robotaxi_comercial` | `true` si hay robotaxi sin conductor comercial en servicio |
| `fuente_oficial` | URL del documento u organismo oficial que respalda la fila |

En `/estado.json` (y su alias `/status.json`) cada fuente trae `id`, `name`, `authority`, `url`, `kind`,
`last_verified_at`, `last_check` y `state` (`ok`, `stale`, `down`, `changed` o `unknown`); arriba del
todo van `status` (`ok` o `alert`), `generated_at`, `fresh_after_days` y `alerts`. Cada
registro de `/api/v1/records` trae `payload` (el informe oficial tal cual) y `provenance`
(`source_url`, `authority`, `verified_at`, `license` y `evidence_hash`).

### Ejemplo de uso

```bash
curl -s https://autodrive.h1756.es/data/paises.csv | head -3
```

```python
import json
import urllib.request

paises = json.load(urllib.request.urlopen("https://autodrive.h1756.es/data/paises.json"))
print([p["nombre_es"] for p in paises if p["robotaxi_comercial"]])
# ['China', 'Estados Unidos', 'Emiratos Árabes Unidos']
```

### Licencias y condiciones de cada fuente

- **Código de este repo:** MIT, ver [LICENSE](LICENSE). Esa licencia cubre el código, **no**
  los datos de terceros que el proyecto cita o descarga.
- **Normas y permisos de `data/catalog.json`:** cada entrada guarda su licencia en
  `provenance.license`: UN public documents (UNECE), Commission Decision 2011/833/EU (UE),
  Open Government Licence v3.0 (Reino Unido), Licence Ouverte 2.0 / Etalab (Francia),
  DGT-Ley 37/2007 (España), § 5 UrhG (Alemania), Government of Japan Standard Terms (Japón),
  KOGL (Corea del Sur), Singapore Open Data Licence (Singapur), California public records /
  CPRA (California) y dominio público 17 U.S.C. § 105 (EE. UU. federal).
- **Informes de incidentes de NHTSA (SGO):** dominio público (17 U.S.C. § 105).
- **TopoJSON del mapa** (`data/world-atlas-countries-110m.json`): ISC, ver
  [data/world-atlas-LICENSE.txt](data/world-atlas-LICENSE.txt).
- **Resto de datos derivados** (`data/map_countries.json` y su salida `/data/paises.*`,
  `data/comparador.json`, `data/calendar_2027.json`): cada fila enlaza a su fuente oficial
  en `fuente_oficial` o `fuente`; al reutilizarlos, cita y enlaza esa fuente original.

## Arrancarlo

### Con Python (3.12 o superior)

Comandos probados tal cual desde la raíz del repo:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

La web queda en <http://127.0.0.1:8080/es/> (y `/en/`), con `/health` y las descargas de
«Usar los datos» en el mismo puerto. Opcional, solo si tienes red: `python -m app.main`
descarga los informes oficiales de NHTSA y los guarda en SQLite (`AUTODRIVE_DB`, por defecto
`data/autodrive.db`), que es lo que alimenta `/api/v1/records` y `/compartir.json`.

### Con Docker

```bash
docker build -t autodrive-web:local .
docker run --rm -p 8080:8080 -v autodrive-datos:/datos autodrive-web:local
```

Igual en <http://127.0.0.1:8080/es/>. El contenedor corre sin root (uid 10001), sirve con
uvicorn en el puerto 8080 y guarda la base en el volumen `/datos`.

## Para quien desarrolla

- [CONTRIBUTING.md](CONTRIBUTING.md) — cómo avisar de un dato equivocado y cómo pasar las pruebas.
- [Estudio de Fase 0](docs/autopilot/estudio.md)
- [Roadmap (Fases 0 a 7)](docs/autopilot/roadmap.md)
- [Mapa de páginas (ES / EN)](docs/autopilot/mapa.md)

## Principios / Principles

1. **Fuente oficial verificada en cada dato / Verified official source on every datum:**
   ningún dato se publica sin enlace directo al organismo emisor y fecha de comprobación.
2. **Independiente de marcas / Brand-agnostic:** medimos el estado regulatorio, permisos y
   cifras oficiales por región y país, no anuncios comerciales.
3. **Fácil de interpretar / Easy to interpret:** lenguaje claro y niveles SAE explicados sin jerga.
4. **Abierto y sin seguimiento / Open & privacy-first:** datos abiertos descargables, sin
   cookies, sin anuncios y sin rastreadores.
