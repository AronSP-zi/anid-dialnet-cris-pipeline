# Bitácora Técnica y Metodología — Pipeline Reproducible de Carga de Financiaciones ANID para Dialnet CRIS

## 1. Resumen (Overview)

Este documento especifica una arquitectura abierta, independiente y reproducible para la extracción desde APIs científicas abiertas, cruce determinístico por niveles de certeza, aislamiento de casos nominales para revisión humana y exportación validada de los **8 ficheros CSV del módulo de Financiaciones de Dialnet CRIS** (sistema de gestión curricular e información científica desarrollado por Fundación Dialnet), diseñada para cualquier universidad chilena que requiera integrar su nómina de investigadores con el histórico público de proyectos adjudicados de **ANID**. La integración mediante ficheros CSV habilita tanto la trazabilidad presupuestaria por investigador y unidad académica como la exportación curricular normalizada (**CVN**).

## 2. Planteamiento del Problema (Problem Statement)

Numerosas universidades chilenas carecen de un Sistema de Gestión de Investigación (**SGI**) conectado directamente a Dialnet CRIS que unifique el histórico nacional de proyectos adjudicados con los identificadores internos de su planta académica. Al cruzar fuentes públicas surgen tres obstáculos estructurales:

1. **Ausencia de identificadores personales en fuentes estatales:** Las bases abiertas de la Agencia Nacional de Investigación y Desarrollo de Chile (**ANID**, continuadora legal desde 2020 de la Comisión Nacional de Investigación Científica y Tecnológica, **CONICYT**) —`01_inputs/BDH_HISTORICA.csv` (Base de Datos Histórica de proyectos adjudicados desde 1982) y `01_inputs/BDH_PROYECTOS_MILENIO.csv` (núcleos e institutos Milenio)— carecen de Rol Único Tributario (**RUT**, identificador civil chileno) y de **ORCID**. Solo registran el código de proyecto (`CODIGO_PROYECTO`), el nombre del responsable en texto plano (`NOMBRE_RESPONSABLE`) y la institución adjudicataria (`INSTITUCION_PRINCIPAL`).
2. **Homonimia y variaciones nominales:** En las nóminas institucionales (`01_inputs/personas_con_identificadores.csv`) coexisten variaciones de segundo nombre, omisión de apellido materno, diferencias de acentuación y alcances de apellidos entre distintos académicos (p. ej., *Pedro González Rojas* frente a *Diego González Rojas*). Un cruce automático basado exclusivamente en similitud textual introduce falsos positivos inaceptables en un sistema CRIS público.
3. **Duplicados y códigos nulos en ANID:** Ambas tablas históricas presentan códigos repetidos entre sí (donde una fuente informa monto o duración y la otra los omite) y marcadores sin código válido (`SININFORMACION`, `NO APLICA`, `-`).

## 3. Alcance y Exclusiones (Goals & Non-Goals)

* **Dentro de alcance (Goals):**
  - Vincular proyectos históricos de ANID/CONICYT con investigadores de la nómina institucional (`id_local` equivalente al RUT normalizado, `ORCID` y `OPENALEX`) priorizando estrictamente identificadores persistentes verificables.
  - Aislar en una bandeja auditable los proyectos adjudicados a la institución cuyo Investigador Principal (**IP**) carece de vínculo confirmado por identificador persistente.
  - Emitir y validar localmente los 8 ficheros CSV en codificación UTF-8 requeridos por el módulo de Financiaciones de Dialnet CRIS previo a su paso por el Validador oficial del portal institucional.
* **Fuera de alcance (Non-Goals):**
  - **Brecha ciega sin identificadores persistentes:** Los investigadores de la nómina que carecen simultáneamente de `ORCID` y `OPENALEX` no pueden vincularse automáticamente en Niveles 1 ni 2; solo se sugieren para revisión humana en Nivel 3 cuando figuran nominalmente como responsables de un proyecto con `INSTITUCION_PRINCIPAL` igual a la universidad configurada.
  - **Fondos no incluidos en BDH ANID:** No cubre fondos concursables internos de cada universidad, contratos privados directos con empresas ni agencias internacionales ausentes de las bases históricas de ANID.
  - **Grupos, clasificaciones y publicaciones:** Los ficheros opcionales `financiaciones_clasificaciones.csv` y `financiaciones_grupos.csv` se emiten vacíos (solo cabecera), y la asociación entre publicaciones y proyectos se gestiona posteriormente dentro del portal Dialnet CRIS.

