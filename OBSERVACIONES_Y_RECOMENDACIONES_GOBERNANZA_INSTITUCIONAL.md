# Guía de Gobernanza de Datos e Integridad Científica para Sistemas CRIS (Integración ANID – Dialnet CRIS)

**Ámbito de aplicación:** Marco metodológico de referencia para bibliotecas universitarias, direcciones de investigación y equipos técnicos de instituciones chilenas que implementan **Dialnet CRIS** (u otros sistemas CRIS institucionales) integrando datos abiertos de **ANID**, **ORCID**, **OpenAlex** y **ROR**.

---

## 1. Transparentar la incertidumbre y auditar los vacíos reales de cobertura

Uno de los principales riesgos en proyectos de inteligencia de investigación y sistemas CRIS es presentar métricas institucionales cerradas como si las bases estatales y los cosechadores bibliográficos tuvieran cobertura total. Una gobernanza responsable exige medir y declarar explícitamente las brechas de los datos primarios:

### Indicadores clave a monitorear sobre la nómina institucional

| Dimensión diagnóstica | Fuente de verificación en el pipeline | Implicancia para la gobernanza del CRIS |
| :--- | :--- | :--- |
| Cobertura de identificador interno (`id_local` / RUT) | `personas_con_identificadores.csv` | Llave primaria interna obligatoria en Dialnet CRIS, pero ausente en las bases públicas de ANID |
| Cobertura de **ORCID** | Columna `ORCID` validada por regex | Habilita el cruce determinístico de **Nivel 1** (`/fundings` y `/employments`) |
| Cobertura de **OpenAlex ID** | Columna `OPENALEX` (o resolución vía ORCID) | Habilita la recuperación de proyectos agradecidos en publicaciones (**Nivel 2**) |
| **Brecha ciega ante APIs (`sin_orcid_ni_openalex = SI`)** | Hoja `5_Diagnostico_Cobertura` / `9_Cobertura_Nomina` | Investigadores imposibles de vincular automáticamente por API; solo detectables como sugerencias nominales en **Nivel 3** |

### Vacíos estructurales en fuentes históricas estatales (ANID)

- En las bases históricas de ANID (`BDH_HISTORICA.csv` y `BDH_PROYECTOS_MILENIO.csv`), existen registros históricos sin monto adjudicado informado o sin duración en meses (`DURACION_MESES`), lo que impide calcular `fecha_fin` o importes sin introducir supuestos artificiales.
- El pipeline genera automáticamente la pestaña `5_Diagnostico_Cobertura` en `matriz_trazabilidad_auditoria.xlsx`, clasificando a cada integrante de la nómina en cuatro estados mutuamente excluyentes:
  1. `VINCULADO_IDENTIFICADOR_PERSISTENTE` (confirmado en Nivel 1 o Nivel 2).
  2. `SOLO_CANDIDATO_NIVEL_3_REVISION_HUMANA` (coincidencia nominal pendiente de validación humana).
  3. `SIN_IDENTIFICADORES_ORCID_NI_OPENALEX` (brecha ciega de cobertura documental).
  4. `CON_ID_SIN_FINANCIAMIENTO_DETECTABLE` (perfil con identificador activo, sin folios ANID asociados en APIs ni BDH).

**Recomendación 1:** Utilizar el diagnóstico automático de brecha ciega para impulsar campañas focalizadas de registro y curación de **ORCID** en el cuerpo académico activo, promoviendo que cada investigador declare su afiliación institucional normalizada y sus folios ANID vigentes.

---

## 2. Auditoría de integridad científica contra «artículos zombies» (retracciones)

La literatura científica retractada suele continuar circulando y acumulando citas durante años tras su anulación formal, distorsionando la producción asociada a proyectos financiados y comprometiendo la confiabilidad de los portales CRIS públicos.

