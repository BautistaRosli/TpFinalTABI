-- Modelo dimensional para ofertas IT y contexto laboral de FRED/MCP.
-- Compatible con MySQL 8.0+. El grano de los hechos está documentado en README_FRED.md.

CREATE DATABASE IF NOT EXISTS tp_final_tabi CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE tp_final_tabi;

CREATE TABLE IF NOT EXISTS dim_tiempo (
  tiempo_key INT PRIMARY KEY,
  fecha DATE NOT NULL UNIQUE,
  anio SMALLINT NOT NULL,
  trimestre TINYINT NOT NULL,
  mes TINYINT NOT NULL,
  nombre_mes VARCHAR(12) NOT NULL,
  semana_anio TINYINT NULL,
  es_fin_de_mes BOOLEAN NOT NULL DEFAULT FALSE,
  CONSTRAINT ck_tiempo_mes CHECK (mes BETWEEN 1 AND 12),
  CONSTRAINT ck_tiempo_trimestre CHECK (trimestre BETWEEN 1 AND 4)
);

CREATE TABLE IF NOT EXISTS dim_sector (
  sector_key INT AUTO_INCREMENT PRIMARY KEY,
  codigo_naics VARCHAR(12) NOT NULL,
  nombre_sector VARCHAR(180) NOT NULL,
  grupo_sector VARCHAR(80) NOT NULL,
  nivel_naics VARCHAR(30) NOT NULL DEFAULT 'sector',
  UNIQUE KEY uq_sector (codigo_naics, nivel_naics)
);

CREATE TABLE IF NOT EXISTS dim_geografia (
  geografia_key INT AUTO_INCREMENT PRIMARY KEY,
  pais VARCHAR(80) NOT NULL,
  estado VARCHAR(120) NULL,
  ciudad VARCHAR(120) NULL,
  area_metro VARCHAR(160) NULL,
  codigo_fips VARCHAR(12) NULL,
  nivel_geografico VARCHAR(30) NOT NULL,
  UNIQUE KEY uq_geografia (pais, estado, ciudad, area_metro, nivel_geografico)
);

CREATE TABLE IF NOT EXISTS dim_ocupacion_it (
  ocupacion_key INT AUTO_INCREMENT PRIMARY KEY,
  codigo_soc VARCHAR(20) NULL,
  nombre_ocupacion VARCHAR(180) NOT NULL,
  familia_it VARCHAR(80) NOT NULL,
  seniority VARCHAR(40) NULL,
  UNIQUE KEY uq_ocupacion (codigo_soc, nombre_ocupacion, seniority)
);

CREATE TABLE IF NOT EXISTS dim_fuente (
  fuente_key INT AUTO_INCREMENT PRIMARY KEY,
  sistema_fuente VARCHAR(80) NOT NULL,
  nombre_fuente VARCHAR(180) NOT NULL,
  tipo_fuente ENUM('MCP_FRED','OFERTAS','OESM_BLS','OTRA') NOT NULL,
  identificador_serie VARCHAR(80) NULL,
  url_referencia VARCHAR(500) NULL,
  fecha_carga DATETIME NOT NULL,
  UNIQUE KEY uq_fuente (sistema_fuente, identificador_serie, nombre_fuente)
);

