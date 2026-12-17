# Pipeline Reproducible de Carga de Financiaciones ANID para Dialnet CRIS

> **Nota de independencia:** Este repositorio corresponde a un proyecto metodológico y de software libre independiente, desarrollado como herramienta genérica de reutilización abierta para universidades e instituciones de investigación en Chile. **No posee afiliación, patrocinio ni representación oficial de ninguna universidad, agencia estatal ni entidad externa.**

Sistema modular, auditable y reproducible para extraer, cruzar, validar y generar los **8 ficheros CSV del módulo de Financiaciones de Dialnet CRIS** a partir de la nómina institucional de investigadores de cualquier universidad chilena y las bases históricas públicas de proyectos adjudicados de **ANID** (ex CONICYT).

## Arquitectura de carpetas

- `01_inputs/` — Archivos primarios de entrada (`personas_con_identificadores.csv`, `BDH_HISTORICA.csv`, `BDH_PROYECTOS_MILENIO.csv`). Ignorados en Git salvo `README_INPUTS.txt`.
- `02_cache_apis/` — Snapshots JSON inmutables de ORCID v3.0 y OpenAlex con fecha UTC y hash SHA-256 (`manifest_extraccion.json` libre de RUTs y nombres personales).
- `03_auditoria/` — `verificados_trazabilidad.csv`, `matriz_trazabilidad_auditoria.xlsx`, `consolidado_visual_dialnet_cris.xlsx`, `discrepancias_revision_humana.csv` (Nivel 3 aislado) y `registro_entorno_ejecucion.json`.
- `04_salida_dialnet_cris/` — Los 8 ficheros CSV limpios en UTF-8 listos para validar e importar en Dialnet CRIS.
- `src/` — Scripts secuenciales (`01_extraccion_apis.py`, `02_cruce_y_auditoria.py`, `03_generar_dialnet_cris.py`, `04_generar_consolidado_visual.py`, `run_pipeline.py`, `utils.py`).
- `tests/` — Batería de pruebas unitarias e integración con datos 100% sintéticos (`test_pipeline.py`).

## Configuración institucional previa

Antes de ejecutar el pipeline, edite [`config.yaml`](./config.yaml) y [`diccionario_entidades.csv`](./diccionario_entidades.csv) con los identificadores persistentes de su institución:
- Nombre oficial y denominación exacta registrada en las bases históricas de ANID (`INSTITUCION_PRINCIPAL`).
- Identificadores institucionales verificados: **ROR**, **OpenAlex Institution ID**, **GRID**, **Ringgold** y variantes textuales frecuentes en ORCID.
- Correo electrónico de contacto (`apis.contact_email`) para el *polite pool* de OpenAlex y el `User-Agent` de ORCID.

## Instalación del entorno

### Opción A — `pip` + entorno virtual (Windows / macOS / Linux)
```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

### Opción B — Conda
```bash
conda env create -f environment.yml
conda activate dialnet-cris-anid
```

## Ejecución paso a paso

1. Copiar los 3 archivos de entrada en `01_inputs/` (ver `01_inputs/README_INPUTS.txt`).
2. Ejecutar las pruebas unitarias para confirmar que el entorno está sano:
   ```bash
   python -m unittest discover -s tests -v
   ```
3. Correr el pipeline completo (extrae APIs, separa Niveles 1/2/3, genera los 8 CSV, compila el consolidado visual y valida con `asserts`; no usar `python -O`):
   ```bash
   python src/run_pipeline.py
   ```
4. **Revisión humana (Nivel 3):** Abrir `03_auditoria/discrepancias_revision_humana.csv`, revisar los proyectos oficiales de su institución en ANID sin `IP` verificado en ORCID/OpenAlex, comprobar `id_local_sugerido`, cambiar `APROBADO` de `PENDIENTE` a `SI` (o `NO`) y volver a ejecutar Fase 3 y Fase 4 (las ejecuciones posteriores de Fase 2 preservan automáticamente las decisiones humanas registradas):
   ```bash
   python src/03_generar_dialnet_cris.py
   python src/04_generar_consolidado_visual.py
   ```
5. **Reproducción determinística desde caché (mismo SHA-256 en los 8 CSV):** En un entorno interno autorizado que disponga de la copia privada de `01_inputs/` y `02_cache_apis/`, ejecutar:
   ```bash
   python src/run_pipeline.py --omitir-descarga-apis
   ```
6. **Validación final en Dialnet CRIS:** Revisar los ficheros en el **Validador** oficial del menú *Integración* del portal Dialnet CRIS institucional antes de solicitar su visibilidad pública.

## Licenciamiento dual

- **Código fuente y pruebas (`src/`, `tests/`):** [MIT License](./LICENSE) — Copyright (c) 2026 Aron Benjamín Salinas Pérez.
- **Documentación metodológica y catálogos (`*.md`, `diccionario_entidades.csv`):** [Creative Commons Attribution 4.0 International (CC-BY 4.0)](./LICENSE-DATA-DOCS.md).

## Agradecimientos y referencias metodológicas

La arquitectura de reproducibilidad, el Plan de Gestión de Software y la política de licenciamiento dual de este repositorio se inspiran en las buenas prácticas de ciencia abierta y gestión ética de datos promovidas por **Ricardo Hartley Belmar** y en la guía comunitaria abierta:

- The Turing Way Community. (2025). *The Turing Way: A handbook for reproducible, ethical and collaborative research*. Zenodo. [https://doi.org/10.5281/zenodo.3233853](https://doi.org/10.5281/zenodo.3233853)
