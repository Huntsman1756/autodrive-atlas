# Estudio de Fase 0 — Observatorio de Conducción Autónoma (Europa, Asia y EEUU)

Fecha: 2026-12-31
Dominio propuesto: `autodrive.h1756.es` (alternativas: `av-atlas.h1756.es`, `driverless.h1756.es`)
Repo abierto propuesto: `autodrive-atlas` (GitHub público, licencia MIT para código y CC BY 4.0 para datos elaborados)
Idiomas: Español (`/es/`) e Inglés (`/en/`)

---

## 1. Público y frase de una línea

- **Frase de una línea:** *Estado real y verificado de la conducción autónoma en Europa, Asia y EEUU, por leyes, permisos y datos oficiales, sin marcas ni ruido comercial.*
- **Qué responde hoy que nadie responde igual:** Permite comparar de un vistazo qué está permitido, qué está en pruebas y qué incidentes oficiales hay en las tres grandes regiones del mundo, en español e inglés, enlazando siempre al documento oficial de cada dato y explicado en lenguaje sencillo.
- **Público principal:**
  1. Ciudadanos curiosos y conductores que quieren saber qué es legal hoy sin leer comunicados de marcas.
  2. Periodistas de motor y tecnología que necesitan una cifra o norma oficial con enlace directo.
  3. Profesionales de movilidad, seguros, ayuntamientos y regulación que comparan Europa, Asia y EEUU.

---

## 2. Fuentes oficiales verificadas

Regla de oro del proyecto: **ningún dato entra sin URL oficial, organismo emisor y fecha de comprobación**. Se distinguen dos tipos de ingestión:
- **Automática (datos abiertos descargables):** el recolector descarga, valida esquema y guarda huella + fecha.
- **Curada con vigilancia automática (normativa y permisos):** un vigilante comprueba cambios en las páginas oficiales y las fichas normativas se actualizan con enlace directo al boletín o ley oficial.

### A. EEUU (Federal y estatal)

| Fuente oficial | Qué aporta | URL verificada (31/12/2026) | Formato | Frecuencia | Licencia / Reutilización |
|---|---|---|---|---|---|
| **NHTSA — Standing General Order 2021-01 (ADS y ADAS)** | Incidentes oficiales reportados de sistemas ADS (L3-L5) y ADAS (L2) en EEUU | `https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/SGO-2021-01_Incident_Reports_ADS.csv` y `..._ADAS.csv` (HTTP 200) | CSV oficial directo | Mensual (última mod.: 30/12/2026) | Dominio público (obra del gobierno federal de EEUU, 17 U.S.C. § 105) |
| **California DMV — Autonomous Vehicles** | Lista de permisos de pruebas (con/sin conductor), permisos de despliegue comercial e informes anuales de desconexiones (*disengagements*) y colisiones | `https://www.dmv.ca.gov/portal/vehicle-industry-services/autonomous-vehicles/` (HTTP 200) | HTML + CSV/PDF | Continua (permisos) / Anual (desconexiones) | Datos públicos estatales de California (CPRA), reutilizables citando fuente |
| **California PUC (CPUC) — AV Passenger Service** | Informes trimestrales de viajes reales de pasajeros, millas sin conductor y tiempos de espera | `https://www.cpuc.ca.gov/regulatory-services/licensing/transportation-licensing-and-analysis-branch/autonomous-vehicle-programs/quarterly-reporting` (HTTP 200) | HTML + tablas/CSV | Trimestral | Datos públicos estatales de California, reutilizables citando fuente |

### B. Europa (Internacional, UE y países clave)

