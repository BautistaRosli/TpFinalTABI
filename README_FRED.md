# Modelo dimensional de ofertas IT con contexto FRED/MCP

El modelo se diseñó para analizar, por fecha, sector y geografía:

- cantidad de ofertas de empleo IT;
- evolución de salario mínimo, máximo, mediano y promedio;
- familia de ocupación y seniority;
- contexto laboral/económico proveniente de FRED mediante el MCP de St. Louis.

## Alcance de los datos

FRED es un repositorio de series económicas y laborales; no es un portal de
vacantes. Por eso `fact_indicador_fred` guarda las series que entrega el MCP
(empleo, salario, vacantes u otros indicadores), mientras que
`fact_oferta_it` queda preparado para una fuente de publicaciones de empleo
(un agregador, CSV institucional o la capa de vacantes del TP). La columna
`ofertas_publicadas` nunca debe llenarse con empleo total de BLS/FRED.

El endpoint usado es `https://mcp.stlouisfed.org`. El MCP evita exigir una API
key de FRED al pipeline: un cliente compatible busca la serie y devuelve sus
observaciones. El archivo `src/fred_mcp.py` normaliza esa salida a un JSON que
puede consumir el cargador.

## Grano

`fact_oferta_it`: una fila por fecha, sector, geografía, ocupación y fuente.
La métrica principal es `ofertas_publicadas`; los salarios tienen la misma
granularidad y conservan moneda/período.

`fact_indicador_fred`: una fila por fecha, serie FRED, sector/geografía
opcional e indicador. Se conserva `identificador_serie` en `dim_fuente` para
trazabilidad y para poder actualizar sin duplicar datos.

## Dimensiones y consultas

Las dimensiones son `dim_tiempo`, `dim_sector`, `dim_geografia`,
`dim_ocupacion_it` y `dim_fuente`. Las vistas de consumo son:

- `vw_evolucion_ofertas_it`: evolución de cantidad de ofertas y salarios;
- `vw_contexto_fred_it`: indicadores recuperados vía MCP.

Ejemplos:

```sql
SELECT anio, grupo_sector,
       SUM(ofertas_publicadas) AS ofertas,
       AVG(salario_mediano) AS salario_mediano
FROM vw_evolucion_ofertas_it
GROUP BY anio, grupo_sector
ORDER BY anio, grupo_sector;

SELECT fecha, area_metro, nombre_indicador, valor, unidad
FROM vw_contexto_fred_it
WHERE tipo_indicador IN ('EMPLEO', 'SALARIO')
ORDER BY fecha, area_metro;
```

## Snapshot del MCP

Un cliente conectado al MCP puede guardar una respuesta con esta forma:

```json
{
  "series": [
    {
      "series_id": "SERIE_FRED",
      "title": "Título de la serie",
      "units": "Number",
      "frequency": "Monthly",
      "observations": [{"date": "2025-01-01", "value": "123.4"}]
    }
  ]
}
```

Luego:

```powershell
python src/fred_mcp.py data/input/fred_mcp_raw.json data/input/fred_mcp_normalized.json
```

`sql/02_modelo_ofertas_it_fred.sql` crea las tablas, claves sustitutas,
restricciones de unicidad y vistas para el dashboard. La carga de la fuente de
vacantes puede reutilizar el mismo patrón de dimensiones y debe marcar como
`es_estimacion=TRUE` cualquier salario imputado o agregado.

## Ejecución completa con Docker Compose

La aplicación completa queda contenida en tres servicios: MySQL, Streamlit y
phpMyAdmin. En una instalación limpia:

```powershell
Copy-Item .env.example .env
docker compose up -d --build
docker compose ps
```

URLs locales:

- Dashboard: <http://localhost:8502>
- phpMyAdmin: <http://localhost:8082>
- MySQL: `127.0.0.1:3308`

MySQL y phpMyAdmin permanecen incluidos para conservar el modelo dimensional
y permitir futuras cargas de otras fuentes de vacantes. El dashboard actual
lee directamente el CSV de FRED para evitar convertir un índice en un conteo
absoluto de avisos.

La versión actual del dashboard utiliza como fuente principal el archivo
`data/input/IHLIDXUSTPSOFTDEVE.csv`, correspondiente a la serie FRED
**Software Development Job Postings on Indeed in the United States**. Es un
índice de publicaciones y no un conteo absoluto de avisos ni una serie de
salarios; por eso la interfaz muestra índice actual, promedio, variación y
observaciones.

Para reconstruir el esquema desde cero, detener los servicios y eliminar
únicamente el volumen del proyecto:

```powershell
docker compose down
docker volume rm tpfinaltabi_fred_mysql_data
docker compose up -d --build
```

Si el nombre del volumen difiere, usar `docker volume ls` y eliminar el que
termine en `_mysql_data`.

Este Compose usa el nombre de proyecto `tpfinaltabi_fred`, por lo que sus
contenedores, red y volumen quedan aislados de otra branch del proyecto.
