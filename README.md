# ETL dimensional: empleo IT y exposición a IA

Pipeline en Python para cargar archivos OESM de BLS y una clasificación opcional de exposición a IA en un modelo dimensional MySQL.
Tambien incluye phpmyadmin para ver la base de datos desde una interfaz, se accede desde http://localhost:8081/[http://localhost:8081/] despues de levantar el docker compose.

## Estructura

```text
TpFinalTABI/
  data/input/                  # archivos alternativos; el TP ya incluye los XLSX en la raíz
  data/input/FRED/             # serie de ingresos de software (FRED, versionada con Git LFS)
  sql/01_schema.sql            # base, dimensiones, hechos y vistas
  src/etl.py                   # extracción, transformación y carga
  docker-compose.yml           # MySQL y phpMyAdmin
  app.py                       # Dashboard Streamlit
  Dockerfile.dashboard         # Imagen del dashboard
  requirements.txt
  .env.example
```

## Preparación

1. **Instalar Git LFS y descargar los CSV reales (obligatorio).** Los archivos `results{año}.csv` y los CSV de `data/input/FRED/` están versionados con Git LFS (ver `.gitattributes`). Si no se descargan con LFS, Git deja punteros de texto en lugar de los datos y el ETL/dashboard fallan.

   Instalación de Git LFS:
   - **Windows:** `winget install --id GitHub.GitLFS -e` (o descargarlo desde [git-lfs.com](https://git-lfs.com)).
   - **macOS:** `brew install git-lfs`.
   - **Debian/Ubuntu:** `sudo apt install git-lfs`.

   Inicializar LFS una sola vez por usuario y descargar los objetos:

   ```bash
   git lfs install
   git lfs fetch
   git lfs pull
   ```

   `git lfs fetch` descarga los objetos LFS y `git lfs pull` además reemplaza los punteros del working tree por el contenido real. Si ya clonaste el repositorio sin LFS, ejecutá igualmente los tres comandos.

   Verificar que los CSV tengan su tamaño real (decenas o cientos de MB), no unos pocos bytes con texto `version https://git-lfs.github.com/spec/v1`:

   ```bash
   git lfs ls-files
   git lfs status
   ```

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

El dashboard queda disponible en [http://localhost:8501](http://localhost:8501). Incluye filtros por año, grupo ocupacional, ocupación y exposición a IA, además de evolución del empleo, salarios, ingresos brutos de software (FRED), comparación de dos velocidades y detalle tabular.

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

Después de cambiar reglas de extracción, se puede reconstruir todo el modelo con:

```powershell
python src/etl.py --full-refresh
```

El `.py` se conecta al MySQL publicado por Docker mediante `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER` y `MYSQL_PASSWORD` del archivo `.env`.

También se puede indicar otra carpeta o un rango de años:

```powershell
python src/etl.py --input-dir C:\datos\oesm --years 2017-2025
```

El proceso es idempotente: vuelve a cargar las mismas claves naturales mediante `INSERT ... ON DUPLICATE KEY UPDATE`.

El filtro de ocupaciones BLS toma las filas detalladas del grupo SOC 15 (*Computer and Mathematical Occupations*) y la ocupación SOC `43-9021` (*Data Entry Keyers*), que se mantiene en el grupo independiente `Data Entry`. También se excluyen las filas jerárquicas `major`, `minor` y `broad`, porque sus valores ya contienen la suma de ocupaciones detalladas y producirían doble conteo.

Esta regla reemplaza las listas SOC anuales y deja fuera las ocupaciones de otros sectores, por ejemplo `11-3021` (gerencia de sistemas), `17-2061` (ingeniería de hardware), `43-9011` (operadores de computadora), `49-2011` (reparación de equipos) y `51-9161` (operadores CNC). El código escrito como `15-ค199` se interpreta como `15-1199`, que es el código SOC válido para `Computer Occupations, All Other`.

Los archivos de Stack Overflow (`results{año}.csv`) se cargan completos: todas las filas de encuestados entran al hecho `fact_so_respuesta`, sin filtrar por rol ni por industria. Así se conserva la muestra completa para comparar roles IT con otros perfiles y con la población encuestada.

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

- `dim_tiempo` (incluye `fase_mercado` y `hito_macro` para anotar el contexto macroeconómico)
- `dim_ocupacion` (incluye grupo SOC, versión SOC y banderas de ocupación IT)
- `dim_clasificacion_ia`
- `dim_geografia` (incluye `region` para agrupar países)
- `dim_fuente` (distingue fuente `Oficial` de `Encuesta`)
- `fact_empleo_salarial` (BLS; empleo, percentiles salariales y marca de estimación 2017)

No se utiliza `Bridge_Ocupacion_IA`: la clasificación IA es una relación 1 a 1 con la ocupación y se guarda mediante `clasificacion_ia_key` en `dim_ocupacion`.

### Modelo para Stack Overflow (`results{año}.csv`)

El hecho de encuesta se mantiene separado del empleo formal:

- `dim_educacion`: nivel educativo normalizado, orden, si es grado completo y si es posgrado.
- `dim_experiencia`: rango de años de experiencia y nivel de seniority (Junior, Semi-senior, Senior, Staff/Lead, Principal, Experto).
- `dim_especialidad`: especialización técnica (Frontend, Backend, Full-stack, Datos e IA, DevOps/SRE, Ciberseguridad, etc.).
- `dim_rol_so`: rol detallado normalizado entre ediciones, con banderas de rol técnico y de gestión.
- `dim_industria`: industria declarada y macro-sector (Tecnología, Finanzas, Salud, Educación, etc.).
- `dim_tecnologia`: lenguaje, base de datos y plataforma principal declarada por el encuestado.
- `fact_so_respuesta`: un registro por encuestado y edición, con salario en USD, banda de empresa, modalidad de trabajo, tipo de empleo y uso/sentimiento/amenaza percibida de IA.

Vistas de análisis:

- `vw_so_respuestas`: encuesta enriquecida con todas las dimensiones.
- `vw_so_cobertura_anual`: cobertura, salarios válidos y porcentaje de uso de IA por año.
- `vw_so_mediana_rol_anio`: conteo, salario medio, mediano, P25 y P75 por rol y año.
- `vw_evolucion_empleo_it`: serie BLS con contexto macro y percentiles salariales.

### Reglas de normalización de Stack Overflow

- Los layouts de columnas se declaran explícitamente por año; no se asume que los esquemas sean iguales. En 2025, por ejemplo, `YearsCodePro` no existe y se usa `WorkExp` como aproximación de experiencia profesional.
- `ConvertedCompYearly` se toma como salario anual en USD. Se conserva el valor bruto y se genera `salario_usd_anual_limpio`; se marcan como outlier los valores fuera de `[1.000, 1.000.000]` USD y se excluyen de las medianas de las vistas.
- El seniority se deriva de los años de experiencia: `0-1`, `2-4`, `5-9`, `10-14`, `15-19` y `20+`.
- La educación se homologa a categorías comparables (secundario, universitario incompleto, grado, máster, posgrado/doctorado, otro).
- `DevType` se normaliza a roles estables y a una especialización para permitir comparaciones entre 2023, 2024 y 2025.
- El uso de IA se deriva de `AISelect`; el sentimiento de `AISent`; la amenaza percibida de `AIThreat` ( disponible desde 2024).
- Los conteos de encuestados nunca se suman con `empleo_total` del BLS: son poblaciones y unidades de medida distintas.
- En este repositorio están disponibles `results2017.csv` a `results2025.csv`. En 2017-2018 el salario nativo no se convierte a USD porque requeriría una tabla de tipos de cambio; por eso la serie salarial de Stack Overflow comienza en 2019. Las preguntas de uso de IA se relevan desde 2023.

### Comandos útiles

```powershell
python src/etl.py --full-refresh          # reconstruye todo el modelo
python src/etl.py --skip-so               # solo BLS
python src/etl.py --skip-oesm             # solo Stack Overflow
python src/etl.py --years 2023-2025       # limita ambas fuentes
```

## Dashboard comparativo por fuente

`app.py` consulta las vistas `vw_evolucion_empleo_it` (BLS) y `vw_so_respuestas` (Stack Overflow) con `@st.cache_data`. Cada visualización actual tiene su par por fuente:

- Empleo IT por año (BLS) y encuestados IT por año (Stack Overflow).
- Salario mediano por año (BLS) y salario mediano declarado (Stack Overflow).
- Por grupo ocupacional: empleo y salario BLS junto a encuestados y salario SO.
- Ingresos brutos del sector de software (FRED, serie `AIES5112RCT00US`) con su variación interanual superpuesta.
- Comparación de la variación interanual del empleo IT (BLS) y de los ingresos de software (FRED): dos velocidades del sector.
- Detalle del último año: ocupaciones BLS y roles SO.

Reglas de la comparación:

- El filtro de año se aplica a ambas fuentes. El filtro de grupo ocupacional se aplica al BLS y se homologa en SO a partir de la especialidad declarada (`Frontend`, `Backend`, `Datos e IA`, `DevOps / SRE`, etc.).
- Los filtros de exposición a IA y de ocupación son específicos del BLS: Stack Overflow no mide exposición ocupacional ni usa los mismos códigos SOC.
- Los gráficos SO muestran únicamente perfiles homologados a los grupos IT seleccionados. El hecho `fact_so_respuesta` conserva todas las filas de la encuesta, pero los perfiles sin equivalente IT no se mezclan con las cifras del BLS.
- Nunca se suman encuestados con empleo formal. Los encuestados son respuestas únicas; el empleo BLS son puestos de trabajo.
- El salario SO usa empleados tiempo completo con `salario_usd_anual_limpio` no nulo y outliers excluidos. La serie salarial comienza en 2019.
- El gráfico de «dos velocidades» usa la serie completa de empleo IT (sin los filtros del sidebar) para comparar el ritmo general del sector con los ingresos de software de FRED.
- Las líneas verticales marcan 2020 (pandemia) y 2023 (IA generativa). El salario BLS de 2017 se señala como estimación.

## Nota sobre 2017

El archivo disponible de 2017 (`state_M2017_dl.xlsx`) contiene datos por estado y no una fila nacional. El ETL agrega el empleo por ocupación y calcula salarios medios ponderados por empleo estatal. Los salarios agregados de 2017 deben presentarse como una estimación; para salarios nacionales exactos se debe reemplazar el archivo por la publicación nacional OESM 2017.