| Fuente oficial | Qué aporta | URL verificada (31/12/2026) | Formato | Frecuencia | Licencia / Reutilización |
|---|---|---|---|---|---|
| **UNECE WP.29 / GRVA** | Reglamentos internacionales: UN R157 (ALKS L3), UN R171 (DCAS L2 avanzado) y UN GTR sobre ADS (adoptado en junio de 2026, sesión 199) | `https://unece.org/transport/vehicle-regulations` (requiere User-Agent de navegador; 403 a clientes sin cabecera) | HTML + PDF | Por sesión (3 veces al año) | Documentos públicos ONU; cita y enlace permitidos |
| **EUR-Lex — Reglamento (UE) 2022/1426 y (UE) 2019/2144** | Homologación europea de sistemas ADS para vehículos totalmente automatizados | `https://eur-lex.europa.eu/eli/reg_impl/2022/1426/oj` (HTTP 200) | HTML / XML ELI | Por reforma | Decisión 2011/833/UE de la Comisión (reutilización libre citando fuente) |
| **Alemania — KBA / Ley AFGBV** | Marco legal nacional de Nivel 4 sin conductor y aprobaciones de zonas operativas | `https://www.gesetze-im-internet.de/afgbv/index.html` (HTTP 200) | HTML / XML | Por reforma | Leyes federales alemanas exentas de derechos de autor (§ 5 UrhG) |
| **Reino Unido — Automated Vehicles Act 2024** | Ley marco de vehículos automatizados (UiC / NUiC y responsabilidad) | `https://www.legislation.gov.uk/ukpga/2024/10/contents` (HTTP 200) | HTML / XML | Por desarrollo reglamentario | Open Government Licence v3.0 (`nationalarchives.gov.uk`) |
| **España — DGT (Programa ES-AV)** | Marco español de autorización de pruebas y pre-homologación de vehículos automatizados | `https://www.dgt.es/muevete-con-seguridad/vehiculos-autonomos/` (HTTP 200) | HTML + PDF | Por actualización | Aviso legal DGT / Ley 37/2007 reutilización sector público |
| **Francia — Légifrance (Décret 2021-873)** | Decreto francés de circulación de sistemas de transporte automatizado | `https://www.legifrance.gouv.fr/jorf/id/JORFTEXT000043729532` (403 a bots simples; accesible vía API PISTE o revisión periódica) | HTML / API | Por reforma | Licence Ouverte 2.0 (Etalab) |

### C. Asia (Países clave)

| Fuente oficial | Qué aporta | URL verificada (31/12/2026) | Formato | Frecuencia | Licencia / Reutilización |
|---|---|---|---|---|---|
| **Japón — MLIT y NPA** | Marco legal de Nivel 4 (*Specified Autonomous Operation*) y permisos de rutas piloto ("RoAD to the L4") | `https://www.mlit.go.jp/en/index.html` y `https://www.npa.go.jp/english/index.html` (HTTP 200) | HTML + PDF | Trimestral / por hito | Government of Japan Standard Terms of Use (compatible con CC BY 4.0) |
| **Singapur — LTA** | *Regulatory Sandbox*, reglas de tráfico para AV y evaluación CETRAN | `https://www.lta.gov.sg/content/ltagov/en/industry_innovations/technologies/autonomous_vehicles.html` (HTTP 200) | HTML | Por actualización | Singapore Open Data Licence / cita de fuente oficial |
| **Corea del Sur — MOLIT** | Zonas piloto de conducción autónoma y hoja de ruta de comercialización Nivel 4 | `https://www.molit.go.kr/english/intro.do` (HTTP 200) | HTML + notas oficiales | Por hito | KOGL (Korea Open Government License) / cita oficial |
| **China — MIIT** | Pilotos nacionales de acceso L3/L4 y estándar obligatorio nacional **GB 44721-2026** (en vigor 01/07/2027) | `https://www.miit.gov.cn/` (HTTP 200) | HTML + comunicados oficiales | Por hito | Documentos normativos públicos; resumen factual citando fuente oficial |

---

## 3. Volumen real medido y disco a 1 año

Medición directa realizada el **31/12/2026** contra las fuentes reales:

| Fuente | Medición real hoy | Crecimiento estimado en 1 año |
|---|---|---|
| NHTSA SGO ADS (`SGO-2021-01_Incident_Reports_ADS.csv`) | **3,51 MB** (8.112 líneas) | ~1,5 MB/año |
| NHTSA SGO ADAS (`SGO-2021-01_Incident_Reports_ADAS.csv`) | **3,10 MB** (4.143 líneas) | ~1,2 MB/año |
| EUR-Lex Reg. 2022/1426 (HTML de referencia) | **1,22 MB** | Estable (solo si hay enmienda) |
| CPUC Quarterly Reporting (página + tablas) | **0,11 MB** (índice) + ~5-10 MB/año en CSVs | ~10 MB/año |
| Fichas normativas estructuradas (Europa + Asia + EEUU en JSON/SQLite) | ~0,5 MB | ~2 MB/año |
| Evidencias / copias de respaldo de metadatos (`sha256`, fechas, cabeceras) | ~2 MB | ~10 MB/año |
| **Total estimado al año (base + histórico + backups)** | **~10 MB inicial** | **< 40 MB en 1 año** |

Conclusión técnica: el peso en disco es mínimo y cabe sin ningún problema en `h1756-vps2`.

---

## 4. Competencia

| Competidor | Qué cubre | Qué da gratis | Qué cobra | Hueco que deja |
|---|---|---|---|---|
| **AV Observatory** (`av-observatory.com`) | Incidentes y permisos en EEUU y algo de Europa | Paneles y datos limpios de EEUU | Gratis / proyectos | Solo inglés, muy centrado en EEUU y casi sin Asia ni explicación sencilla |
| **RegWatch** (`regwatch.io`) | Normativa automotriz global (UE, UNECE, NHTSA, MIIT) | Resúmenes puntuales | SaaS de pago B2B | Pensado para ingenieros y empresas, no abierto ni para el público general |
| **CCAM Knowledge Base** (`connectedautomateddriving.eu`) | Proyectos y regulación europea | Todo gratis | Gratis (UE) | Solo Europa, diseño institucional denso, sin comparativa directa con Asia y EEUU |
| **Robotaxi Tracker / medios de motor** | Flotas de Waymo, Tesla, Baidu, etc. | Artículos y mapas | Publicidad / suscripción | Centrados en marcas/empresas y noticias, no en el estado regulatorio y verificable por región |

**Ventaja diferencial nuestra:**
1. Comparativa equilibrada **Europa vs. Asia vs. EEUU**.
2. **Independiente de marcas y modelos** (foco en niveles SAE, leyes vigentes, permisos y cifras oficiales).
3. **Bilingüe ES / EN** desde el día 1.
4. **Trazabilidad total**: cada dato enlaza a su fuente oficial con fecha de comprobación.
5. **Lenguaje claro y fácil de interpretar** (semáforos, niveles explicados sin jerga, modo claro/oscuro, 100% abierto y sin publicidad).

---

## 5. Cómo llegará gente (obligatorio para decidir «sí»)

### A. Las 20 búsquedas reales («páginas estrella»)

