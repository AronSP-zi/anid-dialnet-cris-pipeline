# Plan de Gestión de Software (PGS) — Pipeline Reproducible de Carga de Financiaciones ANID para Dialnet CRIS

## 1. Identificación y propósito del software

- **Nombre del software:** `anid_dialnet_cris_pipeline`
- **Autoría y mantenimiento:** Aron Benjamín Salinas Pérez (proyecto metodológico independiente de código abierto).
- **Propósito:** Proveer un flujo reproducible, auditable y parametrizable para que cualquier universidad o centro de investigación chileno cruce su nómina de investigadores con bases públicas de ANID, ORCID y OpenAlex (filtrando por el ROR institucional en la autoría), generando los 8 ficheros CSV del módulo de Financiaciones de Dialnet CRIS, una matriz de trazabilidad por nivel de certeza y un consolidado visual en Excel.
- **Público objetivo:** Equipos de bibliotecas universitarias, direcciones o vicerrectorías de investigación, administradores de sistemas CRIS y auditores de calidad de datos científicos.

## 2. Política de licenciamiento dual y cumplimiento legal

El repositorio separa explícitamente el régimen legal del software y el de la documentación y catálogos versionados:

1. **Código fuente (`src/`, `tests/`):** Licenciado bajo **MIT License** ([LICENSE](./LICENSE)). Se descarta el uso de Creative Commons para código ejecutable por no cubrir cláusulas específicas de software, compilación ni distribución.
2. **Documentación y catálogos versionados (`*.md`, `diccionario_entidades.csv`):** Licenciados bajo **CC-BY 4.0 Internacional** ([LICENSE-DATA-DOCS.md](./LICENSE-DATA-DOCS.md)), permitiendo reutilización, adaptación institucional y derivación abierta (evitando `CC-BY-ND`).
3. **Dependencias directas y fuentes externas:** Registradas en [THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md) (`pandas` BSD-3-Clause, `openpyxl` MIT, `requests` Apache-2.0, `PyYAML` MIT; datos ANID, OpenAlex y ORCID bajo **CC0-1.0**).

## 3. Control de versiones, reproducibilidad y pruebas

- **Versionado semántico (SemVer):** `MAJOR.MINOR.PATCH` (p. ej., `v1.0.0` para la liberación base estable).
- **Dependencias directas fijadas:** Versiones declaradas en [requirements.txt](./requirements.txt) y [environment.yml](./environment.yml) (`Python 3.12.9`), con codificación `UTF-8` obligatoria declarada en [config.yaml](./config.yaml).
- **Snapshots inmutables sin datos personales (PII):** Todas las consultas a ORCID y OpenAlex se guardan localmente en `02_cache_apis/` con `timestamp_utc` y hash `SHA-256` sin exponer RUTs ni nombres personales en `manifest_extraccion.json`, permitiendo reproducir en el entorno interno de cada institución exactamente los mismos 8 CSV mediante `--omitir-descarga-apis`.
- **Pruebas unitarias y `asserts`:** Antes de cada liberación debe pasar al 100% `python -m unittest discover -s tests -v` (sobre datos 100% sintéticos), la batería de `asserts` de Fase 3 (ejecutada sin `python -O`) y, en despliegues locales, el **Validador oficial de Integración de Dialnet CRIS**.

## 4. Preservación inmutable y asignación de DOI en Zenodo

Para sellar cada versión del software y su metodología con DOI persistente:

1. Publicar el repositorio en GitHub incluyendo exclusivamente el código, pruebas sintéticas, licencias, `config.yaml` genérico, `diccionario_entidades.csv`, [.zenodo.json](./.zenodo.json) y [CITATION.cff](./CITATION.cff). El archivo [.gitignore](./.gitignore) excluye `01_inputs/*` (excepto `README_INPUTS.txt`), `02_cache_apis/`, `03_auditoria/`, `04_salida_dialnet_cris/` y binarios sensibles para impedir la filtración de RUTs o datos internos.
2. Ingresar a [Zenodo](https://zenodo.org/), vincular la cuenta de GitHub y activar la preservación automática del repositorio.
3. En GitHub, crear un **Release** etiquetado con versión semántica (`v1.0.0`) adjuntando las notas de cambios.
4. Zenodo archivará el paquete leyendo `.zenodo.json`, asignará un **DOI persistente** (de versión y conceptual) y registrará públicamente las licencias del software y la documentación.

## 5. Mantenimiento y operación institucional

- **Actualización periódica de insumos:** Ante cada actualización trimestral de `BDH_HISTORICA.csv` publicada por ANID o renovación de la nómina local de investigadores (`personas_con_identificadores.csv`), las instituciones usuarias pueden re-ejecutar el pipeline conservando automáticamente las decisiones humanas previas registradas en `discrepancias_revision_humana.csv`.
- **Manejo de cambios en APIs:** Si ORCID u OpenAlex modifican su esquema JSON, `01_extraccion_apis.py` lanza `ErrorEsquemaAPI` y detiene el proceso de forma segura para adaptar el parser antes de emitir nuevos CSV.
