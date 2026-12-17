#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FASE 4 — Generación del Libro Excel Consolidado Visual para Revisión Humana.

Combina en un único archivo Excel formateado (03_auditoria/consolidado_visual_dialnet_cris.xlsx)
la bitácora metodológica paso a paso, los indicadores ejecutivos con fórmulas vivas de Excel,
un gráfico nativo de cobertura, las tablas listas para Dialnet CRIS (leídas directamente desde
los 8 CSV oficiales validados) y las hojas de trazabilidad, revisión humana (Nivel 3), cobertura
y alertas de retracciones.

Importante: Este Excel es estrictamente para visualización y auditoría institucional.
Los ficheros oficiales de carga a Dialnet CRIS siguen siendo los 8 CSV en texto plano UTF-8.
"""

import argparse
import csv
import os
from typing import List

import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from utils import cargar_config

# Paleta institucional sobria (azul marino)
COLOR_NAVY = "1B365D"
COLOR_BLUE = "2B6CB0"
COLOR_SUBHEADER = "EBF2FA"
COLOR_ZEBRA = "F7FAFC"
COLOR_BORDER = "D9E1EC"
COLOR_OK_BG = "E6F4EA"
COLOR_OK_FG = "137333"
COLOR_INFO_BG = "E8F0FE"
COLOR_INFO_FG = "1967D2"
COLOR_WARN_BG = "FEF7E0"
COLOR_WARN_FG = "B06000"
COLOR_TAB_AUDIT = "1E7E34"
COLOR_TAB_WARN = "D97706"
COLOR_TAB_DIAG = "5B21B6"
COLOR_TAB_ALERT = "B91C1C"

FONT_TITLE = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
FONT_SUBTITLE = Font(name="Calibri", size=10, italic=True, color="E2E8F0")
FONT_TAB_BANNER = Font(name="Calibri", size=11, bold=True, color=COLOR_NAVY)
FONT_SECTION = Font(name="Calibri", size=11, bold=True, color=COLOR_NAVY)
FONT_HEADER = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
FONT_BODY = Font(name="Calibri", size=10, color="1F2937")
FONT_BODY_BOLD = Font(name="Calibri", size=10, bold=True, color="1F2937")

FILL_NAVY = PatternFill(start_color=COLOR_NAVY, end_color=COLOR_NAVY, fill_type="solid")
FILL_BLUE = PatternFill(start_color=COLOR_BLUE, end_color=COLOR_BLUE, fill_type="solid")
FILL_SUBHEADER = PatternFill(start_color=COLOR_SUBHEADER, end_color=COLOR_SUBHEADER, fill_type="solid")
FILL_ZEBRA = PatternFill(start_color=COLOR_ZEBRA, end_color=COLOR_ZEBRA, fill_type="solid")
FILL_OK = PatternFill(start_color=COLOR_OK_BG, end_color=COLOR_OK_BG, fill_type="solid")
FILL_INFO = PatternFill(start_color=COLOR_INFO_BG, end_color=COLOR_INFO_BG, fill_type="solid")
FILL_WARN = PatternFill(start_color=COLOR_WARN_BG, end_color=COLOR_WARN_BG, fill_type="solid")

THIN_SIDE = Side(style="thin", color=COLOR_BORDER)
BORDER_CELL = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)

# Columnas que deben conservarse estrictamente como texto (preserva ceros a la izquierda en RUT/folios)
TEXT_COLUMNS = {
    "id", "ref", "financiacion_id", "persona_id", "nif", "codigo_proyecto_anid",
    "id_local_persona", "nif_persona", "id_local", "id_local_sugerido", "unidad_id",
    "entidad_id", "convocante_entidad_id", "sha256_json", "agno_concurso",
}


def leer_csv_como_filas(ruta: str) -> tuple:
    if not os.path.exists(ruta):
        return [], []
    with open(ruta, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)
    if not rows:
        return [], []
    return rows[0], rows[1:]


def _letra_columna(headers: List[str], nombre_col: str, fallback: str) -> str:
    if nombre_col in headers:
        return get_column_letter(headers.index(nombre_col) + 1)
    return fallback


def escribir_hoja_tabla(
    wb: openpyxl.Workbook,
    nombre_hoja: str,
    titulo_banner: str,
    tab_color: str,
    headers: List[str],
    rows: List[List[str]],
    resaltar_col: str = "",
) -> openpyxl.worksheet.worksheet.Worksheet:
    ws = wb.create_sheet(title=nombre_hoja[:31])
    ws.sheet_properties.tabColor = tab_color
    ws.views.sheetView[0].showGridLines = True

    if not headers:
        ws["A1"] = titulo_banner
        ws["A1"].font = FONT_TAB_BANNER
        ws["A2"] = "Sin registros en esta tabla."
        ws["A2"].font = FONT_BODY
        return ws

    n_cols = len(headers)
    # Fila 1: Banner descriptivo de la pestaña
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=min(n_cols, 12))
    c_ban = ws.cell(row=1, column=1, value=titulo_banner)
    c_ban.font = FONT_TAB_BANNER
    c_ban.fill = FILL_SUBHEADER
    c_ban.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 24

    # Fila 2: Encabezados de tabla
    ws.row_dimensions[2].height = 26
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=2, column=col_idx, value=h)
        cell.font = FONT_HEADER
        cell.fill = FILL_NAVY
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = BORDER_CELL

    # Filas de datos (desde fila 3)
    col_resaltar_idx = (headers.index(resaltar_col) + 1) if resaltar_col in headers else -1
    col_widths = [len(str(h)) for h in headers]

    for r_idx, row in enumerate(rows, start=3):
        for c_idx, val in enumerate(row, start=1):
            col_name = headers[c_idx - 1]
            cell = ws.cell(row=r_idx, column=c_idx)
            s_val = "" if val is None else str(val)

            if col_name == "importe" and s_val:
                try:
                    cell.value = float(s_val)
                    cell.number_format = "#,##0"
                except ValueError:
                    cell.value = s_val
            else:
                cell.value = s_val
                if col_name in TEXT_COLUMNS:
                    cell.number_format = "@"

            cell.font = FONT_BODY
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)
            cell.border = BORDER_CELL

            if r_idx % 2 == 0:
                cell.fill = FILL_ZEBRA

            if c_idx == col_resaltar_idx:
                upper_v = s_val.upper()
                if upper_v in {"NIVEL_1_ORCID", "IP", "VINCULADO_IDENTIFICADOR_PERSISTENTE", "SI"}:
                    cell.fill = FILL_OK
                    cell.font = Font(name="Calibri", size=10, bold=True, color=COLOR_OK_FG)
                elif upper_v in {"NIVEL_2_OPENALEX_ROR"}:
                    cell.fill = FILL_INFO
                    cell.font = Font(name="Calibri", size=10, bold=True, color=COLOR_INFO_FG)
                elif upper_v in {"NIVEL_3_REVISION_HUMANA", "PENDIENTE", "SOLO_CANDIDATO_NIVEL_3_REVISION_HUMANA"}:
                    cell.fill = FILL_WARN
                    cell.font = Font(name="Calibri", size=10, bold=True, color=COLOR_WARN_FG)

            if len(s_val) > col_widths[c_idx - 1]:
                col_widths[c_idx - 1] = len(s_val)

    # Ajustar anchos de columna (rango legible 12 a 46 caracteres)
    for c_idx, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = max(12, min(w + 4, 46))

    ws.freeze_panes = "A3"
    last_col = get_column_letter(n_cols)
    last_row = max(2, len(rows) + 2)
    ws.auto_filter.ref = f"A2:{last_col}{last_row}"
    return ws


def construir_hoja_resumen(
    wb: openpyxl.Workbook,
    cfg: dict,
    n_retracciones: int,
    col_rol_personas: str = "J",
    col_sin_id_cob: str = "F",
    col_estado_cob: str = "G",
) -> None:
    ws = wb.active
    ws.title = "0_Resumen_y_Pasos"
    ws.sheet_properties.tabColor = COLOR_NAVY
    ws.views.sheetView[0].showGridLines = True

    # Banner superior
    ws.merge_cells("A1:D1")
    ws["A1"] = "CONSOLIDADO VISUAL Y BITÁCORA METODOLÓGICA — DIALNET CRIS"
    ws["A1"].font = FONT_TITLE
    ws["A1"].fill = FILL_NAVY
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 32

    ws.merge_cells("A2:D2")
    ws["A2"] = (
        f"Institución: {cfg['institucion']['nombre_oficial']} "
        f"(ROR: {cfg['institucion']['ror_id']} | OpenAlex: {cfg['institucion']['openalex_code']}) — "
        "Vista visual reproducible generada automáticamente desde los 8 CSV oficiales"
    )
    ws["A2"].font = FONT_SUBTITLE
    ws["A2"].fill = FILL_BLUE
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 22

    # Leyenda de colores de pestañas
    ws.merge_cells("A3:D3")
    ws["A3"] = (
        "Guía de pestañas:  [Azul marino] Portada   |   [Azul] Tablas Dialnet CRIS (1 a 6)   |   "
        "[Verde] Trazabilidad (7)   |   [Ámbar] Nivel 3 (8)   |   [Morado] Cobertura Nómina (9)   |   [Rojo] Retracciones (10)"
    )
    ws["A3"].font = Font(name="Calibri", size=9.5, italic=True, color=COLOR_NAVY)
    ws["A3"].fill = FILL_SUBHEADER
    ws["A3"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[3].height = 20

    # Sección 1: Indicadores clave con fórmulas dinámicas coherentes entre CSV cargados y auditoría
    ws["A5"] = "1. Resumen Cuantitativo de la Ejecución (fórmulas dinámicas)"
    ws["A5"].font = FONT_SECTION
    ws.row_dimensions[5].height = 22

    headers_kpi = ["Indicador", "Valor", "Hoja de respaldo", "Nota operativa"]
    for idx, h in enumerate(headers_kpi, start=1):
        c = ws.cell(row=6, column=idx, value=h)
        c.font = FONT_HEADER
        c.fill = FILL_NAVY
        c.alignment = Alignment(horizontal="left", vertical="center")
        c.border = BORDER_CELL
    ws.row_dimensions[6].height = 24

    kpis = [
        ("Proyectos ANID únicos en carga Dialnet", "=COUNTA('1_Financiaciones'!A3:A50000)", "1_Financiaciones", "Equivale a 04_salida_dialnet_cris/financiaciones.csv"),
        ("Vínculos Investigador–Proyecto cargados en CSV", "=COUNTA('2_Personas_Proyectos'!A3:A50000)", "2_Personas_Proyectos", "Equivale a financiaciones_personas.csv (incluye N3 si APROBADO=SI)"),
        ("   • Roles Investigador Principal (IP) en carga", f"=COUNTIF('2_Personas_Proyectos'!{col_rol_personas}3:{col_rol_personas}50000,\"IP\")", "2_Personas_Proyectos", "Exige coincidencia de apellido paterno y nombre de pila"),
        ("   • Roles Investigador / Participante (INV) en carga", f"=COUNTIF('2_Personas_Proyectos'!{col_rol_personas}3:{col_rol_personas}50000,\"INV\")", "2_Personas_Proyectos", "Participación confirmada por ID persistente"),
        ("Vínculos verificados en Auditoría (N1 + N2)", "=COUNTA('7_Trazabilidad_N1_N2'!A3:A50000)", "7_Trazabilidad_N1_N2", "Universo verificado por identificador persistente antes de filtros"),
        ("   • Nivel 1 — ORCID (/fundings + afiliación institucional)", "=COUNTIF('7_Trazabilidad_N1_N2'!A3:A50000,\"NIVEL_1_ORCID\")", "7_Trazabilidad_N1_N2", "Confirmado por ORCID API v3.0"),
        ("   • Nivel 2 — OpenAlex (/works + ROR institucional en autor)", "=COUNTIF('7_Trazabilidad_N1_N2'!A3:A50000,\"NIVEL_2_OPENALEX_ROR\")", "7_Trazabilidad_N1_N2", "Confirmado por OpenAlex awards + ROR institucional del autor"),
        ("Entidades socias registradas", "=COUNTA('4_Entidades_Socias'!A3:A50000)", "4_Entidades_Socias", "Códigos normalizados sin colisiones ni placeholders"),
        ("Vínculos Proyecto–Unidad académica", "=COUNTA('5_Unidades'!A3:A50000)", "5_Unidades", "Equivale a financiaciones_unidades.csv"),
        ("Proyectos institucionales aislados a Revisión Humana (Nivel 3)", "=COUNTA('8_Revision_Manual_N3'!A3:A50000)", "8_Revision_Manual_N3", "NO entran a los CSV salvo APROBADO=SI (preserva revisiones)"),
        ("Investigadores en nómina analizada", "=COUNTA('9_Cobertura_Nomina'!A3:A50000)", "9_Cobertura_Nomina", "Cobertura total de la nómina institucional"),
        ("   • Brecha ciega ante APIs (sin ORCID ni OpenAlex)", f"=COUNTIF('9_Cobertura_Nomina'!{col_sin_id_cob}3:{col_sin_id_cob}50000,\"SI\")", "9_Cobertura_Nomina", "Total de perfiles sin identificadores persistentes en nómina"),
        ("Exclusiones auditadas configuradas (colisiones)", len((cfg.get("reglas_carga") or {}).get("exclusiones_auditadas") or []), "config.yaml", "Colisiones de folio extranjero descartadas sin alterar caché"),
        ("Alertas de obras retractadas (OpenAlex)", n_retracciones, "10_Alertas_Retracciones", "Control automático vía campo is_retracted"),
    ]

    for i, (ind, val, hoja, nota) in enumerate(kpis, start=7):
        ws.row_dimensions[i].height = 20
        ws.cell(row=i, column=1, value=ind).font = FONT_BODY_BOLD if not ind.startswith("   ") else FONT_BODY
        c_val = ws.cell(row=i, column=2, value=val)
        c_val.font = FONT_BODY_BOLD
        c_val.number_format = "#,##0"
        c_val.alignment = Alignment(horizontal="right", vertical="center")
        ws.cell(row=i, column=3, value=hoja).font = FONT_BODY
        ws.cell(row=i, column=4, value=nota).font = FONT_BODY
        for col_i in range(1, 5):
            cell = ws.cell(row=i, column=col_i)
            cell.border = BORDER_CELL
            if i % 2 == 0:
                cell.fill = FILL_ZEBRA

    # Sección 2: Mini tabla de cobertura mutuamente excluyente (alimenta gráfico nativo a la derecha)
    row_cov = 7 + len(kpis) + 2
    ws.cell(row=row_cov, column=1, value="2. Distribución Mutuamente Excluyente sobre la Nómina Institucional").font = FONT_SECTION
    ws.row_dimensions[row_cov].height = 22

    for idx, h in enumerate(["Estado de cobertura", "Investigadores"], start=1):
        c = ws.cell(row=row_cov + 1, column=idx, value=h)
        c.font = FONT_HEADER
        c.fill = FILL_NAVY
        c.alignment = Alignment(horizontal="left", vertical="center")
        c.border = BORDER_CELL
    ws.row_dimensions[row_cov + 1].height = 22

    cov_items = [
        ("Vinculados por ID persistente (N1/N2)", f"=COUNTIF('9_Cobertura_Nomina'!{col_estado_cob}3:{col_estado_cob}50000,\"VINCULADO_IDENTIFICADOR_PERSISTENTE\")"),
        ("Con ID pero sin financiamiento detectable", f"=COUNTIF('9_Cobertura_Nomina'!{col_estado_cob}3:{col_estado_cob}50000,\"CON_ID_SIN_FINANCIAMIENTO_DETECTABLE\")"),
        ("Sin ORCID/OpenAlex ni candidato N3", f"=COUNTIF('9_Cobertura_Nomina'!{col_estado_cob}3:{col_estado_cob}50000,\"SIN_IDENTIFICADORES_ORCID_NI_OPENALEX\")"),
        ("Solo candidato Nivel 3 (revisión humana)", f"=COUNTIF('9_Cobertura_Nomina'!{col_estado_cob}3:{col_estado_cob}50000,\"SOLO_CANDIDATO_NIVEL_3_REVISION_HUMANA\")"),
    ]
    for k, (lbl, formula) in enumerate(cov_items, start=row_cov + 2):
        ws.row_dimensions[k].height = 20
        c1 = ws.cell(row=k, column=1, value=lbl)
        c2 = ws.cell(row=k, column=2, value=formula)
        c1.font = FONT_BODY
        c2.font = FONT_BODY_BOLD
        c2.number_format = "#,##0"
        c2.alignment = Alignment(horizontal="right", vertical="center")
        c1.border = BORDER_CELL
        c2.border = BORDER_CELL
        if k % 2 == 0:
            c1.fill = FILL_ZEBRA
            c2.fill = FILL_ZEBRA

    # Gráfico nativo de barras horizontal al lado derecho (columnas C:D, con ejes y etiquetas visibles)
    chart = BarChart()
    chart.type = "bar"
    chart.style = 10
    chart.title = "Cobertura de la Nómina de Investigadores"
    chart.legend = None
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.y_axis.title = "N° de investigadores"
    chart.x_axis.tickLblPos = "low"
    chart.y_axis.tickLblPos = "low"
    data_ref = Reference(ws, min_col=2, min_row=row_cov + 1, max_row=row_cov + 1 + len(cov_items))
    cats_ref = Reference(ws, min_col=1, min_row=row_cov + 2, max_row=row_cov + 1 + len(cov_items))
    chart.add_data(data_ref, titles_from_data=True)
    chart.set_categories(cats_ref)
    chart.varyColors = False
    if chart.series:
        chart.series[0].graphicalProperties.solidFill = COLOR_BLUE
    chart.dataLabels = DataLabelList()
    chart.dataLabels.showVal = True
    chart.width = 20
    chart.height = 8.5
    ws.add_chart(chart, f"C{row_cov}")

    # Sección 3: Bitácora metodológica paso a paso (debajo del gráfico)
    row_sec3 = row_cov + 14
    ws.cell(row=row_sec3, column=1, value="3. Registro Paso a Paso del Procedimiento (Bitácora de Reproducibilidad)").font = FONT_SECTION
    ws.row_dimensions[row_sec3].height = 22

    headers_pasos = ["Fase", "Acción ejecutada", "Fuente / Criterio", "Salida auditable"]
    for idx, h in enumerate(headers_pasos, start=1):
        c = ws.cell(row=row_sec3 + 1, column=idx, value=h)
        c.font = FONT_HEADER
        c.fill = FILL_NAVY
        c.alignment = Alignment(horizontal="left", vertical="center")
        c.border = BORDER_CELL
    ws.row_dimensions[row_sec3 + 1].height = 24

    pasos = [
        ("Fase 0 — Entradas", "Carga de nómina institucional consolidada y bases oficiales ANID deduplicadas canónicamente.", "BDH_HISTORICA.csv + BDH_PROYECTOS_MILENIO.csv (CC0-1.0) preservando RUTs y montos Milenio.", "Asserts de formato RUT y codificación UTF-8."),
        ("Fase 1 — Extracción", "Descarga de snapshots JSON inmutables por investigador desde ORCID API v3.0 y OpenAlex Works API.", "Filtro estricto por ROR institucional configurado sin mutar caché ni exponer RUTs.", "02_cache_apis/ + manifest_extraccion.json (UTC + SHA-256)."),
        ("Fase 2 — Cruce", "Vinculación determinística con ROR verificado en el autor, filtro temporal extranjero y preservación N3.", "Nivel 1 (ORCID), Nivel 2 (OpenAlex+ROR en autor), Nivel 3 aislado preservando aprobaciones humanas.", "matriz_trazabilidad_auditoria.xlsx + discrepancias_revision_humana.csv."),
        ("Fase 3 — Carga CRIS", "Generación de los 8 ficheros CSV oficiales UTF-8 delimitados por coma para Dialnet CRIS.", "Diccionario de entidades socias sin colisiones, ámbito internacional PCI y batería de asserts.", "04_salida_dialnet_cris/*.csv + registro_entorno_ejecucion.json."),
        ("Fase 4 — Consolidado", "Compilación automática de este libro Excel visual para revisión institucional.", "Lectura directa de los 8 CSV validados y las 5 hojas de auditoría sin alterar los archivos planos.", "03_auditoria/consolidado_visual_dialnet_cris.xlsx."),
    ]

    for j, (f, acc, crit, sal) in enumerate(pasos, start=row_sec3 + 2):
        vals = [f, acc, crit, sal]
        ws.row_dimensions[j].height = 34
        for col_i, v in enumerate(vals, start=1):
            c = ws.cell(row=j, column=col_i, value=v)
            c.font = FONT_BODY_BOLD if col_i == 1 else FONT_BODY
            c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            c.border = BORDER_CELL
            if j % 2 == 0:
                c.fill = FILL_ZEBRA

    # Nota de uso de los CSV
    row_nota = row_sec3 + 2 + len(pasos) + 1
    ws.merge_cells(start_row=row_nota, start_column=1, end_row=row_nota, end_column=4)
    c_nota = ws.cell(
        row=row_nota,
        column=1,
        value=(
            "Nota importante: Para la importación técnica a Dialnet CRIS deben cargarse los 8 archivos .csv en texto plano UTF-8 "
            "(delimitados por coma) de la carpeta 04_salida_dialnet_cris/. Este Excel consolidado existe únicamente para facilitar "
            "la inspección visual en Excel en español sin modificar el formato exigido por Dialnet."
        ),
    )
    c_nota.font = Font(name="Calibri", size=10, italic=True, color=COLOR_WARN_FG)
    c_nota.fill = FILL_WARN
    c_nota.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    c_nota.border = BORDER_CELL
    ws.row_dimensions[row_nota].height = 36

    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 36
    ws.column_dimensions["C"].width = 34
    ws.column_dimensions["D"].width = 54


def generar_consolidado_visual(cfg: dict) -> str:
    out_dir = cfg["rutas"]["salida_dialnet_dir"]
    auditoria_xlsx = cfg["rutas"]["auditoria_xlsx"]
    ruta_salida = cfg["rutas"].get(
        "consolidado_visual_xlsx",
        os.path.join(os.path.dirname(auditoria_xlsx), "consolidado_visual_dialnet_cris.xlsx"),
    )

    wb = openpyxl.Workbook()

    df_ver = pd.DataFrame()
    df_n3 = pd.DataFrame()
    df_ret = pd.DataFrame()
    df_cob = pd.DataFrame()
    if os.path.exists(auditoria_xlsx):
        xls = pd.ExcelFile(auditoria_xlsx)
        if "2_Verificados_Nivel1_y_2" in xls.sheet_names:
            df_ver = pd.read_excel(xls, sheet_name="2_Verificados_Nivel1_y_2", dtype=str).fillna("")
        if "3_Discrepancias_Nivel3_Manual" in xls.sheet_names:
            df_n3 = pd.read_excel(xls, sheet_name="3_Discrepancias_Nivel3_Manual", dtype=str).fillna("")
        if "4_Alerta_Retracciones_Zombies" in xls.sheet_names:
            df_ret = pd.read_excel(xls, sheet_name="4_Alerta_Retracciones_Zombies", dtype=str).fillna("")
        if "5_Diagnostico_Cobertura" in xls.sheet_names:
            df_cob = pd.read_excel(xls, sheet_name="5_Diagnostico_Cobertura", dtype=str).fillna("")
        elif "5_Diagnostico_Cobertura_432" in xls.sheet_names:
            df_cob = pd.read_excel(xls, sheet_name="5_Diagnostico_Cobertura_432", dtype=str).fillna("")

    h_pers, _ = leer_csv_como_filas(os.path.join(out_dir, "financiaciones_personas.csv"))
    col_rol = _letra_columna(h_pers, "rol", "J")
    col_sin_id = _letra_columna(list(df_cob.columns), "sin_orcid_ni_openalex", "F")
    col_estado = _letra_columna(list(df_cob.columns), "estado_cobertura_financiamiento", "G")

    construir_hoja_resumen(
        wb,
        cfg,
        n_retracciones=len(df_ret),
        col_rol_personas=col_rol,
        col_sin_id_cob=col_sin_id,
        col_estado_cob=col_estado,
    )

    tablas_csv = [
        ("1_Financiaciones", "FINANCIACIONES — Proyectos ANID únicos listos para Dialnet CRIS (financiaciones.csv)", "financiaciones.csv", ""),
        ("2_Personas_Proyectos", "PERSONAS Y PROYECTOS — Vínculos verificados con RUT preservado y rol IP/INV (financiaciones_personas.csv)", "financiaciones_personas.csv", "rol"),
        ("3_Entidades_Financiadoras", "ENTIDADES FINANCIADORAS — Entidad convocante ANID/CONICYT por proyecto (financiaciones_entidadesfinanciadoras.csv)", "financiaciones_entidadesfinanciadoras.csv", ""),
        ("4_Entidades_Socias", "ENTIDADES SOCIAS — Proyectos externos con códigos limpios e importe_visible = N (financiaciones_entidadessocias.csv)", "financiaciones_entidadessocias.csv", ""),
        ("5_Unidades", "UNIDADES ACADÉMICAS — Relación proyecto–unidad institucional (financiaciones_unidades.csv)", "financiaciones_unidades.csv", ""),
        ("6_Tipos_Catalogo", "CATÁLOGO DE TIPOS — Equivalencias ANID → Dialnet CRIS (financiaciones-tipos.csv)", "financiaciones-tipos.csv", ""),
    ]
    for nombre_hoja, banner, nombre_csv, col_hl in tablas_csv:
        h, rows = leer_csv_como_filas(os.path.join(out_dir, nombre_csv))
        escribir_hoja_tabla(wb, nombre_hoja, banner, COLOR_BLUE, h, rows, resaltar_col=col_hl)

    escribir_hoja_tabla(
        wb,
        "7_Trazabilidad_N1_N2",
        "TRAZABILIDAD VERIFICADA — Respaldo API, agencia reportada, URL y SHA-256 (Niveles 1 y 2)",
        COLOR_TAB_AUDIT,
        list(df_ver.columns),
        df_ver.values.tolist(),
        resaltar_col="nivel_certeza",
    )
    escribir_hoja_tabla(
        wb,
        "8_Revision_Manual_N3",
        "REVISIÓN HUMANA (NIVEL 3) — Proyectos institucionales sin identificador persistente (aislados de los CSV salvo APROBADO=SI)",
        COLOR_TAB_WARN,
        list(df_n3.columns),
        df_n3.values.tolist(),
        resaltar_col="APROBADO",
    )
    escribir_hoja_tabla(
        wb,
        "9_Cobertura_Nomina",
        "DIAGNÓSTICO DE COBERTURA — Estado individual de los investigadores de la nómina institucional",
        COLOR_TAB_DIAG,
        list(df_cob.columns),
        df_cob.values.tolist(),
        resaltar_col="estado_cobertura_financiamiento",
    )
    escribir_hoja_tabla(
        wb,
        "10_Alertas_Retracciones",
        "ALERTAS DE INTEGRIDAD CIENTÍFICA — Obras financiadas marcadas con is_retracted=true en OpenAlex",
        COLOR_TAB_ALERT,
        list(df_ret.columns),
        df_ret.values.tolist(),
        resaltar_col="alerta",
    )

    os.makedirs(os.path.dirname(ruta_salida), exist_ok=True)
    wb.save(ruta_salida)
    return ruta_salida


def main():
    parser = argparse.ArgumentParser(description="Fase 4: Generación del Excel consolidado visual")
    parser.add_argument("--config", default="config.yaml", help="Ruta al archivo config.yaml")
    args = parser.parse_args()

    cfg = cargar_config(args.config)
    ruta = generar_consolidado_visual(cfg)
    print(f"[OK] Consolidado visual generado en {ruta}")


if __name__ == "__main__":
    main()