- **Control automatizado incorporado en el pipeline:** La Fase 1 (`01_extraccion_apis.py`) consulta el atributo `is_retracted` en la API de [OpenAlex](https://help.openalex.org/api/) para cada obra financiada vinculada al ROR institucional. Cuando `bloquear_obras_retractadas_nivel_2: true` está activo en `config.yaml`, toda obra retractada se bloquea como evidencia automática de financiamiento y se reporta en las hojas `4_Alerta_Retracciones_Zombies` y `10_Alertas_Retracciones`.
- **Extensión recomendada (auditoría de citas salientes):** Antes de consolidar vínculos públicos entre proyectos y publicaciones derivadas en el CRIS, se recomienda auditar tanto: (a) si algún producto derivado de un proyecto institucional ha sido retractado, como (b) si publicaciones recientes sustentan sus conclusiones en referencias previamente retractadas (cruzando `referenced_works` en OpenAlex con bases abiertas de retracciones).

**Recomendación 2:** Establecer un protocolo periódico (semestral o anual) de revisión de alertas de retracción previo a la sincronización pública del CRIS, evitando la indexación acrítica de obras con observaciones de integridad científica.

---

## 3. Degradación de metadatos entre capas, protección del ROR y límites de Dublin Core

Las instituciones de educación superior sufren pérdida sistemática de trazabilidad cuando sus metadatos transitan entre sistemas internos, repositorios DSpace/OAI-PMH y cosechadores globales (Crossref, DataCite, OpenAlex): las afiliaciones suelen fragmentarse en siglas ambiguas, variantes traducidas o registros huérfanos.

- **Anclaje estricto al identificador ROR institucional:** El pipeline exige configurar en `config.yaml` los identificadores persistentes oficiales de la universidad (**ROR**, **OpenAlex Institution ID**, **GRID** y **Ringgold**) y verifica en Nivel 2 que el ROR aparezca específicamente dentro del bloque `authorships` del investigador consultado (no solo en coautores externos). Si las capas de exportación del CRIS o del repositorio institucional omiten el ROR en sus salidas interoperables, los agregadores globales volverán a fragmentar la producción institucional.
- **Política transparente sobre proyectos externos por coautoría:** Dado que los cosechadores bibliográficos registran `awards` a nivel de artículo y no de autor individual, el parámetro `solo_institucion_principal_local` en `config.yaml` permite definir institucionalmente si se cargan también proyectos externos donde académicos locales participaron como coautores (marcando `importe_visible = N` para no sobredimensionar el presupuesto propio) o únicamente proyectos donde la universidad figura como institución principal (`true`).
- **Limitación estructural de Dublin Core plano:** Cuando el intercambio de datos se restringe a Dublin Core simple (`dc:creator`, `dc:contributor`), se pierde la jerarquía de roles entre **Investigador Principal (`IP`)** y **Co-investigador (`INV`)** preservada en `financiaciones_personas.csv`, afectando la evaluación justa de trayectorias académicas.

**Recomendación 3:** Confirmar con la administración del portal Dialnet CRIS que la entidad institucional tenga asociado su **ROR oficial**, mantener actualizado `diccionario_entidades.csv` contra el catálogo `entidades.csv` del sistema y priorizar esquemas semánticos enriquecidos (CERIF, OpenAIRE Guidelines, DataCite) por sobre Dublin Core básico.

---

## 4. Sostenibilidad operativa y transferencia de capacidades técnicas

La curación reproducible de información científica no debe depender de procesos manuales opacos ni de scripts aislados operados por una sola persona. En la experiencia comparada internacional, las universidades están articulando capacidades permanentes de ingeniería de datos científicos entre bibliotecas académicas, oficinas de investigación y unidades de TI (modelo de *Digital Competence Centers*).

**Recomendación 4:** Formalizar sesiones periódicas de transferencia técnica y documentación operativa interna que cubran cuatro competencias esenciales:

1. Despliegue reproducible del entorno fijado (`requirements.txt` / `environment.yml`) y ejecución de la batería de pruebas unitarias (`unittest`).
2. Monitoreo de cambios en APIs externas (`ErrorEsquemaAPI`) y verificación de integridad mediante `registro_entorno_ejecucion.json` (hashes `SHA-256`).
3. Protocolo auditable de revisión humana sobre `discrepancias_revision_humana.csv` (`APROBADO=SI/NO`, preservado automáticamente entre corridas) con respaldo documental (resoluciones o convenios internos).
4. Operación autosuficiente del equipo local ante cada actualización trimestral de las bases históricas de ANID o actualización de la nómina académica.

---

## 5. Evaluación responsable de la investigación y «ciencia honesta» (DORA y CoARA)

La adhesión institucional a marcos internacionales como [DORA (San Francisco Declaration on Research Assessment)](https://sfdora.org/) o [CoARA (Coalition for Advancing Research Assessment)](https://coara.org/) requiere traducirse en infraestructuras de datos transparentes que eviten distorsiones métricas.

- **Rigor frente a la inflación presupuestaria o curricular:** Separar vínculos respaldados por identificadores persistentes de casos nominales inciertos, visibilizar los vacíos de cobertura y ocultar montos adjudicados a terceras instituciones (`importe_visible = N`) fortalece la credibilidad de los reportes institucionales ante procesos de acreditación, agencias financiadoras y auditorías externas.
- **Reconocimiento del software y la curación de datos como contribuciones científicas:** En coherencia con los principios de ciencia abierta y reforma de la evaluación promovidos por CoARA, el desarrollo de pipelines reproducibles, documentados, licenciados abiertamente (MIT / CC-BY 4.0) y preservados con DOI en [Zenodo](https://zenodo.org/) constituye un activo técnico-metodológico reutilizable por todo el ecosistema nacional.

**Recomendación 5:** Incorporar el software de investigación abierto, los flujos reproducibles de curación de metadatos y los planes de gestión de software dentro de las políticas institucionales de ciencia abierta y reconocimiento técnico-académico.

---

## 6. Articulación con comunidades abiertas de sistemas CRIS y metaciencia

Los desafíos técnicos que aborda este repositorio —ausencia de identificadores personales en bases históricas estatales, desambiguación de homónimos en español, colisiones de códigos con agencias extranjeras e interoperabilidad entre CRIS, ROR, ORCID y OpenAlex— son compartidos por la mayoría de las universidades chilenas e iberoamericanas.

**Recomendación 6:** Fomentar la colaboración interuniversitaria abierta, compartiendo diccionarios normalizados de entidades financiadoras/socias, reglas de validación y mejoras metodológicas en repositorios públicos y grupos de trabajo sobre interoperabilidad CRIS, ROR, ORCID y OpenAlex, reduciendo la duplicación de esfuerzos en el ecosistema universitario nacional.
