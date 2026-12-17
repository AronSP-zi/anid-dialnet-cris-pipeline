#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Orquestador maestro reproducible con registro automático del entorno y checksums SHA-256."""

import argparse
import os
import subprocess
import sys

from utils import cargar_config, guardar_json_utf8, leer_personas_con_asserts, metadata_entorno, sha256_archivo


def verificar_integridad_cache_local(cfg: dict) -> None:
    """Verifica que todos los snapshots esperados en 02_cache_apis/ existan sin modificar archivos."""
    personas = leer_personas_con_asserts(cfg["rutas"]["personas_csv"])
    dir_orcid = cfg["rutas"]["cache_orcid_dir"]
    dir_oa = cfg["rutas"]["cache_openalex_dir"]
    for _, row in personas.iterrows():
        orcid = row["ORCID"].strip()
        oa_id = row["OPENALEX"].strip()
        if orcid:
            ruta_o = os.path.join(dir_orcid, f"{orcid}.json")
            assert os.path.exists(ruta_o), f"Snapshot ORCID faltante en caché: {ruta_o}"
        if oa_id or orcid:
            clave_oa = oa_id if oa_id else f"orcid_{orcid}"
            ruta_oa = os.path.join(dir_oa, f"{clave_oa}.json")
            assert os.path.exists(ruta_oa), f"Snapshot OpenAlex faltante en caché: {ruta_oa}"


def main():
    parser = argparse.ArgumentParser(description="Ejecuta el pipeline completo de financiaciones ANID para Dialnet CRIS")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--omitir-descarga-apis", action="store_true", help="Usar snapshots JSON existentes en 02_cache_apis/ sin modificarlos")
    parser.add_argument("--limite", type=int, default=0, help="Modo piloto: descargar solo N investigadores en Fase 1 (0 = todos)")
    args = parser.parse_args()

    cfg = cargar_config(args.config)
    py = sys.executable

    if args.omitir_descarga_apis:
        verificar_integridad_cache_local(cfg)
        if not os.path.exists(cfg["rutas"]["manifest_apis_json"]):
            subprocess.run([py, "src/01_extraccion_apis.py", "--config", args.config, "--actualizar-manifest"], check=True)
    else:
        cmd_ext = [py, "src/01_extraccion_apis.py", "--config", args.config]
        if args.limite > 0:
            cmd_ext.extend(["--limite", str(args.limite)])
        subprocess.run(cmd_ext, check=True)

    subprocess.run([py, "src/02_cruce_y_auditoria.py", "--config", args.config], check=True)
    subprocess.run([py, "src/03_generar_dialnet_cris.py", "--config", args.config], check=True)
    subprocess.run([py, "src/04_generar_consolidado_visual.py", "--config", args.config], check=True)

    # Registrar bitácora de reproducibilidad (SO, CPU, Python, SHA-256 de entradas, config y salidas)
    registro = {
        "entorno": metadata_entorno(),
        "checksums_inputs": {},
        "checksums_salidas_dialnet": {},
    }
    rutas_auditadas = [
        args.config,
        cfg["rutas"]["personas_csv"],
        cfg["rutas"]["bdh_historica_csv"],
        cfg["rutas"]["bdh_milenio_csv"],
        cfg["rutas"]["diccionario_entidades_csv"],
        cfg["rutas"]["discrepancias_csv"],
    ]
    for ruta in rutas_auditadas:
        if ruta and os.path.exists(ruta):
            registro["checksums_inputs"][ruta.replace("\\", "/")] = sha256_archivo(ruta)

    out_dir = cfg["rutas"]["salida_dialnet_dir"]
    for fn in sorted(os.listdir(out_dir)):
        if fn.endswith(".csv"):
            ruta = os.path.join(out_dir, fn)
            registro["checksums_salidas_dialnet"][fn] = sha256_archivo(ruta)

    guardar_json_utf8(cfg["rutas"]["log_ejecucion_json"], registro)
    print(f"[OK] Ejecución completa registrada en {cfg['rutas']['log_ejecucion_json']}")


if __name__ == "__main__":
    main()
