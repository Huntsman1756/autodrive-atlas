# Contribuir en AutoDrive Atlas

Gracias por ayudar. Hay dos formas de aportar: avisar de un dato equivocado o mandar un
cambio de código o de datos.

## Avisar de un dato equivocado

Cada dato publicado enlaza a su fuente oficial (`fuente_oficial` en `/data/paises.*`,
`fuente` en `data/calendar_2027.json` y `provenance.source_url` en `data/catalog.json`).
Para avisar de un error:

1. Busca el documento oficial que lo contradice (boletín, norma, web del organismo emisor).
2. Abre un *issue* en <https://github.com/h1756/autodrive-atlas/issues> indicando:
   - la página o descarga donde lo ves (`https://autodrive.h1756.es/es/mapa/`, `/data/paises.csv`…),
   - el valor actual y el valor correcto,
   - el enlace al documento oficial que lo demuestra y la fecha de consulta.

Sin enlace oficial no se cambia un dato: es la regla del proyecto.

## Cómo pasar las pruebas

Desde la raíz del repo, con las dependencias de `requirements.txt` instaladas (y `pytest`):

```bash
pip install -r requirements.txt pytest
python3 -m pytest -q -m "not network"
python3 scripts/validate_data.py
```

Con `docker` instalado también puedes validar el compose de despliegue:

```bash
RELEASE=ci docker compose -f deploy/compose.production.yml config -q
```

`bash scripts/ci/run-checks.sh` encadena todas las comprobaciones sin red ni credenciales;
las pruebas que necesitan red se saltan solas.

## Enviar un cambio

- Un cambio pequeño por *pull request*, con un mensaje de commit tipo Conventional Commit.
- Si añades o cambias una norma, un país o un hito, edita el JSON de `data/` y añade la
  prueba que lo cubre; los tests cruzan los datos contra `data/*.json`.
- Si cambias una página o un dato visible de la web, actualiza su entrada en
  `docs/autopilot/mapa.md`.
- No subas secretos ni claves: el repo no guarda credenciales.