| # | Búsqueda real | Idioma | Página que la responde |
|---|---|---|---|
| 1 | conduccion autonoma europa vs eeuu vs asia | ES | `/es/` (Portada comparativa) |
| 2 | conduccion autonoma legal en espana 2026 2027 | ES | `/es/europa/espana/` |
| 3 | coches autonomos nivel 3 nivel 4 diferencia | ES | `/es/niveles/` |
| 4 | conduccion autonoma en europa normativa | ES | `/es/europa/` |
| 5 | conduccion autonoma en china leyes nivel 4 | ES | `/es/asia/china/` |
| 6 | conduccion autonoma en japon nivel 4 | ES | `/es/asia/japon/` |
| 7 | robotaxis legales en eeuu estados | ES | `/es/eeuu/` |
| 8 | accidentes coches autonomos datos oficiales nhtsa | ES | `/es/accidentes/` |
| 9 | quien tiene la culpa si choca un coche autonomo | ES | `/es/responsabilidad/` |
| 10 | son seguros los coches autonomos estadisticas | ES | `/es/preguntas/` |
| 11 | autonomous driving regulation europe vs us vs asia | EN | `/en/` (Home comparison) |
| 12 | level 3 vs level 4 autonomous driving explained | EN | `/en/levels/` |
| 13 | self driving car accidents statistics nhtsa | EN | `/en/accidents/` |
| 14 | who is liable in a self driving car accident | EN | `/en/liability/` |
| 15 | are self driving cars safer than humans data | EN | `/en/faq/` |
| 16 | uk automated vehicles act 2024 status | EN | `/en/europe/uk/` |
| 17 | china gb 44721 2026 autonomous driving standard | EN | `/en/asia/china/` |
| 18 | japan level 4 autonomous driving permits mlit | EN | `/en/asia/japan/` |
| 19 | germany afgbv level 4 autonomous driving law | EN | `/en/europe/germany/` |
| 20 | where are driverless robotaxis legal right now | EN | `/en/comparison/` |

### B. El dato del mes compartible (`/compartir.json`)

Cada mes se actualiza automáticamente una cifra verificada y citable:
- **Dato mensual automático:** Total de incidentes ADS reportados a la NHTSA en el último mes cerrado (y variación respecto al mes anterior) + resumen de cambios normativos oficiales registrados ese mes en Europa, Asia y EEUU.
- Ejemplo de frase generada: *"En diciembre de 2026, EEUU registró X incidentes oficiales de sistemas ADS (NHTSA SGO); Europa, Asia y EEUU suman Y marcos legales de Nivel 4 activos."*

### C. 3 sitios concretos donde está el público

1. **Comunidades en español de movilidad, motor y tecnología** (p. ej. ForoCoches sección motor/eléctricos, Menéame tecnología, canales de Telegram de movilidad eléctrica y transporte): sirve para zanjar debates sobre «por qué en EEUU o China hay robotaxis y en Europa no» con leyes reales y sin fanatismo de marcas.
2. **Subreddits y foros internacionales en inglés** (`r/SelfDrivingCars`, Hacker News): les sirve la comparativa neutral Europa–Asia–EEUU con enlaces a fuentes primarias y descarga abierta en CSV/JSON.
3. **Periodistas de motor, tecnología y asociaciones de seguridad vial / movilidad en España y Europa** (p. ej. redacciones de motor/tecnología y observatorios de movilidad): les ahorra horas de búsqueda al tener todas las normas oficiales (UNECE, EUR-Lex, DGT, NHTSA, MIIT, MLIT) en un mismo sitio con fecha de verificación.

### D. Objetivo de personas al día a 3 meses

- **Objetivo (`personas`):** **80 personas al día** a los 3 meses del lanzamiento (combinando tráfico orgánico en español e inglés). Es un objetivo realista para un nicho informativo bilingüe con 20 páginas estrella.

---

## 6. Arquitectura técnica y calidad (Back, Front, UI/UX, QA)

1. **Back y datos (Python / FastAPI + SQLite o generación híbrida SSR):**
   - HTML renderizado en servidor (funciona sin JavaScript, rápido y perfecto para SEO).
   - Recolector automático idempotente para NHTSA SGO CSV (mensual) y vigilante de cambios de cabeceras/hashes para el resto de portales oficiales.
   - Registro de procedencia obligatorio en cada registro (`source_url`, `authority`, `verified_at`, `evidence_hash`).
   - API de datos abiertos (`/api/v1/...` y descargas `.csv` / `.json`) y `/health`, `/status.json`, `/compartir.json`.
   - Aviso automático si una fuente cae o cambia de columnas (nunca publica datos a medias).