## 4. Alternativas Consideradas (Alternatives Considered)

- **Integración directa mediante conector SGI o carga manual web:** Cuando no existe un SGI histórico normalizado desde la década de 1980, la digitación manual desde la interfaz web no escala a cientos de proyectos ni habilita la exportación al CVN en Dialnet CRIS (que exige carga estructurada mediante ficheros de integración).
- **Uso de APIs propietarias (Scopus / SciVal) frente a ORCID + OpenAlex:** Aunque algunas instituciones registran alta cobertura de *Scopus Author ID*, dichas APIs requieren suscripción comercial y llaves privadas que impiden la auditoría reproducible abierta, mientras que OpenAlex permite consultar gratuitamente bajo licencia CC0 utilizando tanto `OpenAlex ID` como el `ORCID` de cada investigador.
- **Emparejamiento difuso automático (*fuzzy matching*) por nombre:** Descartado para carga directa. Sin RUT ni ORCID en ANID, fijar un umbral léxico arbitrario mezcla homónimos con vínculos verificados; se optó por confinar toda sugerencia nominal al Nivel 3 bajo aprobación humana explícita.

## 5. Arquitectura Propuesta (Proposed Architecture)

### 5.1 Niveles de certeza e invariantes de aislamiento

Cada par investigador–proyecto se clasifica en uno de tres niveles mutuamente excluyentes según los parámetros definidos en [`config.yaml`](./config.yaml):

| Código interno | Fuente y llave primaria | Validación de afiliación institucional | Carga automática a CSV | Destino si no cumple |
| :--- | :--- | :--- | :---: | :--- |
| `NIVEL_1_ORCID` | `ORCID` (`/fundings` API v3.0) + `CODIGO_PROYECTO` normalizado | Empleo institucional en `/employments` (`ror_code`, `ringgold_id`, `grid_id` o `variantes_texto_orcid`) o `INSTITUCION_PRINCIPAL` incluye a la universidad en ANID | **Sí** | Descartado si carece de afiliación institucional en ambas fuentes |
| `NIVEL_2_OPENALEX_ROR` | `OPENALEX` (u `ORCID` en `/works`) + `awards.funder_award_id` | Presencia obligatoria del `ror_id` / `openalex_id` institucional en el bloque `authorships` del propio investigador + obra no retractada (`is_retracted = false`) | **Sí** | Descartado si el ROR pertenece solo a un coautor o la obra está retractada |
| `NIVEL_3_REVISION_HUMANA` | Índice BDH con `INSTITUCION_PRINCIPAL` local sin `IP` verificado en Niveles 1–2 | Confirmada en ANID para el proyecto, sin identificador persistente para el `IP` | **No** | Aislado en `03_auditoria/discrepancias_revision_humana.csv` hasta marca `APROBADO=SI` |

### 5.2 Flujo secuencial de las 4 fases

1. **Indexación canónica compartida ([src/utils.py](./src/utils.py)):** `indexar_bdh_canonico` unifica `BDH_HISTORICA.csv` y `BDH_PROYECTOS_MILENIO.csv`, excluye códigos inválidos (`SININFORMACION`, `NO APLICA`, `0`, `-`) y desempata códigos repetidos mediante la tupla de 4 niveles `(tiene_monto > 0, tiene_duracion > 0, es_bdh_historica, agno_mas_reciente)`.
2. **Fase 1 — Descarga de snapshots ([src/01_extraccion_apis.py](./src/01_extraccion_apis.py)):** Consulta ORCID v3.0 (`/fundings`, `/employments`) y OpenAlex (`/works`, paginación pública `page=1..50`, hasta 10.000 obras por autor) guardando respuestas JSON crudas en `02_cache_apis/orcid/` y `02_cache_apis/openalex/` junto con `02_cache_apis/manifest_extraccion.json` (libre de RUTs y nombres propios).
3. **Fase 2 — Cruce y auditoría ([src/02_cruce_y_auditoria.py](./src/02_cruce_y_auditoria.py)):** Extrae y normaliza folios desde la caché, aplica exclusiones de colisión (`exclusiones_auditadas` y filtro temporal extranjero), asigna rol `IP` o co-investigador (`INV`) y exporta `03_auditoria/verificados_trazabilidad.csv`, `03_auditoria/discrepancias_revision_humana.csv` (pre-llenando `id_local_sugerido` por coincidencia estricta de apellidos y nombre solo para revisión humana y preservando decisiones `APROBADO=SI/NO` previas) y `03_auditoria/matriz_trazabilidad_auditoria.xlsx`.
4. **Fase 3 — Exportación y validación CRIS ([src/03_generar_dialnet_cris.py](./src/03_generar_dialnet_cris.py)):** Consume `03_auditoria/verificados_trazabilidad.csv` más las filas de `03_auditoria/discrepancias_revision_humana.csv` con `APROBADO=SI` (exigiendo un RUT válido perteneciente a la nómina institucional en `id_local_sugerido`), escribe los 8 CSV en `04_salida_dialnet_cris/` y ejecuta `validar_paquete_dialnet_con_asserts`.
5. **Fase 4 — Consolidado visual ([src/04_generar_consolidado_visual.py](./src/04_generar_consolidado_visual.py)):** Compila `03_auditoria/consolidado_visual_dialnet_cris.xlsx` como reporte ejecutivo de inspección visual sin modificar los CSV de carga.

