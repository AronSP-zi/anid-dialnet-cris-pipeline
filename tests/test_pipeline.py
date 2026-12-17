#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pruebas unitarias e integración automatizadas para blindar el pipeline Dialnet CRIS."""

import os
import sys
import tempfile
import unittest

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import importlib
extraccion = importlib.import_module("01_extraccion_apis")
cruce = importlib.import_module("02_cruce_y_auditoria")
generador = importlib.import_module("03_generar_dialnet_cris")
consolidado = importlib.import_module("04_generar_consolidado_visual")
from utils import (
    calcular_fechas_dialnet,
    es_institucion_local,
    formatear_nif_chile,
    indexar_bdh_canonico,
    mapear_ambito_dialnet,
    mapear_tipo_dialnet,
    normalizar_folio,
    norm_texto,
    obtener_agno_inicio_bdh,
    parsear_monto_bdh,
    resolver_entidades_socias,
    resolver_rut_en_nomina,
    validar_y_normalizar_rut_local,
)


class TestPipelineDialnetCRIS(unittest.TestCase):
    def test_rut_preserva_ceros_resuelve_nomina_y_rechaza_flotantes(self):
        self.assertEqual(validar_y_normalizar_rut_local("111111111"), "111111111")
        self.assertEqual(validar_y_normalizar_rut_local("0111111111"), "0111111111")
        self.assertEqual(formatear_nif_chile("111111111"), "11111111-1")
        self.assertEqual(validar_y_normalizar_rut_local("12345678-5"), "123456785")
        self.assertEqual(formatear_nif_chile("123456785"), "12345678-5")
        self.assertEqual(validar_y_normalizar_rut_local("10000030-k"), "10000030K")
        nomina = {"111111111": {"nombre": "Apellido, Nombre Ejemplo"}}
        rut_canon, fila = resolver_rut_en_nomina("0111111111", nomina)
        self.assertEqual(rut_canon, "111111111")
        self.assertEqual(fila["nombre"], "Apellido, Nombre Ejemplo")
        with self.assertRaises(AssertionError):
            resolver_rut_en_nomina("123456785", nomina)
        with self.assertRaises(AssertionError):
            validar_y_normalizar_rut_local("111111111.0")
        with self.assertRaises(AssertionError):
            validar_y_normalizar_rut_local("12345")

    def test_normalizacion_folios_anid(self):
        self.assertEqual(normalizar_folio("FONDECYT 9999999"), "9999999")
        self.assertEqual(normalizar_folio("ANID / FOVI990001"), "FOVI990001")
        self.assertEqual(normalizar_folio("9990001"), "9990001")
        self.assertEqual(normalizar_folio("Fondecyt Iniciación 999-0002"), "9990002")
        self.assertEqual(normalizar_folio("SININFORMACION"), "")
        self.assertEqual(normalizar_folio("NO APLICA"), "")

    def test_consistencia_fechas_dialnet_y_agno_fallo(self):
        yr_ini, yr_conc = obtener_agno_inicio_bdh({"AGNO_CONCURSO": "2023", "AGNO_FALLO": "2024"}, preferir_fallo=True)
        self.assertEqual(yr_ini, "2024")
        self.assertEqual(yr_conc, "2023")
        ini, fin = calcular_fechas_dialnet("2025", "36", agno_concurso="2024")
        self.assertEqual(ini, "01/01/2025")
        self.assertEqual(fin, "31/12/2027")
        ini_cero, fin_cero = calcular_fechas_dialnet("2025", "0")
        self.assertEqual(ini_cero, "01/01/2025")
        self.assertEqual(fin_cero, "")
        with self.assertRaises(AssertionError):
            calcular_fechas_dialnet("2023", "12", agno_concurso="2024")
        with self.assertRaises(AssertionError):
            calcular_fechas_dialnet("2025", "-12")
        with self.assertRaises(AssertionError):
            calcular_fechas_dialnet("99", "12")

    def test_parseo_monto_miles_de_pesos(self):
        imp, div = parsear_monto_bdh("5000", "Miles de pesos (M$)")
        self.assertEqual(imp, "5000000.00")
        self.assertEqual(div, "CLP")
        imp_eu, div_eu = parsear_monto_bdh("50000", "EUROS")
        self.assertEqual(imp_eu, "50000.00")
        self.assertEqual(div_eu, "EUR")
        self.assertEqual(parsear_monto_bdh("0", "Miles de pesos (M$)"), ("", ""))

    def test_diccionario_equivalencias_anid_subvencion_y_ambito(self):
        self.assertEqual(mapear_tipo_dialnet("FONDECYT", "REGULAR"), "PROYECTO")
        self.assertEqual(mapear_tipo_dialnet("FONDECYT", "POSTDOCTORADO"), "RRHH")
        self.assertEqual(mapear_tipo_dialnet("PAI", "SUBVENCION A LA INSTALACION EN LA ACADEMIA"), "RRHH")
        self.assertEqual(mapear_tipo_dialnet("OTRO", "SUBVENCION COMPLEMENTARIA"), "SUBVENCION")
        self.assertEqual(mapear_tipo_dialnet("PCI", "FOMENTO VINCULACION INTERNACIONAL - FOVI"), "MOVILIDAD")
        self.assertEqual(mapear_tipo_dialnet("FONDEF", "IDEA - I+D"), "CONTRATO")
        self.assertEqual(mapear_tipo_dialnet("FONDEQUIP", "EQUIPAMIENTO MEDIANO"), "INFRAESTRUCTURA")
        self.assertEqual(mapear_ambito_dialnet("PCI", "FOVI"), "internacional")
        self.assertEqual(mapear_ambito_dialnet("OTRO", "REDES DE INVESTIGACION"), "internacional")
        self.assertEqual(mapear_ambito_dialnet("REGIONAL", "TRANSFERENCIA"), "regional")
        self.assertEqual(mapear_ambito_dialnet("FONDECYT", "REGULAR"), "nacional")

    def test_alerta_si_cambia_esquema_api(self):
        with self.assertRaises(extraccion.ErrorEsquemaAPI):
            extraccion.validar_esquema_orcid_fundings({"unexpected": []}, "0000-0000-0000-0000")
        with self.assertRaises(extraccion.ErrorEsquemaAPI):
            extraccion.validar_esquema_openalex_works({"error": "schema_changed"}, "A123")

    def test_openalex_exige_ror_institucional_verificado_y_por_autor(self):
        cfg = {
            "institucion": {
                "ror_id": "https://ror.org/XXXXXXXXX",
                "openalex_id": "https://openalex.org/IXXXXXXXXXX",
            },
            "reglas_carga": {"exigir_ror_institucional_en_autor_openalex": True},
        }
        payload_coautor_local_pero_autor_externo = {
            "results": [{
                "id": "https://openalex.org/W1",
                "doi": "https://doi.org/10.1000/test",
                "authorships": [
                    {
                        "author": {"id": "https://openalex.org/A111", "orcid": "https://orcid.org/0000-0000-0000-0001"},
                        "institutions": [{"ror": "https://ror.org/OTRO", "id": "https://openalex.org/I999"}],
                    },
                    {
                        "author": {"id": "https://openalex.org/A222", "orcid": "https://orcid.org/0000-0000-0000-0002"},
                        "institutions": [{"ror": "https://ror.org/XXXXXXXXX", "id": "https://openalex.org/IXXXXXXXXXX"}],
                    },
                ],
                "awards": [{"funder_award_id": "9999999", "funder_display_name": "ANID"}],
            }]
        }
        self.assertEqual(
            cruce.extraer_folios_desde_openalex(payload_coautor_local_pero_autor_externo, cfg, openalex_id="A111"),
            [],
        )
        res_ok = cruce.extraer_folios_desde_openalex(payload_coautor_local_pero_autor_externo, cfg, openalex_id="A222")
        self.assertEqual(len(res_ok), 1)
        self.assertEqual(res_ok[0]["folio_norm"], "9999999")

    def test_deteccion_obra_retractada_openalex(self):
        cfg = {
            "institucion": {
                "ror_id": "https://ror.org/XXXXXXXXX",
                "openalex_id": "https://openalex.org/IXXXXXXXXXX",
            }
        }
        payload_retractado = {
            "results": [{
                "id": "https://openalex.org/W999",
                "doi": "https://doi.org/10.1000/retracted",
                "title": "Ejemplo obra retractada",
                "publication_year": 2022,
                "is_retracted": True,
                "authorships": [{"institutions": [{"ror": "https://ror.org/XXXXXXXXX", "id": "https://openalex.org/IXXXXXXXXXX"}]}],
                "awards": [{"funder_award_id": "9999999", "funder_display_name": "ANID"}],
            }]
        }
        res = cruce.extraer_folios_desde_openalex(payload_retractado, cfg)
        self.assertEqual(len(res), 1)
        self.assertTrue(res[0]["is_retracted"])

    def test_orcid_tolera_campos_null_y_multiples_summaries(self):
        payload_nulls = {
            "fundings": {
                "group": [{
                    "external-ids": None,
                    "funding-summary": [
                        {"title": None, "organization": None, "external-ids": None},
                        {
                            "title": {"title": {"value": "Proyecto"}},
                            "organization": {"name": "ANID"},
                            "external-ids": {"external-id": [{"external-id-value": "FONDECYT 9999999"}]},
                        },
                    ],
                }]
            }
        }
        res = cruce.extraer_folios_desde_orcid(payload_nulls)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["folio_norm"], "9999999")

    def test_rol_ip_tolera_omision_materno_y_rechaza_distinto_nombre(self):
        self.assertTrue(cruce.es_ip_por_nombre("Pérez Soto, Juan Carlos", "JUAN PEREZ"))
        self.assertTrue(cruce.es_ip_por_nombre("Muñoz Díaz, Álvaro Andrés", "ALVARO MUNOZ"))
        self.assertFalse(cruce.es_ip_por_nombre("González Rojas, Pedro", "DIEGO GONZALEZ ROJAS"))
        self.assertFalse(cruce.es_ip_por_nombre("Apellido, Nombre Ejemplo", "OTRO AUTOR EXTERNO"))

    def test_exclusiones_auditadas_y_colision_temporal_extranjera(self):
        cfg = {
            "reglas_carga": {
                "max_brecha_agnos_agencia_extranjera": 20,
                "exclusiones_auditadas": [
                    {
                        "codigo_proyecto_anid": "2000-999",
                        "orcid": "0000-0000-0000-0001",
                        "motivo": "Colisión de folio corto",
                    },
                    {
                        "codigo_proyecto_anid": "9990001",
                        "openalex_id": "A0001",
                        "motivo": "Colisión agencia extranjera",
                    },
                ],
            }
        }
        excluido, motivo = cruce.es_exclusion_auditada("2000-999", "0000-0000-0000-0001", cfg)
        self.assertTrue(excluido)
        self.assertEqual(motivo, "Colisión de folio corto")
        excluido_oa, _ = cruce.es_exclusion_auditada("9990001", "", cfg, openalex_id="A0001")
        self.assertTrue(excluido_oa)
        excluido_otro, _ = cruce.es_exclusion_auditada("2000-999", "0000-0000-0000-0002", cfg)
        self.assertFalse(excluido_otro)

        col_ext, _ = cruce.es_colision_temporal_agencia_extranjera(
            "1992", "2026", "Office of Experimental Program to Stimulate Competitive Research", cfg
        )
        self.assertTrue(col_ext)
        col_nac, _ = cruce.es_colision_temporal_agencia_extranjera(
            "2009", "2026", "Agencia Nacional de Investigación y Desarrollo", cfg
        )
        self.assertFalse(col_nac)

    def test_indexar_bdh_canonico_prioriza_monto_milenio_e_ignora_placeholders(self):
        df = pd.DataFrame([
            {
                "CODIGO_PROYECTO": "NCS9999_001",
                "FOLIO_NORM": "NCS9999_001",
                "MONTO_ADJUDICADO": "1500,50",
                "DURACION_MESES": "36",
                "AGNO_CONCURSO": "2022",
                "FUENTE_ANID": "BDH_HISTORICA.csv",
            },
            {
                "CODIGO_PROYECTO": "NCS9999_001",
                "FOLIO_NORM": "NCS9999_001",
                "MONTO_ADJUDICADO": "",
                "DURACION_MESES": "",
                "AGNO_CONCURSO": "2022",
                "FUENTE_ANID": "BDH_PROYECTOS_MILENIO.csv",
            },
            {
                "CODIGO_PROYECTO": "-",
                "FOLIO_NORM": "",
                "MONTO_ADJUDICADO": "1000",
                "DURACION_MESES": "12",
                "AGNO_CONCURSO": "2005",
                "FUENTE_ANID": "BDH_HISTORICA.csv",
            },
        ])
        por_cod, por_fn = indexar_bdh_canonico(df)
        self.assertNotIn("-", por_cod)
        self.assertEqual(por_cod["NCS9999_001"]["MONTO_ADJUDICADO"], "1500,50")
        self.assertEqual(por_fn["NCS9999_001"]["FUENTE_ANID"], "BDH_HISTORICA.csv")

    def test_resolver_entidades_socias_y_es_institucion_local_con_punto_y_coma(self):
        ent_map = {
            norm_texto("PONTIFICIA UNIVERSIDAD CATOLICA DE CHILE"): "PUC_CHILE",
            norm_texto("PONTIFICIA UNIVERSIDAD CATOLICA DE VALPARAISO"): "PUCV",
            norm_texto("UNIVERSIDAD DE CHILE"): "UCHILE",
        }
        inst_local = norm_texto("UNIVERSIDAD DE EJEMPLO")
        self.assertTrue(es_institucion_local("UNIVERSIDAD DE EJEMPLO; UNIVERSIDAD DE CHILE", inst_local))
        self.assertFalse(es_institucion_local("UNIVERSIDAD DE CHILE", inst_local))
        self.assertEqual(resolver_entidades_socias("PONTIFICIA UNIVERSIDAD CATOLICA DE CHILE", ent_map, inst_local), ["PUC_CHILE"])
        self.assertEqual(resolver_entidades_socias("PONTIFICIA UNIVERSIDAD CATOLICA DE VALPARAISO", ent_map, inst_local), ["PUCV"])
        self.assertEqual(
            resolver_entidades_socias("UNIVERSIDAD DE EJEMPLO; UNIVERSIDAD DE CHILE", ent_map, inst_local),
            ["UCHILE"],
        )
        self.assertEqual(resolver_entidades_socias("NO APLICA", ent_map, inst_local), [])
        self.assertEqual(resolver_entidades_socias("PARTICULAR", ent_map, inst_local), [])

    def test_preservacion_aprobaciones_manuales_nivel3_con_bom_excel(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "discrepancias.csv")
            # Simular guardado desde Excel en Windows con BOM UTF-8 (utf-8-sig)
            pd.DataFrame([
                {
                    "nivel_certeza": "NIVEL_3_REVISION_HUMANA",
                    "codigo_proyecto_anid": "9999999",
                    "APROBADO": "SI",
                    "id_local_sugerido": "111111111",
                    "nombre_nomina_sugerido": "Apellido, Nombre Ejemplo",
                    "rol_aprobado": "INV",
                    "observacion_auditor": "Validado con resolución interna",
                }
            ]).to_csv(ruta, index=False, encoding="utf-8-sig")

            nuevos = [
                {
                    "nivel_certeza": "NIVEL_3_REVISION_HUMANA",
                    "estado_validacion": "PENDIENTE_REVISION_HUMANA",
                    "APROBADO": "PENDIENTE",
                    "codigo_proyecto_anid": "9999999",
                    "id_local_sugerido": "",
                    "nombre_nomina_sugerido": "",
                    "rol_aprobado": "IP",
                    "observacion_auditor": "",
                }
            ]
            res = cruce.fusionar_decisiones_previas_nivel3(nuevos, ruta)
            self.assertEqual(res[0]["APROBADO"], "SI")
            self.assertEqual(res[0]["estado_validacion"], "APROBADO_REVISION_HUMANA")
            self.assertEqual(res[0]["id_local_sugerido"], "111111111")
            self.assertEqual(res[0]["rol_aprobado"], "INV")
            self.assertEqual(res[0]["observacion_auditor"], "Validado con resolución interna")

    def test_validar_paquete_dialnet_con_asserts_y_diccionario_entidades(self):
        with tempfile.TemporaryDirectory() as tmp:
            personas_df = pd.DataFrame([
                {"id": "1001", "id_local_norm": "111111111", "unidades": "fac_ciencias | u_ejemplo"}
            ])
            generador.escribir_csv_dialnet(
                os.path.join(tmp, "financiaciones-tipos.csv"),
                generador.ESQUEMAS_DIALNET["financiaciones-tipos.csv"],
                generador.TIPOS_OFICIALES,
            )
            generador.escribir_csv_dialnet(
                os.path.join(tmp, "financiaciones.csv"),
                generador.ESQUEMAS_DIALNET["financiaciones.csv"],
                [{
                    "id": "9999999", "colaborativo": "S", "colaborativo_rol": "participante",
                    "nombre": "Proyecto Demo", "ref": "9999999", "tipo_id": "PROYECTO",
                    "convocante_entidad_id": "ANID", "fecha_inicio": "01/01/2025",
                    "fecha_fin": "31/12/2027", "regimen": "competitivo", "importe": "5000000.00",
                    "importe_visible": "N", "importe_divisa": "CLP", "ambito": "nacional", "caracter": "publico",
                }],
            )
            generador.escribir_csv_dialnet(
                os.path.join(tmp, "financiaciones_personas.csv"),
                generador.ESQUEMAS_DIALNET["financiaciones_personas.csv"],
                [{"financiacion_id": "9999999", "persona_id": "0111111111", "nif": "11111111-1", "rol": "IP", "fecha_inicio": "01/01/2025", "fecha_fin": "31/12/2027"}],
            )
            generador.escribir_csv_dialnet(
                os.path.join(tmp, "financiaciones_entidadesfinanciadoras.csv"),
                generador.ESQUEMAS_DIALNET["financiaciones_entidadesfinanciadoras.csv"],
                [{"financiacion_id": "9999999", "entidad_id": "ANID", "orden": "1"}],
            )
            generador.escribir_csv_dialnet(
                os.path.join(tmp, "financiaciones_entidadessocias.csv"),
                generador.ESQUEMAS_DIALNET["financiaciones_entidadessocias.csv"],
                [{"financiacion_id": "9999999", "entidad_id": "PUC_CHILE", "rol": "coordinador", "importe": "5000000.00", "importe_visible": "N", "importe_divisa": "CLP"}],
            )
            generador.escribir_csv_dialnet(os.path.join(tmp, "financiaciones_clasificaciones.csv"), generador.ESQUEMAS_DIALNET["financiaciones_clasificaciones.csv"], [])
            generador.escribir_csv_dialnet(
                os.path.join(tmp, "financiaciones_unidades.csv"),
                generador.ESQUEMAS_DIALNET["financiaciones_unidades.csv"],
                [{"financiacion_id": "9999999", "unidad_id": "u_ejemplo"}],
            )
            generador.escribir_csv_dialnet(os.path.join(tmp, "financiaciones_grupos.csv"), generador.ESQUEMAS_DIALNET["financiaciones_grupos.csv"], [])

            conteos = generador.validar_paquete_dialnet_con_asserts(
                tmp, personas_df, entidades_validas={"ANID", "PUC_CHILE"}
            )
            self.assertEqual(conteos["financiaciones.csv"], 1)

            # Verificar que rechaza entidad socia no presente en diccionario_entidades.csv
            with self.assertRaises(AssertionError):
                generador.validar_paquete_dialnet_con_asserts(
                    tmp, personas_df, entidades_validas={"ANID"}
                )

    def test_generacion_consolidado_visual_xlsx(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_csv = os.path.join(tmp, "csvs")
            os.makedirs(out_csv, exist_ok=True)
            with open(os.path.join(out_csv, "financiaciones.csv"), "w", encoding="utf-8") as f:
                f.write("id,nombre,importe\n9999999,Proyecto Demo,5000000.00\n")
            with open(os.path.join(out_csv, "financiaciones_personas.csv"), "w", encoding="utf-8") as f:
                f.write("financiacion_id,persona_id,rol\n9999999,111111111,IP\n")
            cfg = {
                "institucion": {
                    "nombre_oficial": "Universidad de Ejemplo",
                    "ror_id": "https://ror.org/XXXXXXXXX",
                    "openalex_code": "IXXXXXXXXXX",
                },
                "rutas": {
                    "salida_dialnet_dir": out_csv,
                    "auditoria_xlsx": os.path.join(tmp, "no_existe.xlsx"),
                    "consolidado_visual_xlsx": os.path.join(tmp, "consolidado.xlsx"),
                },
                "reglas_carga": {"exclusiones_auditadas": []},
            }
            ruta = consolidado.generar_consolidado_visual(cfg)
            self.assertTrue(os.path.exists(ruta))
            import openpyxl
            wb = openpyxl.load_workbook(ruta)
            self.assertIn("0_Resumen_y_Pasos", wb.sheetnames)
            self.assertIn("1_Financiaciones", wb.sheetnames)
            self.assertIn("10_Alertas_Retracciones", wb.sheetnames)
            self.assertEqual(wb["2_Personas_Proyectos"]["B3"].value, "111111111")


if __name__ == "__main__":
    unittest.main(verbosity=2)
