#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FASE 3 — Generación de los 8 ficheros CSV oficiales de Dialnet CRIS + Asserts estrictos.

Garantías:
1. Consume la tabla plana UTF-8 `verificados_trazabilidad.csv` (Niveles 1 y 2) y, solo cuando
   `APROBADO=SI`, incorpora registros de `discrepancias_revision_humana.csv` exigiendo RUT válido.
2. Comparte el índice canónico BDH de Fase 2 y prioriza `AGNO_FALLO` cuando corresponde.
3. Valida que toda entidad convocante o socia exista en `diccionario_entidades.csv` y verifica
   integridad referencial, fechas, importes y obligatoriedad a través de los 8 CSV.
"""

import argparse
import csv
import datetime
import os
import re
from typing import Dict, List, Optional, Set

import pandas as pd

from utils import (
    INSTITUCIONES_PLACEHOLDER,
    REGEX_FECHA_DIALNET,
    REGEX_IMPORTE_DIALNET,
    calcular_fechas_dialnet,
    cargar_bdh_unificada,
    cargar_config,
    es_institucion_local,
    formatear_nif_chile,
    indexar_bdh_canonico,
    leer_personas_con_asserts,
    mapear_ambito_dialnet,
    mapear_tipo_dialnet,
    norm_texto,
    obtener_agno_inicio_bdh,
    parsear_monto_bdh,
    resolver_entidades_socias,
    resolver_rut_en_nomina,
    validar_y_normalizar_rut_local,
)

TIPOS_OFICIALES = [
    {"id": "PROYECTO", "nombre": "Proyecto de I+D", "nombre_en": "R&D Project", "descripcion": "FONDECYT Regular/Iniciación/Exploración, Anillos, Milenio, FONIS, PIA, SREC", "tipo_comun": "proyectos"},
    {"id": "CONTRATO", "nombre": "Contrato / Convenio de I+D Aplicada", "nombre_en": "Applied R&D Contract / Agreement", "descripcion": "FONDEF IDeA/IT/VIU, CORFO, proyectos regionales de transferencia", "tipo_comun": "contratos"},
    {"id": "RRHH", "nombre": "Recursos Humanos y Postdoctorado", "nombre_en": "Human Resources and Postdoctoral Fellowships", "descripcion": "FONDECYT Postdoctorado, Becas ANID (PFCHA), Subvención Instalación Academia (PAI/SIA)", "tipo_comun": "ayudas"},
    {"id": "MOVILIDAD", "nombre": "Movilidad y Vinculación Internacional", "nombre_en": "Mobility and International Networking", "descripcion": "PCI FOVI, REDES, ECOS-ANID, Investigación Conjunta", "tipo_comun": "ayudas"},
    {"id": "INFRAESTRUCTURA", "nombre": "Infraestructura y Equipamiento Científico", "nombre_en": "Scientific Infrastructure and Equipment", "descripcion": "FONDEQUIP Mediano/Mayor, Información Científica", "tipo_comun": "ayudas"},
    {"id": "SUBVENCION", "nombre": "Subvención", "nombre_en": "Grant / Subsidy", "descripcion": "Subvenciones complementarias de investigación", "tipo_comun": "ayudas"},
]

TIPOS_COMUNES_VALIDOS = {
    # Códigos agrupados clásicos y los 12 tipos comunes del módulo Financiaciones Dialnet CRIS (2026)
    "proyectos", "contratos", "ayudas",
    "proyecto", "infraestructura", "rrhh", "recursos_humanos", "contrato",
    "titulo_propio", "convenio", "subvencion", "movilidad", "congreso",
    "premio", "donacion", "otros",
}

ESQUEMAS_DIALNET = {
    "financiaciones-tipos.csv": ["id", "nombre", "nombre_en", "descripcion", "tipo_comun"],
    "financiaciones.csv": [
        "id", "acronimo", "colaborativo", "colaborativo_rol", "nombre", "nombre_en",
        "url", "ref", "descripcion", "descripcion_en", "tipo_id", "convocante_entidad_id",
        "convocatoria_nombre", "convocatoria_id", "convocatoria_bdns", "convocatoria_url",
        "programa_nombre", "programa_id", "programa_url", "subprograma_nombre",
        "subprograma_id", "subprograma_url", "fecha_inicio", "fecha_fin", "regimen",
        "importe", "importe_visible", "importe_divisa", "ambito", "caracter",
        "disclaimer", "disclaimer_en",
    ],
    "financiaciones_personas.csv": [
        "financiacion_id", "persona_id", "financiacion_socio_id", "nif", "pasaporte",
        "email", "nombre", "apellidos", "afiliacion", "rol", "fecha_inicio", "fecha_fin",
    ],
    "financiaciones_entidadesfinanciadoras.csv": ["financiacion_id", "entidad_id", "orden"],
    "financiaciones_entidadessocias.csv": ["financiacion_id", "entidad_id", "rol", "importe", "importe_visible", "importe_divisa"],
    "financiaciones_clasificaciones.csv": ["financiacion_id", "clasificacion_id"],
    "financiaciones_unidades.csv": ["financiacion_id", "unidad_id"],
    "financiaciones_grupos.csv": ["financiacion_id", "grupo_id"],
}

ENTIDADES_INVALIDAS_SLUG = {
    re.sub(r"[^A-Z0-9]+", "_", p).strip("_") for p in INSTITUCIONES_PLACEHOLDER if p
}


def cargar_diccionario_entidades(ruta: str) -> Dict[str, str]:
    assert os.path.exists(ruta), f"Falta diccionario de entidades: {ruta}"
    df = pd.read_csv(ruta, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    return {norm_texto(r["codigo_interno"]): r["entidad_id_dialnet"].strip() for _, r in df.iterrows() if r["codigo_interno"].strip()}


def escribir_csv_dialnet(ruta: str, columnas: List[str], filas: List[dict]) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columnas, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for fila in filas:
            w.writerow(fila)


def validar_paquete_dialnet_con_asserts(
    dir_salida: str,
    personas_df: pd.DataFrame,
    campo_persona_id: str = "id_local",
    entidades_validas: Optional[Set[str]] = None,
) -> dict:
    """Batería exhaustiva de comprobaciones automáticas (asserts) sobre los 8 CSV generados."""
    cargados = {}
    for nombre, cols in ESQUEMAS_DIALNET.items():
        ruta = os.path.join(dir_salida, nombre)
        assert os.path.exists(ruta), f"Falta fichero de salida obligatorio: {nombre}"
        with open(ruta, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            assert reader.fieldnames == cols, f"Encabezado incorrecto en {nombre}: {reader.fieldnames}"
            cargados[nombre] = list(reader)

    # 1. Validar financiaciones-tipos.csv
    tipos_validos = set()
    for r in cargados["financiaciones-tipos.csv"]:
        assert r["id"] and r["nombre"], f"Campo obligatorio vacío en financiaciones-tipos.csv: {r}"
        assert r["tipo_comun"] in TIPOS_COMUNES_VALIDOS, f"tipo_comun inválido en financiaciones-tipos.csv: {r}"
        tipos_validos.add(r["id"])

    # 2. Validar financiaciones.csv
    fin_ids: Set[str] = set()
    for r in cargados["financiaciones.csv"]:
        assert r["id"] and r["nombre"] and r["fecha_inicio"] and r["convocante_entidad_id"], (
            f"Campo obligatorio (*) vacío en financiaciones.csv: {r}"
        )
        assert r["id"] not in fin_ids, f"ID duplicado en financiaciones.csv: {r['id']}"
        fin_ids.add(r["id"])
        assert r["tipo_id"] in tipos_validos, f"tipo_id inexistente: {r['tipo_id']}"
        if entidades_validas is not None:
            assert r["convocante_entidad_id"] in entidades_validas, (
                f"convocante_entidad_id fuera de diccionario_entidades.csv: {r['convocante_entidad_id']!r}"
            )
        assert REGEX_FECHA_DIALNET.match(r["fecha_inicio"]), f"Formato fecha_inicio inválido: {r['fecha_inicio']}"
        d_ini = datetime.datetime.strptime(r["fecha_inicio"], "%d/%m/%Y")
        if r["fecha_fin"]:
            assert REGEX_FECHA_DIALNET.match(r["fecha_fin"]), f"Formato fecha_fin inválido: {r['fecha_fin']}"
            d_fin = datetime.datetime.strptime(r["fecha_fin"], "%d/%m/%Y")
            assert d_fin >= d_ini, f"fecha_fin anterior a fecha_inicio en {r['id']}"
        if r["importe"]:
            assert REGEX_IMPORTE_DIALNET.match(r["importe"]), f"Formato importe inválido en {r['id']}: {r['importe']}"
            assert r["importe_divisa"] in {"CLP", "EUR", "USD"}, f"Divisa inesperada: {r['importe_divisa']}"
        assert r["colaborativo"] in {"", "S", "N"}
        assert r["regimen"] in {"", "competitivo", "no_competitivo", "concurrencia_competitiva", "concesion_directa"}
        assert r["importe_visible"] in {"", "S", "N"}
        assert r["ambito"] in {
            "", "internacional", "internacional_no_europeo", "europeo",
            "nacional", "autonomico", "regional", "local", "universitario",
        }
        assert r["caracter"] in {"", "publico", "privado"}

    # 3. Validar financiaciones_personas.csv (RUTs íntegros, fechas y FK)
    pers_map_test = {r["id_local_norm"]: r.to_dict() for _, r in personas_df.iterrows()}
    ids_internos_validos = {str(v).strip() for v in personas_df["id"] if str(v).strip()}
    for r in cargados["financiaciones_personas.csv"]:
        assert r["financiacion_id"] in fin_ids, f"FK rota en financiaciones_personas.csv: {r['financiacion_id']}"
        assert r["rol"], f"Rol obligatorio (*) vacío en financiaciones_personas.csv: {r}"
        assert r["persona_id"] or r["nif"] or r["apellidos"], f"Persona sin identificación en financiaciones_personas.csv: {r}"
        if r["persona_id"]:
            if campo_persona_id == "id":
                assert r["persona_id"] in ids_internos_validos, f"persona_id interno no existe en nómina: {r['persona_id']}"
            else:
                resolver_rut_en_nomina(r["persona_id"], pers_map_test)
        if r["nif"]:
            resolver_rut_en_nomina(r["nif"], pers_map_test)
        if r["fecha_inicio"]:
            assert REGEX_FECHA_DIALNET.match(r["fecha_inicio"]), f"fecha_inicio inválida en personas: {r['fecha_inicio']}"
            dp_ini = datetime.datetime.strptime(r["fecha_inicio"], "%d/%m/%Y")
            if r["fecha_fin"]:
                assert REGEX_FECHA_DIALNET.match(r["fecha_fin"]), f"fecha_fin inválida en personas: {r['fecha_fin']}"
                dp_fin = datetime.datetime.strptime(r["fecha_fin"], "%d/%m/%Y")
                assert dp_fin >= dp_ini, f"fecha_fin < fecha_inicio en financiaciones_personas.csv: {r}"

    # 4. Validar entidades financiadoras y entidades socias
    for r in cargados["financiaciones_entidadesfinanciadoras.csv"]:
        assert r["financiacion_id"] in fin_ids and r["entidad_id"], f"Fila inválida en entidadesfinanciadoras: {r}"
        if entidades_validas is not None:
            assert r["entidad_id"] in entidades_validas, (
                f"entidad_id financiadora fuera de diccionario_entidades.csv: {r['entidad_id']!r}"
            )
    for r in cargados["financiaciones_entidadessocias.csv"]:
        eid = r["entidad_id"]
        assert r["financiacion_id"] in fin_ids and eid and r["rol"], f"Fila inválida en entidadessocias: {r}"
        assert not eid.endswith("_") and len(eid) <= 32, f"entidad_id truncado con guión bajo o longitud inválida: {eid!r}"
        assert eid not in ENTIDADES_INVALIDAS_SLUG, f"Placeholder inválido cargado como entidad socia: {eid!r}"
        if entidades_validas is not None:
            assert eid in entidades_validas, (
                f"Entidad socia {eid!r} no registrada en diccionario_entidades.csv. Agréguela antes de exportar."
            )
        if r["importe"]:
            assert REGEX_IMPORTE_DIALNET.match(r["importe"]), f"Importe inválido en entidadessocias: {r['importe']}"
            assert r["importe_divisa"] in {"CLP", "EUR", "USD"}, f"Divisa inválida en entidadessocias: {r['importe_divisa']}"
        assert r["importe_visible"] in {"", "S", "N"}

    # 5. Validar unidades, clasificaciones y grupos
    unidades_validas = set()
    for u in personas_df["unidades"]:
        for parte in str(u).split("|"):
            if parte.strip():
                unidades_validas.add(parte.strip())
    for r in cargados["financiaciones_unidades.csv"]:
        assert r["financiacion_id"] in fin_ids and r["unidad_id"] in unidades_validas, f"Unidad inválida: {r}"
    for r in cargados["financiaciones_clasificaciones.csv"]:
        assert r["financiacion_id"] in fin_ids and r["clasificacion_id"], f"Clasificación inválida: {r}"
    for r in cargados["financiaciones_grupos.csv"]:
        assert r["financiacion_id"] in fin_ids and r["grupo_id"], f"Grupo inválido: {r}"

    return {k: len(v) for k, v in cargados.items()}


def main():
    parser = argparse.ArgumentParser(description="Fase 3: Generación y validación de los 8 CSV Dialnet CRIS")
    parser.add_argument("--config", default="config.yaml", help="Ruta al archivo config.yaml")
    args = parser.parse_args()

    cfg = cargar_config(args.config)
    reglas = cfg.get("reglas_carga") or {}
    personas = leer_personas_con_asserts(cfg["rutas"]["personas_csv"])
    bdh = cargar_bdh_unificada(cfg["rutas"]["bdh_historica_csv"], cfg["rutas"]["bdh_milenio_csv"])
    ent_map = cargar_diccionario_entidades(cfg["rutas"]["diccionario_entidades_csv"])

    ruta_ver_csv = cfg["rutas"].get("verificados_csv", "03_auditoria/verificados_trazabilidad.csv")
    if os.path.exists(ruta_ver_csv):
        df_ver = pd.read_csv(ruta_ver_csv, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    else:
        assert os.path.exists(cfg["rutas"]["auditoria_xlsx"]), (
            "Primero debe ejecutarse 02_cruce_y_auditoria.py para generar los vínculos verificados."
        )
        df_ver = pd.read_excel(cfg["rutas"]["auditoria_xlsx"], sheet_name="2_Verificados_Nivel1_y_2", dtype=str).fillna("")

    df_n3 = pd.read_csv(cfg["rutas"]["discrepancias_csv"], dtype=str, encoding="utf-8-sig", keep_default_na=False)

    niveles_ok = set()
    if reglas.get("incluir_nivel_1_orcid", True):
        niveles_ok.add("NIVEL_1_ORCID")
    if reglas.get("incluir_nivel_2_openalex_ror", True):
        niveles_ok.add("NIVEL_2_OPENALEX_ROR")
    if not df_ver.empty:
        df_ver = df_ver[df_ver["nivel_certeza"].isin(niveles_ok)].copy()
        if reglas.get("solo_institucion_principal_local", False):
            df_ver = df_ver[df_ver["es_institucion_principal_local"] == "SI"].copy()

    n3_aprobados = pd.DataFrame()
    if reglas.get("incluir_nivel_3_solo_si_aprobado_manual", True) and not df_n3.empty:
        n3_aprobados = df_n3[df_n3["APROBADO"].str.strip().str.upper() == "SI"].copy()

    bdh_by_code, _ = indexar_bdh_canonico(bdh)
    pers_by_id = {r["id_local_norm"]: r.to_dict() for _, r in personas.iterrows()}
    inst_local_norm = norm_texto(cfg["institucion"]["nombre_anid_exacto"])

    campo_pid = reglas.get("campo_persona_id", "id_local")
    assert campo_pid in {"id_local", "id"}, f"campo_persona_id no soportado en config.yaml: {campo_pid!r}"
    preferir_fallo = bool(reglas.get("preferir_agno_fallo_anid", True))
    exigir_dicc = bool(reglas.get("exigir_entidades_en_diccionario", True))
    rol_ip_def = reglas.get("rol_investigador_principal", "IP")
    rol_inv_def = reglas.get("rol_coinvestigador", "INV")
    regimen_def = reglas.get("regimen_por_defecto", "competitivo")
    caracter_def = reglas.get("caracter_por_defecto", "publico")

    proyectos: Dict[str, dict] = {}
    filas_personas: Dict[tuple, dict] = {}
    filas_ent_fin: Dict[str, dict] = {}
    filas_ent_soc: Dict[tuple, dict] = {}
    unidades_set = set()

    def obtener_persona_id_salida(p_row: dict, id_local_norm: str) -> str:
        if campo_pid == "id":
            val_id = str(p_row.get("id") or "").strip()
            assert val_id, f"La persona {id_local_norm} carece de columna 'id' en la nómina"
            return val_id
        return id_local_norm

    def registrar_proyecto(cod: str) -> dict:
        if cod in proyectos:
            return proyectos[cod]
        proy = bdh_by_code[cod]
        yr_ini, yr_conc = obtener_agno_inicio_bdh(proy, preferir_fallo=preferir_fallo)
        f_ini, f_fin = calcular_fechas_dialnet(yr_ini, proy.get("DURACION_MESES", ""), agno_concurso=yr_conc)
        importe, divisa = parsear_monto_bdh(proy.get("MONTO_ADJUDICADO", ""), proy.get("MONEDA", ""))
        es_local = es_institucion_local(proy["INSTITUCION_PRINCIPAL"], inst_local_norm)
        socios = resolver_entidades_socias(proy["INSTITUCION_PRINCIPAL"], ent_map, inst_local_norm)
        conv_cod = ent_map.get("ANID" if int(yr_ini) >= 2020 else "CONICYT", "ANID")
        tipo_id = mapear_tipo_dialnet(proy.get("PROGRAMA", ""), proy.get("INSTRUMENTO", ""))
        ambito = mapear_ambito_dialnet(proy.get("PROGRAMA", ""), proy.get("INSTRUMENTO", ""))

        if es_local and not socios:
            colab, colab_rol, rol_socia = "N", "", ""
        elif es_local and socios:
            colab, colab_rol, rol_socia = "S", "coordinador", "participante"
        else:
            colab, colab_rol, rol_socia = "S", "participante", "coordinador"

        proyectos[cod] = {
            "id": cod,
            "acronimo": "",
            "colaborativo": colab,
            "colaborativo_rol": colab_rol,
            "nombre": proy["NOMBRE_PROYECTO"].strip(),
            "nombre_en": "",
            "url": "",
            "ref": cod,
            "descripcion": f"Fuente: {proy['FUENTE_ANID']} | Institución Principal ANID: {proy['INSTITUCION_PRINCIPAL']}",
            "descripcion_en": "",
            "tipo_id": tipo_id,
            "convocante_entidad_id": conv_cod,
            "convocatoria_nombre": proy.get("NOMBRE_CONCURSO", "").strip(),
            "convocatoria_id": "",
            "convocatoria_bdns": "",
            "convocatoria_url": "",
            "programa_nombre": proy.get("PROGRAMA", "").strip(),
            "programa_id": "",
            "programa_url": "",
            "subprograma_nombre": proy.get("INSTRUMENTO", "").strip(),
            "subprograma_id": "",
            "subprograma_url": "",
            "fecha_inicio": f_ini,
            "fecha_fin": f_fin,
            "regimen": regimen_def,
            "importe": importe,
            "importe_visible": "S" if (es_local and importe) else "N",
            "importe_divisa": divisa if importe else "",
            "ambito": ambito,
            "caracter": caracter_def,
            "disclaimer": "",
            "disclaimer_en": "",
        }
        filas_ent_fin[cod] = {"financiacion_id": cod, "entidad_id": conv_cod, "orden": "1"}
        for soc_id in socios:
            filas_ent_soc[(cod, soc_id)] = {
                "financiacion_id": cod,
                "entidad_id": soc_id,
                "rol": rol_socia,
                "importe": importe,
                "importe_visible": "N",
                "importe_divisa": divisa if importe else "",
            }
        return proyectos[cod]

    # Cargar Nivel 1 + Nivel 2
    for _, row in df_ver.iterrows():
        cod = row["codigo_proyecto_anid"].strip()
        if cod not in bdh_by_code:
            continue
        pr = registrar_proyecto(cod)
        id_local, p = resolver_rut_en_nomina(row["id_local_persona"], pers_by_id)
        ap, no = [x.strip() for x in p["nombre"].split(",", 1)] if "," in p["nombre"] else (p["nombre"], "")
        filas_personas[(cod, id_local)] = {
            "financiacion_id": cod,
            "persona_id": obtener_persona_id_salida(p, id_local),
            "financiacion_socio_id": "",
            "nif": formatear_nif_chile(id_local),
            "pasaporte": "",
            "email": "",
            "nombre": no,
            "apellidos": ap,
            "afiliacion": cfg["institucion"]["nombre_oficial"],
            "rol": row["rol_sugerido"] or rol_inv_def,
            "fecha_inicio": pr["fecha_inicio"],
            "fecha_fin": pr["fecha_fin"],
        }
        for u in str(p["unidades"]).split("|"):
            if u.strip():
                unidades_set.add((cod, u.strip()))

    # Cargar Nivel 3 SOLO si fue aprobado manualmente (APROBADO=SI)
    for _, row in n3_aprobados.iterrows():
        cod = row["codigo_proyecto_anid"].strip()
        if cod not in bdh_by_code:
            continue
        sug_id = row["id_local_sugerido"].strip()
        assert sug_id, (
            f"El proyecto Nivel 3 {cod!r} tiene APROBADO=SI pero 'id_local_sugerido' está vacío. "
            f"Indique el RUT del investigador de la nómina antes de exportar."
        )
        pr = registrar_proyecto(cod)
        id_local, p = resolver_rut_en_nomina(sug_id, pers_by_id)
        ap, no = [x.strip() for x in p["nombre"].split(",", 1)] if "," in p["nombre"] else (p["nombre"], "")
        rol_n3 = str(row.get("rol_aprobado") or "").strip() or rol_ip_def
        filas_personas[(cod, id_local)] = {
            "financiacion_id": cod,
            "persona_id": obtener_persona_id_salida(p, id_local),
            "financiacion_socio_id": "",
            "nif": formatear_nif_chile(id_local),
            "pasaporte": "",
            "email": "",
            "nombre": no,
            "apellidos": ap,
            "afiliacion": cfg["institucion"]["nombre_oficial"],
            "rol": rol_n3,
            "fecha_inicio": pr["fecha_inicio"],
            "fecha_fin": pr["fecha_fin"],
        }
        for u in str(p["unidades"]).split("|"):
            if u.strip():
                unidades_set.add((cod, u.strip()))

    out_dir = cfg["rutas"]["salida_dialnet_dir"]
    escribir_csv_dialnet(os.path.join(out_dir, "financiaciones-tipos.csv"), ESQUEMAS_DIALNET["financiaciones-tipos.csv"], TIPOS_OFICIALES)
    escribir_csv_dialnet(os.path.join(out_dir, "financiaciones.csv"), ESQUEMAS_DIALNET["financiaciones.csv"], list(proyectos.values()))
    escribir_csv_dialnet(os.path.join(out_dir, "financiaciones_personas.csv"), ESQUEMAS_DIALNET["financiaciones_personas.csv"], list(filas_personas.values()))
    escribir_csv_dialnet(os.path.join(out_dir, "financiaciones_entidadesfinanciadoras.csv"), ESQUEMAS_DIALNET["financiaciones_entidadesfinanciadoras.csv"], list(filas_ent_fin.values()))
    escribir_csv_dialnet(os.path.join(out_dir, "financiaciones_entidadessocias.csv"), ESQUEMAS_DIALNET["financiaciones_entidadessocias.csv"], list(filas_ent_soc.values()))
    escribir_csv_dialnet(os.path.join(out_dir, "financiaciones_clasificaciones.csv"), ESQUEMAS_DIALNET["financiaciones_clasificaciones.csv"], [])
    escribir_csv_dialnet(
        os.path.join(out_dir, "financiaciones_unidades.csv"),
        ESQUEMAS_DIALNET["financiaciones_unidades.csv"],
        [{"financiacion_id": fid, "unidad_id": uid} for fid, uid in sorted(unidades_set)],
    )
    escribir_csv_dialnet(os.path.join(out_dir, "financiaciones_grupos.csv"), ESQUEMAS_DIALNET["financiaciones_grupos.csv"], [])

    entidades_set = set(ent_map.values()) if exigir_dicc else None
    conteos = validar_paquete_dialnet_con_asserts(
        out_dir,
        personas,
        campo_persona_id=campo_pid,
        entidades_validas=entidades_set,
    )
    print("[OK] 8 CSV generados y validados con 0 errores de asserts:", conteos)


if __name__ == "__main__":
    main()