## 6. Riesgos y Mitigaciones (Risks & Mitigations)

- **Sobre-atribución por coautoría en Nivel 2 (`awards` a nivel de artículo):** OpenAlex asocia los folios financiadores a la publicación completa, no al autor individual. Con `solo_institucion_principal_local: false` (modo extendido predeterminado en [config.yaml](./config.yaml)), un investigador local que coautoriza un artículo con colegas externos recibe rol `INV` en los proyectos agradecidos en esa obra. *Mitigación:* los proyectos liderados por terceros se marcan con `colaborativo = S`, `colaborativo_rol = participante` e `importe_visible = N` (evitando sumar presupuestos externos como ingresos propios), y activar `solo_institucion_principal_local: true` permite restringir la carga exclusivamente a proyectos donde la universidad es institución principal.
- **Colisiones numéricas con agencias extranjeras:** Un proyecto foráneo (p. ej., NSF, NIH o agencias europeas) puede compartir secuencia numérica con un código histórico de ANID. *Mitigación:* `es_colision_temporal_agencia_extranjera` descarta en Niveles 1 y 2 financiadores no chilenos cuya brecha con el año ANID supere `[-2, +20]` años (`max_brecha_agnos_agencia_extranjera`), complementado con la lista declarativa `exclusiones_auditadas` en [config.yaml](./config.yaml).
- **Supresión de `IP` sin identificadores:** Si un coautor `INV` vincula un proyecto institucional en Nivel 2 pero el `IP` oficial carece de ORCID/OpenAlex, el proyecto igualmente ingresa a Nivel 3 para permitir la revisión y aprobación manual de su `IP`.
- **Perfiles ORCID inexistentes/fusionados (`HTTP 404/409`) o sin historial laboral:** `RecursoNoEncontradoAPI` registra el evento en `manifest_extraccion.json["errores"]` con un snapshot vacío sin abortar el lote; si un investigador no declaró empleo institucional en ORCID, sus proyectos externos no entran por Nivel 1.

---

## 7. Plan de Implementación Detallado (Detailed Implementation Plan)

### 7.1 Contrato de los 8 ficheros CSV de salida (`04_salida_dialnet_cris/`)

Los nombres de columna exactos se definen en `ESQUEMAS_DIALNET` dentro de [src/03_generar_dialnet_cris.py](./src/03_generar_dialnet_cris.py):

| Fichero CSV | Condición en Dialnet CRIS | Contenido exportado | Llaves primarias y foráneas verificadas |
| :--- | :---: | :--- | :--- |
| `financiaciones-tipos.csv` | **Obligatorio** | Catálogo de tipos de financiación (6 filas base) | PK: `id` (`tipo_comun` obligatorio) |
| `financiaciones.csv` | **Obligatorio** | Proyectos únicos ANID/CONICYT (32 columnas) | PK: `id`; FK: `tipo_id`, `convocante_entidad_id` |
| `financiaciones_personas.csv` | **Obligatorio** | Vínculos proyecto–investigador con rol `IP`/`INV` (12 columnas) | FK: `financiacion_id`, `persona_id` (`id_local` o `id`), `nif` |
| `financiaciones_entidadesfinanciadoras.csv` | Opcional | Agencia financiadora (`CONICYT` `<=2019`, `ANID` `>=2020`) | FK: `financiacion_id`, `entidad_id` |
| `financiaciones_entidadessocias.csv` | Opcional | Instituciones externas coordinadoras/participantes | FK: `financiacion_id`, `entidad_id` (en [diccionario_entidades.csv](./diccionario_entidades.csv)) |
| `financiaciones_unidades.csv` | Opcional | Unidades académicas del investigador (separadas por `\|` en nómina) | FK: `financiacion_id`, `unidad_id` |
| `financiaciones_clasificaciones.csv` | Opcional | Emitido vacío (solo encabezado de 2 columnas) | FK: `financiacion_id`, `clasificacion_id` |
| `financiaciones_grupos.csv` | Opcional | Emitido vacío (solo encabezado de 2 columnas) | FK: `financiacion_id`, `grupo_id` |

