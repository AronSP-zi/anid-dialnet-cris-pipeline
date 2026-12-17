#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FASE 1 — Extracción reproducible desde APIs públicas (ORCID v3.0 y OpenAlex).

Principios aplicados:
1. Guarda cada respuesta cruda en JSON inmutable con timestamp UTC y hash SHA-256.
2. Valida explícitamente el esquema JSON devuelto por cada API respetando `abortar_si_falla_esquema`.
3. No reescribe snapshots existentes cuando se usa la caché local ni almacena RUTs o nombres
   personales en `manifest_extraccion.json` (rutas normalizadas con '/').
"""

import argparse
import datetime
import json
import os
import time

import requests

from utils import (
    cargar_config,
    guardar_json_utf8,
    leer_personas_con_asserts,
    metadata_entorno,
    sha256_archivo,
)


class ErrorEsquemaAPI(RuntimeError):
    """Se lanza cuando una API externa devuelve un esquema inesperado o error de transporte tras reintentos."""


class RecursoNoEncontradoAPI(RuntimeError):
    """Se lanza ante HTTP 404/409 (perfil inexistente, desactivado o fusionado) para registrarlo sin abortar."""


def consultar_con_reintentos(
    session: requests.Session,
    url: str,
    headers: dict,
    timeout: int,
    max_reintentos: int,
) -> dict:
    ultimo_error = None
    for intento in range(1, max_reintentos + 1):
        try:
            resp = session.get(url, headers=headers, timeout=timeout)
            if resp.status_code == 200:
                data = resp.json()
                assert isinstance(data, dict), f"Respuesta JSON no es un objeto dict en {url}"
                return data
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(1.5 * intento)
                ultimo_error = f"HTTP {resp.status_code} en {url}"
                continue
            if resp.status_code in (404, 409):
                raise RecursoNoEncontradoAPI(f"HTTP {resp.status_code} en {url}: {resp.text[:200]}")
            raise ErrorEsquemaAPI(f"Error HTTP {resp.status_code} en {url}: {resp.text[:200]}")
        except (requests.RequestException, ValueError, AssertionError) as exc:
            ultimo_error = str(exc)
            time.sleep(1.0 * intento)
    raise ErrorEsquemaAPI(f"Fallo definitivo tras {max_reintentos} intentos en {url}: {ultimo_error}")


def validar_esquema_orcid_fundings(data: dict, orcid: str) -> None:
    if "group" not in data or not isinstance(data["group"], list):
        raise ErrorEsquemaAPI(
            f"Esquema inesperado en ORCID /fundings para {orcid}: falta clave lista 'group'"
        )


def validar_esquema_orcid_employments(data: dict, orcid: str) -> None:
    if "affiliation-group" not in data or not isinstance(data["affiliation-group"], list):
        raise ErrorEsquemaAPI(
            f"Esquema inesperado en ORCID /employments para {orcid}: falta clave lista 'affiliation-group'"
        )


def validar_esquema_openalex_works(data: dict, query_label: str) -> None:
    if "results" not in data or not isinstance(data["results"], list) or "meta" not in data:
        raise ErrorEsquemaAPI(
            f"Esquema inesperado en OpenAlex /works para {query_label}: faltan claves 'results'/'meta'"
        )


def extraer_orcid_autor(session: requests.Session, orcid: str, cfg: dict) -> dict:
    headers = {"Accept": "application/json", "User-Agent": f"ANID-DialnetCRIS-Pipeline/1.0 ({cfg['apis']['contact_email']})"}
    timeout = cfg["apis"]["timeout_segundos"]
    reintentos = cfg["apis"]["max_reintentos"]

    url_fund = f"https://pub.orcid.org/v3.0/{orcid}/fundings"
    url_emp = f"https://pub.orcid.org/v3.0/{orcid}/employments"

    fundings = consultar_con_reintentos(session, url_fund, headers, timeout, reintentos)
    validar_esquema_orcid_fundings(fundings, orcid)
    time.sleep(cfg["apis"]["pausa_entre_consultas_seg"])

    employments = consultar_con_reintentos(session, url_emp, headers, timeout, reintentos)
    validar_esquema_orcid_employments(employments, orcid)

    return {
        "api": "ORCID_PUBLIC_V3",
        "orcid": orcid,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "urls_consultadas": [url_fund, url_emp],
        "fundings": fundings,
        "employments": employments,
    }


def extraer_openalex_autor(
    session: requests.Session,
    openalex_id: str,
    orcid: str,
    cfg: dict,
) -> dict:
    """
    Consulta obras del autor en OpenAlex filtrando estrictamente por el ROR de la
    institución configurada en `config.yaml`.
    """
    ror_url = cfg["institucion"]["ror_id"]
    email = cfg["apis"]["contact_email"]
    headers = {"Accept": "application/json", "User-Agent": f"ANID-DialnetCRIS-Pipeline/1.0 (mailto:{email})"}
    timeout = cfg["apis"]["timeout_segundos"]
    reintentos = cfg["apis"]["max_reintentos"]

    if openalex_id:
        filtro_autor = f"authorships.author.id:https://openalex.org/{openalex_id}"
        etiqueta = openalex_id
    else:
        filtro_autor = f"authorships.author.orcid:https://orcid.org/{orcid}"
        etiqueta = orcid

    # Paginación estándar page=1..50 (hasta 10.000 obras por autor en el polite pool público sin API key)
    filtro = f"{filtro_autor},authorships.institutions.ror:{ror_url}"
    base_url = (
        f"https://api.openalex.org/works?filter={filtro}"
        f"&per-page=200&select=id,doi,title,publication_year,is_retracted,awards,funders,authorships&mailto={email}"
    )
    page = 1
    all_results = []
    urls_paginadas = []
    meta_final = {}

    while True:
        url = f"{base_url}&page={page}"
        data = consultar_con_reintentos(session, url, headers, timeout, reintentos)
        validar_esquema_openalex_works(data, etiqueta)
        urls_paginadas.append(url)
        meta_final = data.get("meta", {})
        batch = data.get("results", [])
        all_results.extend(batch)
        total_count = int(meta_final.get("count", 0) or 0)
        if not batch or len(all_results) >= total_count or page >= 50:
            break
        page += 1
        time.sleep(cfg["apis"]["pausa_entre_consultas_seg"])

    return {
        "api": "OPENALEX_WORKS_API",
        "autor_identificador": etiqueta,
        "ror_filtrado": ror_url,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "urls_consultadas": urls_paginadas,
        "meta": meta_final,
        "results": all_results,
    }


def main():
    parser = argparse.ArgumentParser(description="Fase 1: Extracción congelada desde ORCID y OpenAlex")
    parser.add_argument("--config", default="config.yaml", help="Ruta al archivo config.yaml")
    parser.add_argument("--forzar", action="store_true", help="Re-descargar aunque ya exista snapshot en caché")
    parser.add_argument("--actualizar-manifest", action="store_true", help="Regenerar manifest_extraccion.json verificando caché local sin llamadas HTTP")
    parser.add_argument("--limite", type=int, default=0, help="Modo piloto: consultar solo los primeros N investigadores con ORCID/OpenAlex (0 = todos)")
    args = parser.parse_args()

    cfg = cargar_config(args.config)
    abortar_esquema = bool((cfg.get("apis") or {}).get("abortar_si_falla_esquema", True))
    personas = leer_personas_con_asserts(cfg["rutas"]["personas_csv"])
    if args.limite > 0:
        personas = personas[(personas["ORCID"].str.strip() != "") | (personas["OPENALEX"].str.strip() != "")].head(args.limite).copy()
        print(f"[PILOTO] Limitando extracción a {len(personas)} investigadores con identificador.")
    dir_orcid = cfg["rutas"]["cache_orcid_dir"]
    dir_oa = cfg["rutas"]["cache_openalex_dir"]
    os.makedirs(dir_orcid, exist_ok=True)
    os.makedirs(dir_oa, exist_ok=True)

    manifest = {
        "entorno": metadata_entorno(),
        "total_personas_nomina": len(personas),
        "snapshots_orcid": {},
        "snapshots_openalex": {},
        "errores": [],
    }

    session = requests.Session()
    total_con_id = int(((personas["ORCID"].str.strip() != "") | (personas["OPENALEX"].str.strip() != "")).sum())
    procesados = 0
    for _, row in personas.iterrows():
        orcid = row["ORCID"].strip()
        oa_id = row["OPENALEX"].strip()
        if orcid or oa_id:
            procesados += 1
            if not args.actualizar_manifest:
                print(f"[{procesados}/{total_con_id}] {row['nombre']} (ORCID={orcid or '-'} | OA={oa_id or '-'})", flush=True)

        # 1) ORCID
        if orcid:
            ruta_o = os.path.join(dir_orcid, f"{orcid}.json")
            ruta_o_posix = ruta_o.replace("\\", "/")
            if (args.forzar or not os.path.exists(ruta_o)) and not args.actualizar_manifest:
                try:
                    payload = extraer_orcid_autor(session, orcid, cfg)
                except RecursoNoEncontradoAPI as exc:
                    print(f"  [AVISO AUDITABLE] ORCID 404/409 {orcid}: {exc}", flush=True)
                    manifest["errores"].append({
                        "orcid": orcid,
                        "api": "ORCID_PUBLIC_V3",
                        "tipo": "NOT_FOUND_OR_DEACTIVATED",
                        "detalle": str(exc),
                    })
                    payload = {
                        "api": "ORCID_PUBLIC_V3",
                        "orcid": orcid,
                        "status": "NOT_FOUND_OR_DEACTIVATED",
                        "error_detalle": str(exc),
                        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        "fundings": {"group": []},
                        "employments": {"affiliation-group": []},
                    }
                except ErrorEsquemaAPI as exc:
                    if abortar_esquema:
                        raise
                    manifest["errores"].append({
                        "orcid": orcid,
                        "api": "ORCID_PUBLIC_V3",
                        "tipo": "SCHEMA_OR_HTTP_ERROR",
                        "detalle": str(exc),
                    })
                    payload = None
                if payload is not None:
                    digest = guardar_json_utf8(ruta_o, payload)
                    time.sleep(cfg["apis"]["pausa_entre_consultas_seg"])
            else:
                assert os.path.exists(ruta_o), (
                    f"Snapshot ORCID faltante en caché local ({ruta_o_posix}). Ejecute sin --omitir-descarga-apis."
                )
                with open(ruta_o, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                digest = sha256_archivo(ruta_o)
                if payload.get("status") == "NOT_FOUND_OR_DEACTIVATED":
                    manifest["errores"].append({
                        "orcid": orcid,
                        "api": "ORCID_PUBLIC_V3",
                        "tipo": "NOT_FOUND_OR_DEACTIVATED",
                        "detalle": payload.get("error_detalle", "NOT_FOUND_OR_DEACTIVATED"),
                    })

            if payload is not None:
                manifest["snapshots_orcid"][orcid] = {
                    "orcid": orcid,
                    "archivo": ruta_o_posix,
                    "sha256": digest,
                    "timestamp_utc": payload.get("timestamp_utc", ""),
                }

        # 2) OpenAlex (usando OpenAlex ID o, en su defecto, ORCID)
        if oa_id or orcid:
            clave_archivo = oa_id if oa_id else f"orcid_{orcid}"
            ruta_oa = os.path.join(dir_oa, f"{clave_archivo}.json")
            ruta_oa_posix = ruta_oa.replace("\\", "/")
            if (args.forzar or not os.path.exists(ruta_oa)) and not args.actualizar_manifest:
                try:
                    payload = extraer_openalex_autor(session, oa_id, orcid, cfg)
                except RecursoNoEncontradoAPI as exc:
                    print(f"  [AVISO AUDITABLE] OpenAlex 404/409 {clave_archivo}: {exc}", flush=True)
                    manifest["errores"].append({
                        "openalex_id": oa_id,
                        "orcid": orcid,
                        "api": "OPENALEX_WORKS_API",
                        "tipo": "NOT_FOUND_OR_DEACTIVATED",
                        "detalle": str(exc),
                    })
                    payload = {
                        "api": "OPENALEX_WORKS_API",
                        "autor_identificador": oa_id or orcid,
                        "ror_filtrado": cfg["institucion"]["ror_id"],
                        "status": "NOT_FOUND_OR_DEACTIVATED",
                        "error_detalle": str(exc),
                        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        "meta": {"count": 0},
                        "results": [],
                    }
                except ErrorEsquemaAPI as exc:
                    if abortar_esquema:
                        raise
                    manifest["errores"].append({
                        "openalex_id": oa_id,
                        "orcid": orcid,
                        "api": "OPENALEX_WORKS_API",
                        "tipo": "SCHEMA_OR_HTTP_ERROR",
                        "detalle": str(exc),
                    })
                    payload = None
                if payload is not None:
                    digest = guardar_json_utf8(ruta_oa, payload)
                    time.sleep(cfg["apis"]["pausa_entre_consultas_seg"])
            else:
                assert os.path.exists(ruta_oa), (
                    f"Snapshot OpenAlex faltante en caché local ({ruta_oa_posix}). Ejecute sin --omitir-descarga-apis."
                )
                with open(ruta_oa, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                digest = sha256_archivo(ruta_oa)

            if payload is not None:
                manifest["snapshots_openalex"][clave_archivo] = {
                    "openalex_id": oa_id,
                    "orcid": orcid,
                    "archivo": ruta_oa_posix,
                    "sha256": digest,
                    "timestamp_utc": payload.get("timestamp_utc", ""),
                }

    guardar_json_utf8(cfg["rutas"]["manifest_apis_json"], manifest)
    print(
        f"[OK] Extracción completada. Snapshots ORCID: {len(manifest['snapshots_orcid'])} | "
        f"OpenAlex: {len(manifest['snapshots_openalex'])}"
    )


if __name__ == "__main__":
    main()
