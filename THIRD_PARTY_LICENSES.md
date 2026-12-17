# Registro y Certificación de Licencias de Terceros (Third-Party Licenses)

Este documento acredita documentalmente las licencias legales de todas las librerías de software y fuentes de datos externas empleadas en el pipeline `anid_dialnet_cris_pipeline`, verificando su compatibilidad legal para ejecución, modificación, reutilización abierta y preservación en Zenodo.

## 1. Dependencias directas de software Python (verificadas en metadatos de paquete)

| Paquete | Versión fijada | Licencia oficial (SPDX) | Compatibilidad con MIT | Fuente oficial |
| :--- | :---: | :--- | :---: | :--- |
| `pandas` | `2.2.3` | **BSD-3-Clause** | Compatible | [pandas.pydata.org](https://pandas.pydata.org) |
| `openpyxl` | `3.1.5` | **MIT** | Compatible | [openpyxl.readthedocs.io](https://openpyxl.readthedocs.io) |
| `requests` | `2.32.5` | **Apache-2.0** | Compatible | [requests.readthedocs.io](https://requests.readthedocs.io) |
| `PyYAML` | `6.0.2` | **MIT** | Compatible | [pyyaml.org](https://pyyaml.org/) |
| Python Runtime | `3.12.9` | **PSF-2.0** | Compatible | [python.org](https://www.python.org/psf/) |

*Nota de auditoría:* Las cuatro librerías directas listadas son de código abierto permisivo aprobadas por la OSI. No se incorpora código copiado de repositorios con licencias restrictivas ni propietarias.

## 2. Fuentes de datos y APIs públicas externas

| Fuente / API | Uso en el pipeline | Licencia oficial verificada | Permiso de derivación y cruce | Enlace de verificación |
| :--- | :--- | :--- | :---: | :--- |
| **ANID — Base de Datos Histórica de Proyectos Adjudicados** (`BDH_HISTORICA.csv`, `BDH_PROYECTOS_MILENIO.csv`) | Metadatos oficiales de proyectos adjudicados en Chile (desde 1982) | **CC0-1.0 Universal** (Dominio Público) | Sí, sin restricciones | [LICENSE en ANID-GITHUB](https://github.com/ANID-GITHUB/Historico-de-Proyectos-Adjudicados/blob/master/LICENSE) |
| **OpenAlex API** (`/works`) | Nivel 2: extracción de `awards.funder_award_id` filtrada por el ROR institucional configurado en la autoría del investigador | **CC0 1.0** (Dominio Público) | Sí, sin restricciones | [OpenAlex API Reference](https://help.openalex.org/api/) |
| **ORCID Public API v3.0** (`/fundings`, `/employments`) | Nivel 1: extracción de folios y afiliación institucional declarados por el autor | **CC0 1.0 Universal** (Datos Públicos) + Términos API Pública | Sí, sujeto a normas comunitarias ORCID | [ORCID Public Data Use Policy](https://info.orcid.org/public-data-file-use-policy/) / [Public API ToS](https://info.orcid.org/public-client-terms-of-service/) |

## 3. Resguardo de datos personales en despliegues institucionales (`01_inputs/`)

Al ejecutarse localmente en una institución, el archivo `personas_con_identificadores.csv` puede contener el campo `id_local` (RUT/NIF chileno), que constituye un dato identificatorio personal de uso interno.
- **Uso operativo local:** Destinado exclusivamente a la generación interna de ficheros de integración para la instancia Dialnet CRIS de cada institución usuaria, conforme a su normativa interna de protección de datos.
- **Publicación abierta en GitHub / Zenodo:** El archivo `.gitignore` excluye por defecto `01_inputs/*` (salvo `README_INPUTS.txt`), `02_cache_apis/`, `03_auditoria/`, `04_salida_dialnet_cris/` y archivos binarios/temporales sensibles, y `02_cache_apis/manifest_extraccion.json` no almacena RUTs ni nombres personales.