2. **Front, UI y UX (Bilingüe ES/EN, fácil de interpretar):**
   - Diseño limpio según `templates/front-style.md` (§11 ciudadano): modo claro y oscuro, tipografía legible, alto contraste (WCAG AA).
   - Comparativa visual inmediata de las 3 regiones (tarjetas + matriz visual por nivel SAE L2+ / L3 / L4).
   - Selector de idioma visible (`ES` / `EN`) con `hreflang` correcto en cada página.
   - Glosario integrado en lenguaje sencillo (sin siglas sin explicar).
   - Cada dato muestra su «sello de fuente oficial» desplegable o clicable con organismo y fecha.
3. **QA multi-dispositivo y multi-navegador:**
   - Suite automatizada con **Playwright** en CI (`ci/netcup` / sesión QA) probando **Chromium, Firefox y WebKit (Safari)** en **3 tamaños**: móvil (`390x844`), tablet (`768x1024`) y escritorio (`1440x900`), en **modo claro y modo oscuro**, en **ES y EN**.
   - Auditoría **Lighthouse** (rendimiento, accesibilidad, SEO y buenas prácticas ≥ 90).
   - Verificación manual de 5 datos contra las fuentes oficiales antes de publicar.

---

## 7. Riesgos y cómo se controlan

| Tipo | Riesgo | Mitigación |
|---|---|---|
| **Legal / Datos personales** | Los CSV de NHTSA contienen descripciones de accidentes | NHTSA ya publica los CSV redactando datos personales (PII). Nosotros además solo agregamos estadísticas por región/mes/severidad y nunca publicamos datos personales ni matrículas. Sin cookies, sin anuncios, sin seguimiento (regla `h1756.es`). |
| **Legal / Licencias** | Copiar texto literal de una web oficial con restricciones | Nunca copiamos textos completos: resumimos hechos objetivos en nuestras propias palabras y enlazamos a la URL oficial. Para CSVs de dominio público (NHTSA), citamos fuente y licencia. |
| **Técnico** | Portales como UNECE o Légifrance devuelven `403` a peticiones sin navegador | Separar ingestión automática (NHTSA CSV directo) de catálogo normativo versionado en Git con vigilancia de disponibilidad y revisión periódica con evidencia fechada. |
| **Reputación** | Que alguien acuse a la web de favorecer o atacar a una marca (Tesla, Waymo, Baidu…) | Enfoque 100% **agnóstico de marca** en portada y comparativas: se mide el marco legal y los datos agregados por región/país. Cuando una fuente oficial incluye datos por operador, se agregan a nivel regional o se muestran solo como estadística oficial sin opiniones. |

---

## 8. Cómo ejecutarlo: `autopilot-local` vs. `netcup`

- **`autopilot-local` (`G:\_Proyectos\autopilot-local`):** solo coge tareas **sin** etiqueta `autopilot`, abre PRs pero **nunca fusiona ni despliega** a producción.
- **`netcup` (VPS de oficina):** ejecuta las tareas con etiqueta `autopilot`, pasa `ci/netcup`, fusiona y `h1756-deploy` sube la web sola a `h1756-vps2`.
- **Opciones:**
  - **Híbrido (recomendado):** `netcup` lleva datos, back, infra y SEO (`autopilot`); `autopilot-local` ayuda en tareas sin etiqueta `autopilot` (front, docs).
  - **Solo local para programar:** todas las tareas sin etiqueta `autopilot` para que las haga `autopilot-local`, y `netcup` solo corre `ci/netcup` y despliega cuando se fusiona cada PR.

## 9. Decisión del dueño

1. **Confirmar subdominio:** `autodrive.h1756.es` (o alternativa `av-atlas.h1756.es` / `driverless.h1756.es`).
2. **Confirmar modo de trabajo:** híbrido (`netcup` + `autopilot-local`) o solo `autopilot-local` para programar (manteniendo `ci/netcup` + `h1756-deploy` para subir a producción).