CREATE TABLE IF NOT EXISTS fact_oferta_it (
  oferta_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  tiempo_key INT NOT NULL,
  sector_key INT NOT NULL,
  geografia_key INT NOT NULL,
  ocupacion_key INT NOT NULL,
  fuente_key INT NOT NULL,
  ofertas_publicadas DECIMAL(18,2) NOT NULL DEFAULT 0,
  salario_min DECIMAL(14,2) NULL,
  salario_max DECIMAL(14,2) NULL,
  salario_mediano DECIMAL(14,2) NULL,
  salario_promedio DECIMAL(14,2) NULL,
  moneda CHAR(3) NOT NULL DEFAULT 'USD',
  periodo_salario ENUM('HORA','MES','ANIO','NO_INFORMADO') NOT NULL DEFAULT 'ANIO',
  ofertas_con_salario DECIMAL(18,2) NULL,
  es_estimacion BOOLEAN NOT NULL DEFAULT FALSE,
  FOREIGN KEY (tiempo_key) REFERENCES dim_tiempo(tiempo_key),
  FOREIGN KEY (sector_key) REFERENCES dim_sector(sector_key),
  FOREIGN KEY (geografia_key) REFERENCES dim_geografia(geografia_key),
  FOREIGN KEY (ocupacion_key) REFERENCES dim_ocupacion_it(ocupacion_key),
  FOREIGN KEY (fuente_key) REFERENCES dim_fuente(fuente_key),
  UNIQUE KEY uq_fact_oferta (tiempo_key, sector_key, geografia_key, ocupacion_key, fuente_key)
);

CREATE TABLE IF NOT EXISTS fact_indicador_fred (
  indicador_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  tiempo_key INT NOT NULL,
  sector_key INT NULL,
  geografia_key INT NULL,
  fuente_key INT NOT NULL,
  nombre_indicador VARCHAR(180) NOT NULL,
  tipo_indicador ENUM('EMPLEO','SALARIO','VACANTES','DESEMPLEO','OTRO') NOT NULL DEFAULT 'OTRO',
  valor DECIMAL(20,6) NULL,
  unidad VARCHAR(60) NULL,
  frecuencia VARCHAR(30) NULL,
  periodo_ajuste VARCHAR(60) NULL,
  FOREIGN KEY (tiempo_key) REFERENCES dim_tiempo(tiempo_key),
  FOREIGN KEY (sector_key) REFERENCES dim_sector(sector_key),
  FOREIGN KEY (geografia_key) REFERENCES dim_geografia(geografia_key),
  FOREIGN KEY (fuente_key) REFERENCES dim_fuente(fuente_key),
  UNIQUE KEY uq_fact_fred (tiempo_key, sector_key, geografia_key, fuente_key, nombre_indicador)
);

CREATE OR REPLACE VIEW vw_evolucion_ofertas_it AS
SELECT t.fecha, t.anio, t.trimestre, t.mes, t.nombre_mes,
       s.codigo_naics, s.nombre_sector, s.grupo_sector,
       g.pais, g.estado, g.ciudad, g.area_metro, g.nivel_geografico,
       o.codigo_soc, o.nombre_ocupacion, o.familia_it, o.seniority,
       f.nombre_fuente, f.tipo_fuente,
       x.ofertas_publicadas, x.salario_min, x.salario_max,
       x.salario_mediano, x.salario_promedio, x.moneda,
       x.periodo_salario, x.ofertas_con_salario, x.es_estimacion
FROM fact_oferta_it x
JOIN dim_tiempo t ON t.tiempo_key = x.tiempo_key
JOIN dim_sector s ON s.sector_key = x.sector_key
JOIN dim_geografia g ON g.geografia_key = x.geografia_key
JOIN dim_ocupacion_it o ON o.ocupacion_key = x.ocupacion_key
JOIN dim_fuente f ON f.fuente_key = x.fuente_key;

CREATE OR REPLACE VIEW vw_contexto_fred_it AS
SELECT t.fecha, t.anio, t.trimestre, t.mes,
       s.codigo_naics, s.nombre_sector, s.grupo_sector,
       g.pais, g.estado, g.area_metro,
       f.identificador_serie, f.nombre_fuente,
       x.nombre_indicador, x.tipo_indicador, x.valor,
       x.unidad, x.frecuencia, x.periodo_ajuste
FROM fact_indicador_fred x
JOIN dim_tiempo t ON t.tiempo_key = x.tiempo_key
LEFT JOIN dim_sector s ON s.sector_key = x.sector_key
LEFT JOIN dim_geografia g ON g.geografia_key = x.geografia_key
JOIN dim_fuente f ON f.fuente_key = x.fuente_key;
