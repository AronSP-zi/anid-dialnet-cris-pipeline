#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FASE 2 — Cruce determinístico por Niveles de Certeza y Matriz de Trazabilidad.

Separa vínculos respaldados por identificador persistente (Niveles 1 y 2) de los
casos nominales sin identificador persistente (Nivel 3 - Revisión Humana):
  - NIVEL_1_ORCID: Folio ANID confirmado en ORCID /fundings + afiliación institucional.
  - NIVEL_2_OPENALEX_ROR: Folio ANID confirmado en OpenAlex /works con ROR institucional
    en la autoría del investigador consultado (descartando obras retractadas).
  - NIVEL_3_REVISION_HUMANA: Proyecto BDH de la institución que carece de un Investigador
    Principal (IP) verificado en Nivel 1 o Nivel 2 (preservando aprobaciones previas).
"""

import argparse
import json
import os
import re
from typing import Dict, List, Optional, Tuple

import pandas as pd

from utils import (
    cargar_bdh_unificada,
    cargar_config,
    es_institucion_local,
    formatear_nif_chile,
    indexar_bdh_canonico,
    leer_personas_con_asserts,
    normalizar_folio,
    norm_texto,
    obtener_agno_inicio_bdh,
    sha256_archivo,
    tokens_nombre,
)

PATRON_AGENCIA_NACIONAL = re.compile(
    r"ANID|CONICYT|FONDECYT|FONDEF|FONDEQUIP|FONIS|FONDAP|MILENIO|MILLENNIUM|"
    r"CHILE|CORFO|INACH|MINISTERIO|NACIONAL DE INVESTIG|COMISION NACIONAL|"
    r"CIENTIFICA Y TECNOLOGICA|NATIONAL RESEARCH AND DEVELOPMENT AGENCY|"
    r"NATIONAL COMMISSION FOR SCIENTIFIC|PROGRAMA DE INVESTIGACION ASOCIATIVA",
    re.IGNORECASE,
)


def es_ip_por_nombre(nombre_nomina: str, nombre_resp_anid: str) -> bool:
    """
    Determina si la persona de la nómina corresponde al responsable ANID (IP).
    Exige coincidencia simultánea del primer apellido (tolerando omisión de apellido
    materno en ANID) y al menos un nombre de pila, descartando contradicciones de segundo nombre.
    """
    resp_toks = set(tokens_nombre(nombre_resp_anid))
    if not resp_toks:
        return False
    if "," in str(nombre_nomina):
        ap, no = [x.strip() for x in str(nombre_nomina).split(",", 1)]
        ap_toks = tokens_nombre(ap)
        no_toks = tokens_nombre(no)
        if not ap_toks or not no_toks:
            return False
        if ap_toks[0] not in resp_toks:
            return False
        return bool(set(no_toks) & resp_toks)

    nom_toks = tokens_nombre(nombre_nomina)
    return len(nom_toks) >= 2 and set(nom_toks).issubset(resp_toks)


def es_exclusion_auditada(
    cod_proyecto: str,
    orcid: str,
    cfg: dict,
    openalex_id: str = "",
) -> Tuple[bool, str]:
    """
    Verifica si un vínculo (codigo_proyecto_anid + orcid/openalex_id) figura en
    `reglas_carga.exclusiones_auditadas` para descartar colisiones confirmadas de folios
    sin alterar la caché cruda ni usar RUTs.
    """
    exclusiones = (cfg.get("reglas_carga") or {}).get("exclusiones_auditadas") or []
    cod_norm = normalizar_folio(cod_proyecto)
    orcid_clean = (orcid or "").strip()
    oa_clean = (openalex_id or "").strip().upper()
    for exc in exclusiones:
        if not isinstance(exc, dict):
            continue
        exc_cod = normalizar_folio(exc.get("codigo_proyecto_anid", ""))
        if not exc_cod or exc_cod != cod_norm:
            continue
        exc_orcid = str(exc.get("orcid", "")).strip()
        exc_oa = str(exc.get("openalex_id", "")).strip().upper()
        if not exc_orcid and not exc_oa:
            return True, str(exc.get("motivo", "EXCLUSION_AUDITADA"))
        match_orcid = bool(exc_orcid and orcid_clean and exc_orcid == orcid_clean)
        match_oa = bool(exc_oa and oa_clean and exc_oa == oa_clean)
        if match_orcid or match_oa:
            return True, str(exc.get("motivo", "EXCLUSION_AUDITADA"))
    return False, ""


def es_colision_temporal_agencia_extranjera(
    agno_anid: Optional[str],
    agno_evidencia: Optional[str],
    funder_name: Optional[str],
    cfg: dict,
) -> Tuple[bool, str]:
    """
    Detecta colisiones de folios numéricos donde la evidencia API (ORCID u OpenAlex) cita
    una agencia extranjera (ej. NSF EPSCoR, NIH, ERC, AEI) fuera de una ventana temporal
    razonable respecto al concurso ANID.
    """
    agencia = (funder_name or "").strip()
    if not agencia or PATRON_AGENCIA_NACIONAL.search(norm_texto(agencia)):
        return False, ""
    yr_c = re.sub(r"[^0-9]", "", str(agno_anid or ""))
    yr_w = re.sub(r"[^0-9]", "", str(agno_evidencia or ""))
    if len(yr_c) != 4 or len(yr_w) != 4:
        return False, ""
    brecha = int(yr_w) - int(yr_c)
    max_brecha = int((cfg.get("reglas_carga") or {}).get("max_brecha_agnos_agencia_extranjera", 20))
    if brecha > max_brecha or brecha < -2:
        return (
            True,
            f"Colisión temporal/agencia extranjera ({agencia!r}, año API {yr_w} vs ANID {yr_c})",
        )
    return False, ""


def tiene_afiliacion_ua_en_orcid(orcid_payload: dict, cfg: dict) -> Tuple[bool, str]:
    """Verifica si el perfil ORCID declara empleo en la institución por ROR, Ringgold, GRID o variantes de nombre."""
    ror_code = cfg["institucion"]["ror_code"].lower()
    ringgold = cfg["institucion"]["ringgold_id"]
    grid = cfg["institucion"]["grid_id"].lower()
    variantes = {norm_texto(v) for v in cfg["institucion"]["variantes_texto_orcid"]}

    emp = orcid_payload.get("employments") or {}
    for grp in emp.get("affiliation-group") or []:
        for s in grp.get("summaries") or []:
            es = s.get("employment-summary") or {}
            org = es.get("organization") or {}
            org_name = norm_texto(org.get("name", ""))
            disamb = org.get("disambiguated-organization") or {}
            disamb_id = str(disamb.get("disambiguated-organization-identifier", "")).lower()
            if ror_code in disamb_id or grid in disamb_id or disamb_id == ringgold:
                return True, f"ORCID_ORG_ID:{disamb_id}"
            if org_name in variantes:
                return True, f"ORCID_ORG_NAME:{org.get('name', '')}"
    return False, "SIN_AFILIACION_UA_EN_ORCID"


def extraer_folios_desde_orcid(orcid_payload: dict) -> List[dict]:
    """Extrae folios declarados en ORCID /fundings recorriendo grupo y todos los summaries."""
    encontrados = []
    fund = orcid_payload.get("fundings") or {}
    for grp in fund.get("group") or []:
        summaries = [s for s in (grp.get("funding-summary") or []) if isinstance(s, dict)]
        titulo_orcid = ""
        org_orcid = ""
        agno_orcid = ""
        if summaries:
            s0 = summaries[0]
            t_obj = (s0.get("title") or {}).get("title") or {}
            titulo_orcid = t_obj.get("value") or ""
            org_orcid = (s0.get("organization") or {}).get("name") or ""
            y_obj = (s0.get("start-date") or {}).get("year") or {}
            agno_orcid = str(y_obj.get("value") or "")

        ext_ids = list((grp.get("external-ids") or {}).get("external-id") or [])
        for s in summaries:
            ext_ids.extend((s.get("external-ids") or {}).get("external-id") or [])

        vistos_grupo = set()
        for eid in ext_ids:
            if not isinstance(eid, dict):
                continue
            val = eid.get("external-id-value") or ""
            folio_norm = normalizar_folio(val)
            if folio_norm and folio_norm not in vistos_grupo:
                vistos_grupo.add(folio_norm)
                encontrados.append({
                    "folio_crudo": val,
                    "folio_norm": folio_norm,
                    "titulo_api": titulo_orcid,
                    "agencia_api": org_orcid,
                    "agno_api": agno_orcid,
                })
    return encontrados


def _authorship_corresponde_a_investigador(auth: dict, oa_clean: str, orc_clean: str) -> bool:
    autor_obj = auth.get("author") or {}
    aid = str(autor_obj.get("id") or "").lower().rstrip("/")
    aorc = str(autor_obj.get("orcid") or "").lower().rstrip("/")
    if oa_clean and (aid == oa_clean or aid.endswith("/" + oa_clean)):
        return True
    if orc_clean and (aorc == orc_clean or aorc.endswith("/" + orc_clean)):
        return True
    return False


def extraer_folios_desde_openalex(
    oa_payload: dict,
    cfg: dict,
    openalex_id: str = "",
    orcid: str = "",
) -> List[dict]:
    """
    Extrae folios de grants/awards únicamente en obras donde se verifica el ROR UA.
    Cuando se provee `openalex_id` u `orcid` y `exigir_ror_institucional_en_autor_openalex` es True,
    exige que la afiliación ROR UA corresponda específicamente al autor consultado.
    """
    ror_objetivo = cfg["institucion"]["ror_id"].lower()
    oa_inst_objetivo = cfg["institucion"]["openalex_id"].lower()
    exigir_en_autor = (cfg.get("reglas_carga") or {}).get("exigir_ror_institucional_en_autor_openalex", True)
    oa_clean = (openalex_id or "").strip().lower()
    orc_clean = (orcid or "").strip().lower()
    filtrar_por_autor = exigir_en_autor and bool(oa_clean or orc_clean)

    encontrados = []
    for work in oa_payload.get("results", []):
        tiene_ror_institucional = False
        for auth in work.get("authorships", []):
            if filtrar_por_autor and not _authorship_corresponde_a_investigador(auth, oa_clean, orc_clean):
                continue
            for inst in auth.get("institutions", []):
                ror_w = str(inst.get("ror") or "").lower()
                id_w = str(inst.get("id") or "").lower()
                if ror_w == ror_objetivo or id_w == oa_inst_objetivo:
                    tiene_ror_institucional = True
                    break
            if tiene_ror_institucional:
                break
        if not tiene_ror_institucional:
            continue

        lista_awards = work.get("awards") or work.get("grants") or []
        for award in lista_awards:
            award_id = award.get("funder_award_id") or award.get("award_id")
            folio_norm = normalizar_folio(award_id)
            if folio_norm:
                encontrados.append({
                    "folio_crudo": str(award_id),
                    "folio_norm": folio_norm,
                    "work_id": work.get("id", ""),
                    "doi": work.get("doi") or "",
                    "titulo_obra": work.get("title") or "",
                    "agno_obra": work.get("publication_year") or "",
                    "is_retracted": bool(work.get("is_retracted", False)),
                    "funder_name": award.get("funder_display_name") or "",
                })
    return encontrados


def sugerir_candidato_por_nombre(resp_anid: str, personas_index: List[dict]) -> Tuple[str, str, str]:
    """
    Solo para Nivel 3 (revisión humana): sugiere un posible investigador por secuencia
    estricta de apellidos + nombre, NUNCA para asignación automática sin aprobación.
    """
    rtoks = tokens_nombre(resp_anid)
    if len(rtoks) < 2:
        return "", "", "SIN_COINCIDENCIA"
    candidatos = []
    for p in personas_index:
        ap = p["ap_toks"]
        no = p["no_toks"]
        if not ap or not no:
            continue
        ap_len = len(ap)
        idx_found = -1
        for i in range(len(rtoks) - ap_len + 1):
            if rtoks[i : i + ap_len] == ap:
                idx_found = i
                break
        if idx_found == -1:
            continue
        given = rtoks[:idx_found] + rtoks[idx_found + ap_len :]
        if not given:
            continue
        if ap_len == 1:
            if set(no) == set(given):
                candidatos.append(p)
        elif no[0] in given:
            if len(no) >= 2 and len(given) >= 2 and not (set(no) & (set(given) - {no[0]})):
                continue
            candidatos.append(p)
    if len(candidatos) == 1:
        c = candidatos[0]
        return c["id_local_norm"], c["nombre"], "CANDIDATO_UNICO_POR_NOMBRE"
    if len(candidatos) > 1:
        return "", " | ".join(c["nombre"] for c in candidatos), "HOMONIMO_AMBIGUO"
    return "", "", "INVESTIGADOR_NO_EN_NOMINA"


def fusionar_decisiones_previas_nivel3(registros_nivel_3: List[dict], ruta_csv_existente: str) -> List[dict]:
    """
    Preserva decisiones humanas previas (`APROBADO=SI/NO`, `rol_aprobado`, `observacion_auditor`
    e `id_local_sugerido` editado manualmente) leyendo con `utf-8-sig` (tolera BOM de Excel).
    """
    if not ruta_csv_existente or not os.path.exists(ruta_csv_existente):
        return registros_nivel_3
    prev_df = pd.read_csv(ruta_csv_existente, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    if "codigo_proyecto_anid" not in prev_df.columns:
        return registros_nivel_3
    prev_por_cod = {r["codigo_proyecto_anid"].strip(): r.to_dict() for _, r in prev_df.iterrows()}

    for fila in registros_nivel_3:
        cod = fila["codigo_proyecto_anid"]
        ant = prev_por_cod.get(cod)
        if not ant:
            continue
        aprob_ant = str(ant.get("APROBADO") or "").strip().upper()
        obs_ant = str(ant.get("observacion_auditor") or "").strip()
        id_ant = str(ant.get("id_local_sugerido") or "").strip()
        nom_ant = str(ant.get("nombre_nomina_sugerido") or "").strip()
        rol_ant = str(ant.get("rol_aprobado") or "").strip()
        if aprob_ant in {"SI", "NO"}:
            fila["APROBADO"] = aprob_ant
            fila["estado_validacion"] = (
                "APROBADO_REVISION_HUMANA" if aprob_ant == "SI" else "RECHAZADO_REVISION_HUMANA"
            )
            if id_ant:
                fila["id_local_sugerido"] = id_ant
            if nom_ant:
                fila["nombre_nomina_sugerido"] = nom_ant
            if rol_ant:
                fila["rol_aprobado"] = rol_ant
        if obs_ant:
            fila["observacion_auditor"] = obs_ant
    return registros_nivel_3


def main():
    parser = argparse.ArgumentParser(description="Fase 2: Cruce por niveles de certeza y matriz de trazabilidad")
    parser.add_argument("--config", default="config.yaml", help="Ruta al archivo config.yaml")
    args = parser.parse_args()

    cfg = cargar_config(args.config)
    reglas = cfg.get("reglas_carga") or {}
    rol_ip = reglas.get("rol_investigador_principal", "IP")
    rol_inv = reglas.get("rol_coinvestigador", "INV")
    bloquear_retractadas = bool(reglas.get("bloquear_obras_retractadas_nivel_2", True))
    preferir_fallo = bool(reglas.get("preferir_agno_fallo_anid", True))

    personas = leer_personas_con_asserts(cfg["rutas"]["personas_csv"])
    bdh = cargar_bdh_unificada(cfg["rutas"]["bdh_historica_csv"], cfg["rutas"]["bdh_milenio_csv"])
    bdh_por_codigo, bdh_por_folio = indexar_bdh_canonico(bdh)

    personas_index = []
    for _, r in personas.iterrows():
        nm = r["nombre"].strip()
        ap, no = [x.strip() for x in nm.split(",", 1)] if "," in nm else (nm, "")
        personas_index.append({
            "id_local_norm": r["id_local_norm"],
            "nombre": nm,
            "ap_toks": tokens_nombre(ap),
            "no_toks": tokens_nombre(no),
        })

    dir_orcid = cfg["rutas"]["cache_orcid_dir"]
    dir_oa = cfg["rutas"]["cache_openalex_dir"]
    inst_local_norm = norm_texto(cfg["institucion"]["nombre_anid_exacto"])

    registros_trazabilidad = []
    alertas_retracciones = []
    exclusiones_aplicadas = 0
    colisiones_temporales_descartadas = 0
    pares_verificados = set()
    folios_ua_con_ip_verificado = set()
    folios_ua_con_algun_vinculo = set()

    # --- NIVEL 1 (ORCID) y NIVEL 2 (OpenAlex + ROR UA en autor) ---
    for _, p in personas.iterrows():
        id_local = p["id_local_norm"]
        nif = formatear_nif_chile(id_local)
        orcid = p["ORCID"].strip()
        oa_id = p["OPENALEX"].strip()

        # 1) Procesar snapshot ORCID (Nivel 1)
        if orcid:
            ruta_o = os.path.join(dir_orcid, f"{orcid}.json")
            ruta_o_posix = ruta_o.replace("\\", "/")
            if os.path.exists(ruta_o):
                with open(ruta_o, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                sha_o = sha256_archivo(ruta_o)
                ts_o = payload.get("timestamp_utc", "")
                afil_ok, detalle_afil = tiene_afiliacion_ua_en_orcid(payload, cfg)
                for item in extraer_folios_desde_orcid(payload):
                    proy = bdh_por_folio.get(item["folio_norm"])
                    if not proy:
                        continue
                    cod = proy["CODIGO_PROYECTO"].strip()
                    excluido, _ = es_exclusion_auditada(cod, orcid, cfg, openalex_id=oa_id)
                    if excluido:
                        exclusiones_aplicadas += 1
                        continue
                    yr_ini, _ = obtener_agno_inicio_bdh(proy, preferir_fallo=preferir_fallo)
                    es_col_o, _ = es_colision_temporal_agencia_extranjera(
                        yr_ini, item.get("agno_api", ""), item.get("agencia_api", ""), cfg
                    )
                    if es_col_o:
                        colisiones_temporales_descartadas += 1
                        continue
                    es_inst_local = es_institucion_local(proy["INSTITUCION_PRINCIPAL"], inst_local_norm)
                    if not afil_ok and not es_inst_local:
                        continue
                    if (cod, id_local) in pares_verificados:
                        continue
                    pares_verificados.add((cod, id_local))
                    rol_asig = rol_ip if es_ip_por_nombre(p["nombre"], proy["NOMBRE_RESPONSABLE"]) else rol_inv
                    if es_inst_local:
                        folios_ua_con_algun_vinculo.add(cod)
                        if rol_asig == rol_ip:
                            folios_ua_con_ip_verificado.add(cod)
                    registros_trazabilidad.append({
                        "nivel_certeza": "NIVEL_1_ORCID",
                        "estado_validacion": "VERIFICADO_IDENTIFICADOR",
                        "codigo_proyecto_anid": cod,
                        "fuente_anid": proy["FUENTE_ANID"],
                        "institucion_principal_anid": proy["INSTITUCION_PRINCIPAL"],
                        "es_institucion_principal_local": "SI" if es_inst_local else "NO",
                        "id_local_persona": id_local,
                        "nif_persona": nif,
                        "nombre_persona_nomina": p["nombre"],
                        "nombre_responsable_anid": proy["NOMBRE_RESPONSABLE"],
                        "rol_sugerido": rol_asig,
                        "llave_primaria": f"ORCID:{orcid} + FOLIO:{item['folio_norm']}",
                        "agencia_reportada_api": item.get("agencia_api", ""),
                        "evidencia_afiliacion": detalle_afil if afil_ok else "BDH_INSTITUCION_PRINCIPAL_LOCAL",
                        "api_fuente": "ORCID_PUBLIC_V3",
                        "fecha_consulta_utc": ts_o,
                        "archivo_json_respaldo": ruta_o_posix,
                        "sha256_json": sha_o,
                        "url_evidencia": f"https://orcid.org/{orcid}",
                    })

        # 2) Procesar snapshot OpenAlex con filtro ROR UA en la autoría del investigador (Nivel 2)
        clave_oa = oa_id if oa_id else (f"orcid_{orcid}" if orcid else "")
        if clave_oa:
            ruta_oa = os.path.join(dir_oa, f"{clave_oa}.json")
            ruta_oa_posix = ruta_oa.replace("\\", "/")
            if os.path.exists(ruta_oa):
                with open(ruta_oa, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                sha_oa = sha256_archivo(ruta_oa)
                ts_oa = payload.get("timestamp_utc", "")
                for item in extraer_folios_desde_openalex(payload, cfg, openalex_id=oa_id, orcid=orcid):
                    proy = bdh_por_folio.get(item["folio_norm"])
                    if not proy:
                        continue
                    cod = proy["CODIGO_PROYECTO"].strip()
                    excluido, _ = es_exclusion_auditada(cod, orcid, cfg, openalex_id=oa_id)
                    if excluido:
                        exclusiones_aplicadas += 1
                        continue
                    yr_ini, _ = obtener_agno_inicio_bdh(proy, preferir_fallo=preferir_fallo)
                    es_colision_ext, _ = es_colision_temporal_agencia_extranjera(
                        yr_ini, item.get("agno_obra", ""), item.get("funder_name", ""), cfg
                    )
                    if es_colision_ext:
                        colisiones_temporales_descartadas += 1
                        continue
                    if item.get("is_retracted"):
                        alertas_retracciones.append({
                            "codigo_proyecto_anid": cod,
                            "id_local_persona": id_local,
                            "nombre_persona_nomina": p["nombre"],
                            "work_id_openalex": item["work_id"],
                            "doi": item["doi"],
                            "titulo_obra": item.get("titulo_obra", ""),
                            "agno_obra": item.get("agno_obra", ""),
                            "alerta": "OBRA_RETRACTADA_BLOQUEADA_EN_NIVEL_2" if bloquear_retractadas else "OBRA_RETRACTADA_DETECTADA_EN_OPENALEX",
                        })
                        if bloquear_retractadas:
                            continue
                    if (cod, id_local) in pares_verificados:
                        continue
                    es_inst_local = es_institucion_local(proy["INSTITUCION_PRINCIPAL"], inst_local_norm)
                    pares_verificados.add((cod, id_local))
                    rol_asig = rol_ip if es_ip_por_nombre(p["nombre"], proy["NOMBRE_RESPONSABLE"]) else rol_inv
                    if es_inst_local:
                        folios_ua_con_algun_vinculo.add(cod)
                        if rol_asig == rol_ip:
                            folios_ua_con_ip_verificado.add(cod)
                    registros_trazabilidad.append({
                        "nivel_certeza": "NIVEL_2_OPENALEX_ROR",
                        "estado_validacion": "VERIFICADO_COSECHADOR_ROR",
                        "codigo_proyecto_anid": cod,
                        "fuente_anid": proy["FUENTE_ANID"],
                        "institucion_principal_anid": proy["INSTITUCION_PRINCIPAL"],
                        "es_institucion_principal_local": "SI" if es_inst_local else "NO",
                        "id_local_persona": id_local,
                        "nif_persona": nif,
                        "nombre_persona_nomina": p["nombre"],
                        "nombre_responsable_anid": proy["NOMBRE_RESPONSABLE"],
                        "rol_sugerido": rol_asig,
                        "llave_primaria": f"OPENALEX:{oa_id or orcid} + ROR:{cfg['institucion']['ror_code']} + FOLIO:{item['folio_norm']}",
                        "agencia_reportada_api": item.get("funder_name", ""),
                        "evidencia_afiliacion": f"ROR_AUTOR:{cfg['institucion']['ror_id']}",
                        "api_fuente": "OPENALEX_WORKS_API",
                        "fecha_consulta_utc": ts_oa,
                        "archivo_json_respaldo": ruta_oa_posix,
                        "sha256_json": sha_oa,
                        "url_evidencia": item["doi"] or item["work_id"],
                    })

    # --- NIVEL 3 (REVISIÓN HUMANA): Proyectos BDH de la UA sin IP verificado en Nivel 1/2 ---
    registros_nivel_3 = []
    for cod, proy in bdh_por_codigo.items():
        if not es_institucion_local(proy["INSTITUCION_PRINCIPAL"], inst_local_norm):
            continue
        if cod in folios_ua_con_ip_verificado:
            continue
        sug_id, sug_nom, motivo_base = sugerir_candidato_por_nombre(proy["NOMBRE_RESPONSABLE"], personas_index)
        if cod in folios_ua_con_algun_vinculo:
            motivo = f"SOLO_INV_EN_N1_N2_FALTA_IP ({motivo_base})"
        else:
            motivo = motivo_base
        yr_ini, _ = obtener_agno_inicio_bdh(proy, preferir_fallo=preferir_fallo)
        registros_nivel_3.append({
            "nivel_certeza": "NIVEL_3_REVISION_HUMANA",
            "estado_validacion": "PENDIENTE_REVISION_HUMANA",
            "APROBADO": "PENDIENTE",
            "codigo_proyecto_anid": cod,
            "agno_concurso": yr_ini,
            "programa": proy["PROGRAMA"],
            "instrumento": proy["INSTRUMENTO"],
            "nombre_proyecto": proy["NOMBRE_PROYECTO"],
            "nombre_responsable_anid": proy["NOMBRE_RESPONSABLE"],
            "id_local_sugerido": sug_id,
            "nombre_nomina_sugerido": sug_nom,
            "rol_aprobado": rol_ip,
            "motivo_revision": motivo,
            "observacion_auditor": "",
        })

    ruta_disc = cfg["rutas"]["discrepancias_csv"]
    registros_nivel_3 = fusionar_decisiones_previas_nivel3(registros_nivel_3, ruta_disc)

    df_verificados = pd.DataFrame(registros_trazabilidad)
    df_nivel3 = pd.DataFrame(registros_nivel_3)
    if not df_verificados.empty:
        assert set(df_verificados["nivel_certeza"]).issubset({"NIVEL_1_ORCID", "NIVEL_2_OPENALEX_ROR"}), (
            "Contaminación detectada: un registro Nivel 3 se filtró en la tabla de verificados."
        )
    if not df_nivel3.empty:
        assert (df_nivel3["nivel_certeza"] == "NIVEL_3_REVISION_HUMANA").all()

    os.makedirs(os.path.dirname(ruta_disc), exist_ok=True)
    df_nivel3.to_csv(ruta_disc, index=False, encoding="utf-8", lineterminator="\n")

    ruta_ver_csv = cfg["rutas"].get(
        "verificados_csv", os.path.join(os.path.dirname(ruta_disc), "verificados_trazabilidad.csv")
    )
    df_verificados.to_csv(ruta_ver_csv, index=False, encoding="utf-8", lineterminator="\n")

    with pd.ExcelWriter(cfg["rutas"]["auditoria_xlsx"], engine="openpyxl") as writer:
        resumen = pd.DataFrame([
            {"Capa / Nivel de Certeza": "Nivel 1 — ORCID (/fundings + afiliación institucional)", "Registros": int((df_verificados["nivel_certeza"] == "NIVEL_1_ORCID").sum()) if not df_verificados.empty else 0, "Ingreso automático a CSV Dialnet": "SI"},
            {"Capa / Nivel de Certeza": f"Nivel 2 — OpenAlex (/works + ROR {cfg['institucion']['ror_code']} en autor)", "Registros": int((df_verificados["nivel_certeza"] == "NIVEL_2_OPENALEX_ROR").sum()) if not df_verificados.empty else 0, "Ingreso automático a CSV Dialnet": "SI"},
            {"Capa / Nivel de Certeza": "Nivel 3 — BDH institucional sin IP verificado (Revisión humana)", "Registros": len(df_nivel3), "Ingreso automático a CSV Dialnet": "NO (requiere APROBADO=SI)"},
        ])
        resumen.to_excel(writer, sheet_name="1_Resumen_Certeza", index=False)
        df_verificados.to_excel(writer, sheet_name="2_Verificados_Nivel1_y_2", index=False)
        df_nivel3.to_excel(writer, sheet_name="3_Discrepancias_Nivel3_Manual", index=False)
        df_retract = pd.DataFrame(alertas_retracciones)
        df_retract.to_excel(writer, sheet_name="4_Alerta_Retracciones_Zombies", index=False)

        ids_con_verif = set(df_verificados["id_local_persona"]) if not df_verificados.empty else set()
        ids_con_n3 = set(df_nivel3["id_local_sugerido"]) - {""} if not df_nivel3.empty else set()
        diag_rows = []
        for _, p in personas.iterrows():
            idl = p["id_local_norm"]
            tiene_o = bool(p["ORCID"].strip())
            tiene_oa = bool(p["OPENALEX"].strip())
            sin_ids = not tiene_o and not tiene_oa
            en_v = idl in ids_con_verif
            en_n3 = idl in ids_con_n3
            if en_v:
                diag = "VINCULADO_IDENTIFICADOR_PERSISTENTE"
            elif en_n3:
                diag = "SOLO_CANDIDATO_NIVEL_3_REVISION_HUMANA"
            elif sin_ids:
                diag = "SIN_IDENTIFICADORES_ORCID_NI_OPENALEX"
            else:
                diag = "CON_ID_SIN_FINANCIAMIENTO_DETECTABLE"
            diag_rows.append({
                "id_local": idl,
                "rol_institucional": p.get("rol", ""),
                "nombre": p["nombre"],
                "tiene_orcid": "SI" if tiene_o else "NO",
                "tiene_openalex": "SI" if tiene_oa else "NO",
                "sin_orcid_ni_openalex": "SI" if sin_ids else "NO",
                "estado_cobertura_financiamiento": diag,
            })
        pd.DataFrame(diag_rows).to_excel(writer, sheet_name="5_Diagnostico_Cobertura", index=False)

    print(
        f"[OK] Cruce finalizado. "
        f"Verificados (Nivel 1+2): {len(df_verificados)} | "
        f"Revisión humana (Nivel 3): {len(df_nivel3)} | "
        f"Exclusiones auditadas: {exclusiones_aplicadas} | "
        f"Colisiones temporales extranjeras descartadas: {colisiones_temporales_descartadas}"
    )


if __name__ == "__main__":
    main()
