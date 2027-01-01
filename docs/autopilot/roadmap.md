# Roadmap — Observatorio de Conducción Autónoma (`autodrive.h1756.es`)

## Ahora (01/01/2027)

Antes de proponer, comprueba la orden o la página de verdad: si ya funciona, no es una tarea.

**Ya hecho, no proponerlo:** Fases 1 a 3 enteras: modelo con procedencia, recolector de la NHTSA, catálogo normativo, `/estado.json`, `/compartir.json`, Docker, despliegue, páginas en español e inglés, mapa, calendario y comparador.

**Lo siguiente, por orden:**

1. Ficha de cada país con su norma, su fecha y qué cambia para quien conduce (#11).
2. Accidentes: evolución por mes, separando conducción automatizada (ADS) y asistida (ADAS), con gráfico y descarga CSV.
3. Normas nuevas de otros países de la UE, cada una con su documento oficial.
4. Aviso cuando cambie el documento oficial de una norma ya publicada.

Plan completo de Fases 0 a 7 según `templates/plan-proyecto.md`.

| Fase | Qué se construye | Etiqueta | Quién |
|---|---|---|---|
| **0** | Estudio de fuentes oficiales, competencia, demanda y decisión del dueño | `decision:owner` | Estudio hecho; decide el dueño |
| **1** | Datos: esquema con procedencia obligatoria, recolector NHTSA SGO (idempotente), catálogo normativo verificado (Europa, Asia, EEUU), tests con muestras reales, alertas de caída y `/status.json` | `cat:data` | autopilot |
| **2** | Infra: repo público en GitHub (`autodrive-atlas`), `Dockerfile`, `deploy/compose.production.yml`, `scripts/ci/run-checks.sh`, alta en `h1756-vps2` (`autodrive.h1756.es`), `/health`, backups, aviso legal y privacidad | `cat:infra` | autopilot |
| **3** | Back, páginas SSR y SEO técnico bilingüe (`es`/`en`): URLs fijas, `hreflang`, `canonical`, `sitemap.xml`, `robots.txt`, `llms.txt`, `BreadcrumbList` + `Dataset`, descargas CSV/JSON y `/compartir.json` | `cat:back`, `cat:seo` | autopilot |
| **4** | Front, UI y UX: página piloto (Portada comparativa ES/EN) revisada primero; luego vistas por región, país, niveles SAE, datos de incidentes y glosario. Claro/oscuro, sin jerga, sello de fuente verificada | `cat:front`, `cat:a11y` | Front + revisión |
| **5** | QA multi-dispositivo y multi-navegador: Playwright en Chromium, Firefox y WebKit a 390px, 768px y 1440px (claro/oscuro, ES/EN), Lighthouse ≥ 90, accesibilidad teclado/contraste y cotejo manual de 5 datos contra fuentes oficiales | `cat:qa` | Sesión QA |
| **6** | Lanzamiento: Search Console (`autodrive.h1756.es`), sitemap, indexación de 5 páginas clave, `listed: true` en `h1756.es`, publicación en los 3 sitios definidos y alta en `seo_weekly.py` / `weekly_qa.py` | `cat:lanzamiento` | Agente y dueño |
| **7** | Medir a 2 semanas, 6 semanas y 3 meses (objetivo: 80 personas/día) | `cat:seo` | Sesión de medición |

## Tareas previstas al aprobar Fase 0

1. **Issue índice** (`keep`, sin `autopilot`): tabla de seguimiento de todas las fases.
2. **Fase 1 — Datos:**
   - `1.1` Modelo de datos y contrato de procedencia obligatoria (`source_url`, `authority`, `verified_at`, `evidence_hash`).
   - `1.2` Recolector automático idempotente de NHTSA SGO (ADS y ADAS) con tests sobre muestra real en `tests/fixtures/`.
   - `1.3` Catálogo normativo oficial inicial verificado (Europa: UE/UNECE/DE/UK/ES/FR; Asia: JP/CN/KR/SG; EEUU: Federal/CA) con validador de esquema y comprobador de enlaces.
   - `1.4` Endpoint `/status.json`, `/compartir.json` y alerta automática si falla una fuente.
3. **Fase 2 — Infra:**
   - `2.1` `Dockerfile`, `deploy/compose.production.yml` y `scripts/ci/run-checks.sh`.
   - `2.2` Alta en `h1756-deploy` (`autodrive.h1756.es`), `/health`, backups de `/data/autodrive` y página legal sin cookies.
4. **Fase 3 — Páginas SSR y SEO técnico:**
   - `3.1` Rutas SSR bilingües (`/es/...` y `/en/...`) con `hreflang`, `canonical`, `sitemap.xml` y `llms.txt`.
   - `3.2` Datos estructurados (`BreadcrumbList`, `Dataset`) y descargas abiertas CSV/JSON.
5. **Fase 4 — Front, UI y UX:**
   - `4.1` Página piloto: Portada comparativa Europa vs. Asia vs. EEUU (ES/EN, claro/oscuro).
   - `4.2` Fichas de región, país, guía visual de niveles SAE, panel de **Accidentes y seguridad**, **Responsabilidad legal** y **Preguntas frecuentes**.
6. **Fase 5 — QA:**
   - `5.1` Suite Playwright multi-navegador (Chromium, Firefox, WebKit) y multi-dispositivo (móvil, tablet, escritorio).
   - `5.2` Lighthouse, accesibilidad WCAG AA y cotejo manual de 5 datos contra fuentes oficiales.
7. **Fase 6 — Lanzamiento:**
   - `6.1` Search Console, alta en portada `h1756.es` (`listed: true`) y difusión en los 3 canales.
8. **Fase 7 — Medición:**
   - `7.1` Revisión a 2 semanas, 6 semanas y 3 meses.
