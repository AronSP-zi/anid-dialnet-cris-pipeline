Coloca en esta carpeta los 3 archivos locales de entrada (respetando los nombres configurados en config.yaml):
1. personas_con_identificadores.csv
2. BDH_HISTORICA.csv
3. BDH_PROYECTOS_MILENIO.csv

Nota: Todos los archivos de datos colocados en `01_inputs/` están excluidos de Git mediante `.gitignore` para proteger datos personales (RUT/NIF). El pipeline trabaja exclusivamente sobre estas fuentes primarias y snapshots congelados de APIs en `02_cache_apis/`.