> **Alineación previa con el portal Dialnet CRIS institucional:** Antes de la carga definitiva en Integración, el equipo administrador del CRIS debe contrastar `/manage/ficheros/definicion.xhtml` de su instancia para confirmar los literales exactos de `tipo_comun`, `ambito`, `regimen` y `rol` (parametrizados en [config.yaml](./config.yaml)), verificar que todos los códigos `entidad_id` de [diccionario_entidades.csv](./diccionario_entidades.csv) existan en el fichero `entidades.csv` del portal y ejecutar el **Validador oficial de Dialnet CRIS**.

### 7.2 Reglas determinísticas de transformación

1. **Precedencia de `mapear_tipo_dialnet` ([src/utils.py](./src/utils.py)):** Se evalúa en orden estricto sobre `PROGRAMA` e `INSTRUMENTO` normalizados:
   - `RRHH` (`ayudas`): `POSTDOCTORADO`, `BECA`, `INSTALACION EN LA ACADEMIA`, `DOCTORADO`, `MAGISTER` o programas `PAI` (Programa de Atracción e Inserción), `PFCHA` (Programa Formación de Capital Humano Avanzado) y `CAPITAL HUMANO`.
   - `MOVILIDAD` (`ayudas`): `FOVI` (Fomento a la Vinculación Internacional), `REDES`, `MOVILIDAD`, `ECOS`, `VINCULACION INTERNACIONAL`, `INVESTIGACION CONJUNTA` o programa `PCI` (Programa de Cooperación Internacional).
   - `INFRAESTRUCTURA` (`ayudas`): `FONDEQUIP` (Equipamiento Científico y Tecnológico), `EQUIPAMIENTO`, `INFRAESTRUCTURA` o `INFORMACION CIENTIFICA`.
   - `CONTRATO` (`contratos`): programas `FONDEF` (Fondo de Fomento al Desarrollo Científico y Tecnológico: `IDEA`, `VIU`), `CORFO` (Corporación de Fomento de la Producción), `REGIONAL` o `TRANSFERENCIA`.
   - `SUBVENCION` (`ayudas`): `SUBVENCION` (cuando no fue capturada previamente por `INSTALACION EN LA ACADEMIA`).
   - `PROYECTO` (`proyectos`): categoría predeterminada (*fallback*) que captura `FONDECYT` Regular/Iniciación/Exploración, `PIA` (Programa de Investigación Asociativa / Anillos), `MILENIO`, `FONIS` (Investigación en Salud), `SREC`, `ASTRONOMIA` y cualquier otro instrumento.
