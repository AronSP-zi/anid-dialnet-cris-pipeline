#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Utilidades determinísticas, validaciones (asserts) y normalización de llaves."""

import datetime
import hashlib
import json
import os
import platform
import re
import sys
import unicodedata
from typing import Dict, List, Optional, Tuple

import pandas as pd
import yaml

STOPWORDS = {
    "DE", "DEL", "LA", "LAS", "LOS", "DA", "DO", "DOS", "DAS",
    "VAN", "VON", "SAN", "SANTA", "Y", "E",
}

CODIGOS_PROYECTO_INVALIDOS = {
    "", "-", "0", "NAN", "NONE", "NULL", "NA", "N_A", "N/A",
    "SININFORMACION", "SIN_INFORMACION", "SIN INFORMACION",
    "NOAPLICA", "NO_APLICA", "NO APLICA", "S_I", "S/I",
}

INSTITUCIONES_PLACEHOLDER = {
    "", "-", "NO APLICA", "SIN INFORMACION", "SININFORMACION",
    "SOCIEDAD ANONIMA", "PERSONA NATURAL", "PARTICULAR", "POR DEFINIR",
}

REGEX_RUT_LOCAL = re.compile(r"^[0-9]{7,9}[0-9K]$")
REGEX_ORCID = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
REGEX_FECHA_DIALNET = re.compile(r"^\d{2}/\d{2}/\d{4}$")
REGEX_IMPORTE_DIALNET = re.compile(r"^\d+\.\d{2}$")


def cargar_config(ruta_config: str = "config.yaml") -> dict:
    with open(ruta_config, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    assert cfg.get("encoding", "").lower() == "utf-8", "La codificación debe ser explícitamente utf-8"
    return cfg


def sha256_archivo(ruta: str) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(65536), b""):
            h.update(bloque)
    return h.hexdigest()


