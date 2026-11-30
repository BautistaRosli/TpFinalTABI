# ETL dimensional: empleo IT y exposición a IA

Pipeline en Python para cargar archivos OESM de BLS y una clasificación opcional de exposición a IA en un modelo dimensional MySQL.
Tambien incluye phpmyadmin para ver la base de datos desde una interfaz, se accede desde http://localhost:8081/[http://localhost:8081/] despues de levantar el docker compose.

## Estructura

```text
TpFinalTABI/
  data/input/                  # archivos alternativos; el TP ya incluye los XLSX en la raíz
  sql/01_schema.sql            # base, dimensiones, hechos y vistas
  src/etl.py                   # extracción, transformación y carga
  docker-compose.yml           # MySQL y phpMyAdmin
  app.py                       # Dashboard Streamlit
  Dockerfile.dashboard         # Imagen del dashboard
  requirements.txt
  .env.example
```

## Preparación

1. Dejar los archivos anuales OESM en la raíz del proyecto (como están distribuidos en este TP) o copiarlos dentro de `data/input/`. El ETL detecta nombres como `all_data_M_2025.xlsx` y `state_M2017_dl.xlsx`.
2. Crear un entorno virtual e instalar dependencias:

```powershell
cd TpFinalTABI
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

3. Levantar MySQL y phpMyAdmin:

```powershell
docker compose up -d
docker compose ps
```

MySQL queda publicado solo en `127.0.0.1:3307` y phpMyAdmin en [http://localhost:8081](http://localhost:8081). Las credenciales se leen desde `.env`.

Para levantar también la interfaz:

```powershell
docker compose up -d --build dashboard
```

El dashboard queda disponible en [http://localhost:8501](http://localhost:8501). Incluye filtros por año, grupo ocupacional, ocupación y exposición a IA, además de evolución del empleo, salarios, dispersión IA-empleo y detalle tabular.

4. Activar el entorno virtual e instalar dependencias si todavía no se hizo:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

5. Crear o verificar el esquema desde Python y ejecutar el ETL:

```powershell
python src/etl.py --init-db
python src/etl.py
```

El `.py` se conecta al MySQL publicado por Docker mediante `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER` y `MYSQL_PASSWORD` del archivo `.env`.

También se puede indicar otra carpeta o un rango de años:

```powershell
python src/etl.py --input-dir C:\datos\oesm --years 2017-2025
```

El proceso es idempotente: vuelve a cargar las mismas claves naturales mediante `INSERT ... ON DUPLICATE KEY UPDATE`.

## Clasificación IA

El ETL usa prioritariamente el archivo real `ai-exposure-categories.xlsx`, incluido en la raíz del TP. Lee la hoja `AI Exposure Categories`, cuyo encabezado está en la segunda fila, y relaciona `2025 National Employment Matrix code` con `Relative AI exposure`.

También admite un archivo alternativo `data/input/ia_exposure.csv` con estas columnas:

```csv
OCC_CODE,AI_SCORE,AI_LEVEL,AI_RELATION,AI_SOURCE
15-1252,0.90,Alta,Directa,fuente del grupo
```

Si el archivo no existe, el ETL genera una clasificación inicial reproducible por reglas sobre el título de la ocupación. Esa clasificación debe documentarse y validarse para la entrega final.

## Grano de la tabla de hechos

Una fila de `fact_empleo_salarial` representa una ocupación, año, geografía y fuente. Se cargan datos nacionales y de todas las industrias cuando el OESM contiene `AREA=99` y `NAICS=000000`.

## Tablas principales

- `dim_tiempo`
- `dim_ocupacion`
- `dim_clasificacion_ia`
- `dim_geografia`
- `dim_fuente`
- `fact_empleo_salarial`

No se utiliza `Bridge_Ocupacion_IA`: la clasificación IA es una relación 1 a 1 con la ocupación y se guarda mediante `clasificacion_ia_key` en `dim_ocupacion`.

## Nota sobre 2017

El archivo disponible de 2017 (`state_M2017_dl.xlsx`) contiene datos por estado y no una fila nacional. El ETL agrega el empleo por ocupación y calcula salarios medios ponderados por empleo estatal. Los salarios agregados de 2017 deben presentarse como una estimación; para salarios nacionales exactos se debe reemplazar el archivo por la publicación nacional OESM 2017.