2. **Ámbito, carácter y régimen:** `mapear_ambito_dialnet` asigna `regional` si `PROGRAMA == REGIONAL`; `internacional` para `PCI`, `FOVI`, `ECOS`, `BECAS CHILE`, `EXTRANJERO` o instrumentos de movilidad/redes no nacionales; y `nacional` por defecto. `regimen` y `caracter` toman `competitivo` y `publico` desde [config.yaml](./config.yaml).
3. **Fechas (`dd/mm/yyyy`) y uso de `AGNO_FALLO`:** Cuando `preferir_agno_fallo_anid: true`, `obtener_agno_inicio_bdh` utiliza `AGNO_FALLO` (si es un año de 4 dígitos `>= AGNO_CONCURSO`, evitando desfasar concursos abiertos el año anterior a su adjudicación) y fija `fecha_inicio = 01/01/<año>`. Si `DURACION_MESES` es positivo, `fecha_fin` corresponde al último día calendario del mes resultante (p. ej., `12` meses desde `01/01/2024` → `31/12/2024`, respetando años bisiestos); si `DURACION_MESES` está vacío, es `-` o `0`, `fecha_fin` se exporta como cadena vacía `""`.
4. **Importes y divisas:** `parsear_monto_bdh` convierte decimales con coma; si `MONEDA` indica `EURO` o `DOLAR`/`USD`, conserva el valor con dos decimales (`EUR`/`USD`) sin factor mil; en caso contrario multiplica miles de pesos (`M$`, unidad por defecto también en Milenio) por `1000` generando formato `^\d+\.\d{2}$` sin separador de miles (p. ej., `1500,50` → `1500500.00` `CLP`). Montos vacíos o `<= 0` producen `importe = ""`, `importe_divisa = ""` e `importe_visible = "N"`.
5. **Entidades socias, personas y codificación:** Los CSV de entrada se leen con `utf-8-sig` (absorbiendo marcas BOM de Excel en Windows; separador `;` en ANID y `,` en nómina/diccionarios) y los 8 CSV de salida se escriben en `utf-8` sin BOM con salto `\n` y separador `,`. `INSTITUCION_PRINCIPAL` se divide por `;`, excluyendo placeholders (`NO APLICA`, `SIN INFORMACION`, `SOCIEDAD ANONIMA`, `PERSONA NATURAL`, `PARTICULAR`, `POR DEFINIR`) y exigiendo correspondencia en [diccionario_entidades.csv](./diccionario_entidades.csv). La asignación de rol `IP` exige coincidencia del primer apellido y al menos un nombre de pila con `NOMBRE_RESPONSABLE` (en caso contrario asigna `INV`).

### 7.3 Verificación, reproducibilidad interna y gobernanza de datos

- **Comandos de verificación y ejecución** (no ejecutar Python con `-O`, ya que desactiva las sentencias `assert`; ver instalación detallada en [README.md](./README.md)):
  ```bash
  python -m unittest discover -s tests -v
  python src/run_pipeline.py --omitir-descarga-apis
  ```
- **Alcance exacto de la reproducibilidad bit a bit:** Dados los mismos archivos en `01_inputs/`, los mismos snapshots en `02_cache_apis/{orcid,openalex}/*.json`, el mismo `03_auditoria/discrepancias_revision_humana.csv` y el mismo [config.yaml](./config.yaml), `--omitir-descarga-apis` verifica la existencia de cada snapshot sin modificar `02_cache_apis/` y reproduce idéntico hash SHA-256 en los **8 ficheros CSV de `04_salida_dialnet_cris/`** (registrados junto con los hashes de entrada y configuración en `03_auditoria/registro_entorno_ejecucion.json`). Los reportes `.xlsx` y el log de ejecución actualizan su marca temporal en cada corrida.
- **Manejo de fallos API y cobertura de pruebas ([tests/test_pipeline.py](./tests/test_pipeline.py)):** Fallos de transporte o cambios de estructura JSON tras los reintentos lanzan `ErrorEsquemaAPI` y detienen la Fase 1 (`abortar_si_falla_esquema: true`), mientras que `HTTP 404/409` se registra vía `RecursoNoEncontradoAPI` sin abortar. La suite unitaria verifica con datos 100% sintéticos preservación y resolución de RUTs, normalización de folios, `AGNO_FALLO`/fechas, montos `CLP`/`EUR`, mapeo de tipos (`SUBVENCION` incluida) y ámbitos, exigencia de ROR en el autor, bloqueo de obras retractadas, colisiones extranjeras, deduplicación Milenio/Histórica, preservación de `APROBADO=SI` con BOM y validación integral de los 8 CSV.
- **Frontera de datos personales (RUT/NIF) y archivo en Zenodo:** Los directorios `01_inputs/`, `02_cache_apis/`, `03_auditoria/` y `04_salida_dialnet_cris/` están excluidos en [.gitignore](./.gitignore), garantizando que ninguna ejecución con datos nominales se filtre al repositorio público. El paquete público archivado en GitHub/Zenodo incluye exclusivamente el código fuente y pruebas sintéticas bajo licencia MIT ([LICENSE](./LICENSE)), configuración genérica de ejemplo, [diccionario_entidades.csv](./diccionario_entidades.csv) y documentación bajo CC-BY 4.0 ([LICENSE-DATA-DOCS.md](./LICENSE-DATA-DOCS.md)). Ver políticas completas de versionado y dependencias en [SOFTWARE_MANAGEMENT_PLAN.md](./SOFTWARE_MANAGEMENT_PLAN.md) y [THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md).