def sha256_texto(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def metadata_entorno() -> dict:
    return {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "sistema_operativo": platform.platform(),
        "procesador": platform.processor() or platform.machine(),
        "arquitectura": platform.architecture()[0],
        "python_version": sys.version.split()[0],
        "pandas_version": pd.__version__,
    }


def norm_texto(s: Optional[str]) -> str:
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return ""
    s = str(s).strip().upper()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    # Unificar apóstrofos dentro de apellidos/nombres (ej. O'HIGGINS -> OHIGGINS) antes de limpiar puntuación
    s = re.sub(r"(?<=[A-Z])['’´`](?=[A-Z])", "", s)
    s = re.sub(r"[^A-Z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def tokens_nombre(s: Optional[str]) -> List[str]:
    return [t for t in norm_texto(s).split() if len(t) > 1 and t not in STOPWORDS]


def validar_y_normalizar_rut_local(valor_crudo: str) -> str:
    """
    Valida que el RUT / id_local conserve formato alfanumérico íntegro (nunca leído como float)
    de 8 a 10 caracteres terminados en dígito o K.
    """
    assert valor_crudo is not None, "RUT / id_local nulo detectado"
    crudo_str = str(valor_crudo).strip().upper()
    assert not re.search(r"\.0+$", crudo_str), (
        f"RUT truncado/corrompido como flotante: {valor_crudo!r}. Leer siempre con dtype=str."
    )
    limpio = crudo_str.replace(".", "").replace("-", "")
    assert REGEX_RUT_LOCAL.match(limpio), (
        f"Formato de RUT / id_local inválido o truncado: {valor_crudo!r} -> {limpio!r}"
    )
    return limpio


def resolver_rut_en_nomina(valor_crudo: str, pers_by_id: Dict[str, dict]) -> Tuple[str, dict]:
    """
    Resuelve un RUT contra el índice de la nómina oficial tolerando diferencia de cero inicial
    (ej. cero inicial agregado manualmente en Excel frente al identificador sin cero en la nómina).
    """
    limpio = validar_y_normalizar_rut_local(valor_crudo)
    if limpio in pers_by_id:
        return limpio, pers_by_id[limpio]
    sin_ceros = limpio.lstrip("0")
    for k, fila in pers_by_id.items():
        if k.lstrip("0") == sin_ceros:
            return k, fila
    raise AssertionError(
        f"El RUT ({valor_crudo!r} -> {limpio!r}) no pertenece a la nómina institucional."
    )


def formatear_nif_chile(id_local_normalizado: str) -> str:
    limpio = validar_y_normalizar_rut_local(id_local_normalizado)
    return f"{limpio[:-1]}-{limpio[-1]}"


def normalizar_folio(folio: Optional[str]) -> str:
    """Extrae y normaliza un código de proyecto / folio ANID (ej. 'FONDECYT 9999999' -> '9999999', '999-0002' -> '9990002')."""
    if folio is None or (isinstance(folio, float) and pd.isna(folio)):
        return ""
    s = str(folio).strip().upper()
    if s in CODIGOS_PROYECTO_INVALIDOS or re.sub(r"[^A-Z0-9]", "", s) in CODIGOS_PROYECTO_INVALIDOS:
        return ""
    # Unir folios numéricos escritos con guión (ej. '999-0002' -> '9990002')
    s = re.sub(r"(?<!\d)(\d{3,4})-(\d{3,5})(?!\d)", r"\1\2", s)
    # Buscar código ANID independiente respetando separadores (evita pegar palabras como FONDECYT + folio)
    m_code = re.search(r"(?<![A-Z0-9])([A-Z]{2,5}\d{2,10}[A-Z0-9_]*|\d{7,9})(?![A-Z0-9])", s)
    if m_code:
        res = m_code.group(1)
    else:
        res = re.sub(r"[^A-Z0-9_-]", "", s)
    return "" if (res in CODIGOS_PROYECTO_INVALIDOS or re.sub(r"[^A-Z0-9]", "", res) in CODIGOS_PROYECTO_INVALIDOS) else res


def obtener_agno_inicio_bdh(proy: dict, preferir_fallo: bool = True) -> Tuple[str, str]:
    """
    Obtiene (agno_inicio, agno_concurso) priorizando AGNO_FALLO cuando es un año válido >= AGNO_CONCURSO,
    evitando adelantar un año los concursos abiertos el año previo a su fallo/adjudicación.
    """
    yr_c = re.sub(r"[^0-9]", "", str(proy.get("AGNO_CONCURSO") or ""))
    assert len(yr_c) == 4, f"AGNO_CONCURSO inválido en BDH: {proy.get('AGNO_CONCURSO')!r}"
    if preferir_fallo:
        yr_f = re.sub(r"[^0-9]", "", str(proy.get("AGNO_FALLO") or ""))
        if len(yr_f) == 4 and int(yr_f) >= int(yr_c):
            return yr_f, yr_c
    return yr_c, yr_c


def calcular_fechas_dialnet(
    agno_inicio: str,
    duracion_meses: Optional[str],
    agno_concurso: Optional[str] = None,
) -> Tuple[str, str]:
    """
    Calcula fecha_inicio y fecha_fin en formato estricto dd/mm/yyyy y valida consistencia temporal.
    """
    yr_digits = re.sub(r"[^0-9]", "", str(agno_inicio or ""))
    assert len(yr_digits) == 4, f"Año de inicio/concurso inválido: {agno_inicio!r}"
    yr = int(yr_digits)
    assert 1980 <= yr <= 2035, f"Año fuera de rango esperado: {yr}"
    if agno_concurso is not None and str(agno_concurso).strip():
        yc_digits = re.sub(r"[^0-9]", "", str(agno_concurso))
        if len(yc_digits) == 4:
            assert yr >= int(yc_digits), (
                f"Inconsistencia temporal: año de inicio ({yr}) < año de convocatoria ({yc_digits})"
            )

    fecha_inicio_dt = datetime.date(yr, 1, 1)
    fecha_inicio = fecha_inicio_dt.strftime("%d/%m/%Y")

    fecha_fin = ""
    if duracion_meses is not None and str(duracion_meses).strip() not in ("", "-", "nan", "None"):
        meses = int(float(str(duracion_meses).replace(",", ".").strip()))
        assert meses >= 0, f"Duración en meses negativa: {duracion_meses!r}"
        if meses > 0:
            total_meses = (yr * 12) + meses - 1
            end_yr = total_meses // 12
            end_mo = (total_meses % 12) + 1
            if end_mo == 12:
                fecha_fin_dt = datetime.date(end_yr, 12, 31)
            else:
                fecha_fin_dt = datetime.date(end_yr, end_mo + 1, 1) - datetime.timedelta(days=1)
            assert fecha_fin_dt >= fecha_inicio_dt, (
                f"Inconsistencia temporal: fecha_fin {fecha_fin_dt} < fecha_inicio {fecha_inicio_dt}"
            )
            fecha_fin = fecha_fin_dt.strftime("%d/%m/%Y")

    return fecha_inicio, fecha_fin


def parsear_monto_bdh(monto_str: Optional[str], moneda_str: Optional[str]) -> Tuple[str, str]:
    """Convierte montos BDH (Miles de pesos M$) a CLP con 2 decimales y punto (o conserva EUR/USD)."""
    if monto_str is None or pd.isna(monto_str) or str(monto_str).strip() in ("", "-", "0", "nan", "None"):
        return "", ""
    val = float(str(monto_str).replace(",", ".").strip())
    if val <= 0:
        return "", ""
    mon = norm_texto(moneda_str)
    if "EURO" in mon:
        importe, divisa = f"{val:.2f}", "EUR"
    elif "DOLAR" in mon or "USD" in mon:
        importe, divisa = f"{val:.2f}", "USD"
    else:
        importe, divisa = f"{val * 1000.0:.2f}", "CLP"
    assert REGEX_IMPORTE_DIALNET.match(importe), f"Importe mal formateado: {importe}"
    return importe, divisa


def mapear_tipo_dialnet(programa: Optional[str], instrumento: Optional[str]) -> str:
    """Diccionario determinístico ANID -> financiaciones-tipos.csv (id)."""
    p = norm_texto(programa)
    i = norm_texto(instrumento)
    if (
        "POSTDOCTORADO" in i
        or "BECA" in i
        or "INSTALACION EN LA ACADEMIA" in i
        or "DOCTORADO" in i
        or "MAGISTER" in i
        or p in ("PAI", "PFCHA", "CAPITAL HUMANO")
    ):
        return "RRHH"
    if (
        "FOVI" in i
        or "REDES" in i
        or "MOVILIDAD" in i
        or "ECOS" in i
        or "VINCULACION INTERNACIONAL" in i
        or "INVESTIGACION CONJUNTA" in i
        or p == "PCI"
    ):
        return "MOVILIDAD"
    if "FONDEQUIP" in p or "EQUIPAMIENTO" in i or "INFRAESTRUCTURA" in i or p == "INFORMACION CIENTIFICA":
        return "INFRAESTRUCTURA"
    if p in ("FONDEF", "CORFO", "REGIONAL") or "IDEA" in i or "VIU" in i or "TRANSFERENCIA" in i:
        return "CONTRATO"
    if "SUBVENCION" in i or p == "SUBVENCION":
        return "SUBVENCION"
    return "PROYECTO"


def mapear_ambito_dialnet(programa: Optional[str], instrumento: Optional[str]) -> str:
    """Determina el ámbito geográfico para Dialnet CRIS ('regional', 'internacional' o 'nacional')."""
    p = norm_texto(programa)
    i = norm_texto(instrumento)
    if p == "REGIONAL":
        return "regional"
    if (
        p == "PCI"
        or "INTERNACIONAL" in p
        or "INTERNACIONAL" in i
        or "FOVI" in i
        or "ECOS" in i
        or "BECAS CHILE" in i
        or "EXTRANJERO" in i
        or (("MOVILIDAD" in i or "REDES" in i or "INVESTIGACION CONJUNTA" in i) and "NACIONAL" not in i)
    ):
        return "internacional"
    return "nacional"


def es_institucion_local(institucion_raw: Optional[str], inst_local_norm: str) -> bool:
    """Verifica si la institución configurada figura entre las instituciones principales (soportando listas separadas por ';')."""
    if not institucion_raw:
        return False
    return any(norm_texto(parte) == inst_local_norm for parte in str(institucion_raw).split(";"))


def resolver_entidades_socias(institucion_raw: Optional[str], ent_map: Dict[str, str], inst_local_norm: str) -> List[str]:
    """
    Resuelve una o varias instituciones separadas por ';' en códigos de entidad limpios,
    descartando placeholders ('NO APLICA', 'SOCIEDAD ANONIMA', 'PARTICULAR', etc.) y evitando
    colisiones de truncamiento a 32 caracteres o guiones bajos finales.
    """
    if not institucion_raw:
        return []
    resultado: List[str] = []
    for parte in str(institucion_raw).split(";"):
        norm_inst = norm_texto(parte)
        if not norm_inst or norm_inst == inst_local_norm or norm_inst in INSTITUCIONES_PLACEHOLDER:
            continue
        if norm_inst in ent_map:
            ent_id = ent_map[norm_inst]
        else:
            base = re.sub(r"[^A-Z0-9]+", "_", norm_inst).strip("_")
            if len(base) <= 32:
                ent_id = base
            else:
                sufijo = hashlib.sha256(norm_inst.encode("utf-8")).hexdigest()[:4].upper()
                ent_id = f"{base[:27].rstrip('_')}_{sufijo}"
        assert ent_id and not ent_id.endswith("_") and len(ent_id) <= 32, f"entidad_id malformado: {ent_id!r}"
        if ent_id not in resultado:
            resultado.append(ent_id)
    return resultado


def leer_personas_con_asserts(ruta_csv: str) -> pd.DataFrame:
    """Carga la nómina consolidada de autores preservando strings (sin truncar RUTs)."""
    assert os.path.exists(ruta_csv), f"No se encontró la nómina de personas: {ruta_csv}"
    df = pd.read_csv(ruta_csv, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    for col in ["id", "id_local", "nombre", "ORCID", "OPENALEX", "unidades"]:
        assert col in df.columns, f"Columna obligatoria faltante en nómina de personas: {col}"
    assert len(df) > 0, "La nómina de personas está vacía"
    df["id_local_norm"] = df["id_local"].apply(validar_y_normalizar_rut_local)
    assert df["id_local_norm"].nunique() == len(df), "Existen RUTs (id_local) duplicados en la nómina"
    for val in df["ORCID"]:
        if val.strip():
            assert REGEX_ORCID.match(val.strip()), f"Formato ORCID inválido en nómina: {val!r}"
    return df


def _puntaje_calidad_fila_bdh(row: dict) -> tuple:
    """
    Criterio determinístico de 4 niveles para elegir el registro canónico ante códigos duplicados:
    (1) tiene MONTO_ADJUDICADO > 0, (2) tiene DURACION_MESES > 0, (3) proviene de BDH_HISTORICA.csv, (4) año más reciente.
    """
    monto_str = str(row.get("MONTO_ADJUDICADO") or "").replace(",", ".").strip()
    try:
        tiene_monto = 1 if (monto_str not in ("", "-", "nan", "None") and float(monto_str) > 0) else 0
    except ValueError:
        tiene_monto = 0
    dur_str = str(row.get("DURACION_MESES") or "").replace(",", ".").strip()
    try:
        tiene_dur = 1 if (dur_str not in ("", "-", "nan", "None") and float(dur_str) > 0) else 0
    except ValueError:
        tiene_dur = 0
    es_historica = 1 if row.get("FUENTE_ANID") == "BDH_HISTORICA.csv" else 0
    yr_digits = re.sub(r"[^0-9]", "", str(row.get("AGNO_FALLO") or row.get("AGNO_CONCURSO") or ""))
    agno = int(yr_digits) if len(yr_digits) == 4 else 0
    return (tiene_monto, tiene_dur, es_historica, agno)


def indexar_bdh_canonico(bdh: pd.DataFrame) -> Tuple[Dict[str, dict], Dict[str, dict]]:
    """
    Construye índices canónicos consistentes por CODIGO_PROYECTO y por FOLIO_NORM para que
    la Fase 2 y la Fase 3 resuelvan exactamente el mismo registro ante códigos repetidos en ANID.
    """
    por_codigo: Dict[str, dict] = {}
    puntaje_cod: Dict[str, tuple] = {}

    for rec in bdh.to_dict("records"):
        cod = str(rec.get("CODIGO_PROYECTO") or "").strip()
        cod_upper = cod.upper()
        cod_clean = re.sub(r"[^A-Z0-9]", "", cod_upper)
        if not cod or cod_upper in CODIGOS_PROYECTO_INVALIDOS or cod_clean in CODIGOS_PROYECTO_INVALIDOS:
            continue
        sc = _puntaje_calidad_fila_bdh(rec)
        if cod not in por_codigo or sc > puntaje_cod[cod]:
            por_codigo[cod] = rec
            puntaje_cod[cod] = sc

    por_folio: Dict[str, dict] = {}
    puntaje_fn: Dict[str, tuple] = {}
    for cod, rec in por_codigo.items():
        fn = rec.get("FOLIO_NORM", "")
        if not fn:
            continue
        sc = puntaje_cod[cod]
        if fn not in por_folio or sc > puntaje_fn[fn]:
            por_folio[fn] = rec
            puntaje_fn[fn] = sc

    return por_codigo, por_folio


def cargar_bdh_unificada(ruta_historica: str, ruta_milenio: str) -> pd.DataFrame:
    """Carga y unifica BDH_HISTORICA.csv y BDH_PROYECTOS_MILENIO.csv con validación de columnas."""
    assert os.path.exists(ruta_historica), f"Falta archivo ANID: {ruta_historica}"
    bdh = pd.read_csv(ruta_historica, sep=";", dtype=str, encoding="utf-8-sig", keep_default_na=False)
    bdh["FUENTE_ANID"] = "BDH_HISTORICA.csv"

    cols_req = [
        "CODIGO_PROYECTO", "PROGRAMA", "INSTRUMENTO", "NOMBRE_CONCURSO",
        "AGNO_CONCURSO", "NOMBRE_PROYECTO", "DURACION_MESES",
        "NOMBRE_RESPONSABLE", "INSTITUCION_PRINCIPAL", "MONTO_ADJUDICADO",
    ]
    for c in cols_req:
        assert c in bdh.columns, f"Columna faltante en BDH_HISTORICA.csv: {c}"

    if os.path.exists(ruta_milenio):
        mil = pd.read_csv(ruta_milenio, sep=";", dtype=str, encoding="utf-8-sig", keep_default_na=False)
        if "MONTO_ADJUDICADO (M$)" in mil.columns and "MONTO_ADJUDICADO" not in mil.columns:
            mil["MONTO_ADJUDICADO"] = mil["MONTO_ADJUDICADO (M$)"]
        if "MONEDA" not in mil.columns:
            mil["MONEDA"] = "Miles de pesos (M$)"
        mil["FUENTE_ANID"] = "BDH_PROYECTOS_MILENIO.csv"
        comunes = [c for c in bdh.columns if c in mil.columns]
        df = pd.concat([bdh[comunes], mil[comunes]], ignore_index=True)
    else:
        df = bdh

    df["FOLIO_NORM"] = df["CODIGO_PROYECTO"].apply(normalizar_folio)
    df["INST_NORM"] = df["INSTITUCION_PRINCIPAL"].apply(norm_texto)
    return df


def guardar_json_utf8(ruta: str, objeto: dict) -> str:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    contenido = json.dumps(objeto, ensure_ascii=False, indent=2, sort_keys=True)
    with open(ruta, "w", encoding="utf-8", newline="\n") as f:
        f.write(contenido)
    return sha256_texto(contenido)
