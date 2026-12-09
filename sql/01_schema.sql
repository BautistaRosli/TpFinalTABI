-- =====================================================================
-- Modelo dimensional TP Final TABI
-- Fuentes:
--   1) BLS OESM (archivos all_data_M_{anio}.xlsx y state_M2017_dl.xlsx)
--   2) Stack Overflow Developer Survey (results{anio}.csv)
-- Grano BLS      : ocupacion x anio x geografia x fuente
-- Grano SO       : encuestado x anio x fuente (hecho separado)
-- =====================================================================

CREATE DATABASE IF NOT EXISTS tp_final_tabi CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE tp_final_tabi;

-- ---------------------------------------------------------------------
-- Dimensiones conformadas
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_tiempo (
  tiempo_key INT PRIMARY KEY,
  anio SMALLINT NOT NULL UNIQUE,
  decada SMALLINT NOT NULL,
  periodo_tipo ENUM('Historico','Proyectado') NOT NULL DEFAULT 'Historico',
  fase_mercado VARCHAR(60) NULL,
  hito_macro VARCHAR(180) NULL,
  cpi_u_avg DECIMAL(10,3) NULL,
  inflacion_anual_pct DECIMAL(5,2) NULL
);

CREATE TABLE IF NOT EXISTS dim_clasificacion_ia (
  clasificacion_ia_key SMALLINT AUTO_INCREMENT PRIMARY KEY,
  nivel_exposicion VARCHAR(20) NOT NULL UNIQUE,
  nivel_orden TINYINT NOT NULL DEFAULT 0,
  relacion_ia VARCHAR(80) NOT NULL,
  descripcion VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_ocupacion (
  ocupacion_key INT AUTO_INCREMENT PRIMARY KEY,
  codigo_ocupacion VARCHAR(20) NOT NULL UNIQUE,
  nombre_ocupacion VARCHAR(255) NOT NULL,
  grupo_ocupacional VARCHAR(80) NOT NULL,
  grupo_soc_major VARCHAR(2) NULL,
  version_soc VARCHAR(20) NULL,
  es_ocupacion_it TINYINT(1) NOT NULL DEFAULT 1,
  clasificacion_ia_key SMALLINT NOT NULL,
  puntaje_exposicion_ia DECIMAL(6,4) NULL,
  fuente_clasificacion_ia VARCHAR(255) NULL,
  CONSTRAINT fk_ocupacion_ia FOREIGN KEY (clasificacion_ia_key) REFERENCES dim_clasificacion_ia(clasificacion_ia_key)
);

CREATE TABLE IF NOT EXISTS dim_geografia (
  geografia_key INT AUTO_INCREMENT PRIMARY KEY,
  pais VARCHAR(120) NOT NULL,
  estado VARCHAR(120) NOT NULL,
  nivel_geografico VARCHAR(30) NOT NULL,
  region VARCHAR(60) NOT NULL DEFAULT 'No definida',
  UNIQUE KEY uq_geo (pais, estado, nivel_geografico)
);

CREATE TABLE IF NOT EXISTS dim_fuente (
  fuente_key INT AUTO_INCREMENT PRIMARY KEY,
  nombre_fuente VARCHAR(120) NOT NULL,
  organismo VARCHAR(120) NOT NULL,
  tipo_fuente ENUM('Oficial','Encuesta') NOT NULL DEFAULT 'Oficial',
  archivo VARCHAR(255) NOT NULL,
  fecha_carga DATETIME NOT NULL,
  UNIQUE KEY uq_fuente (nombre_fuente, archivo)
);

-- ---------------------------------------------------------------------
-- Dimensiones especificas de Stack Overflow
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_educacion (
  educacion_key TINYINT AUTO_INCREMENT PRIMARY KEY,
  nivel_educativo VARCHAR(120) NOT NULL UNIQUE,
  categoria VARCHAR(40) NOT NULL,
  nivel_orden TINYINT NOT NULL,
  es_grado_completo TINYINT(1) NOT NULL DEFAULT 0,
  es_posgrado TINYINT(1) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS dim_experiencia (
  experiencia_key TINYINT AUTO_INCREMENT PRIMARY KEY,
  etiqueta_rango VARCHAR(40) NOT NULL UNIQUE,
  anios_min SMALLINT NULL,
  anios_max SMALLINT NULL,
  nivel_seniority VARCHAR(30) NOT NULL,
  orden TINYINT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_especialidad (
  especialidad_key SMALLINT AUTO_INCREMENT PRIMARY KEY,
  nombre_especialidad VARCHAR(80) NOT NULL UNIQUE,
  area_conocimiento VARCHAR(60) NOT NULL,
  es_tecnica TINYINT(1) NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS dim_rol_so (
  rol_so_key SMALLINT AUTO_INCREMENT PRIMARY KEY,
  nombre_rol VARCHAR(120) NOT NULL UNIQUE,
  especialidad_key SMALLINT NOT NULL,
  es_rol_tecnico TINYINT(1) NOT NULL DEFAULT 1,
  es_gestion TINYINT(1) NOT NULL DEFAULT 0,
  CONSTRAINT fk_rol_especialidad FOREIGN KEY (especialidad_key) REFERENCES dim_especialidad(especialidad_key)
);

CREATE TABLE IF NOT EXISTS dim_industria (
  industria_key SMALLINT AUTO_INCREMENT PRIMARY KEY,
  nombre_industria VARCHAR(180) NOT NULL UNIQUE,
  macro_sector VARCHAR(80) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_tecnologia (
  tecnologia_key SMALLINT AUTO_INCREMENT PRIMARY KEY,
  nombre_tecnologia VARCHAR(100) NOT NULL,
  categoria VARCHAR(40) NOT NULL,
  UNIQUE KEY uq_tecnologia (nombre_tecnologia, categoria)
);

-- ---------------------------------------------------------------------
-- Hecho BLS: empleo y salarios oficiales (EE.UU.)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_empleo_salarial (
  empleo_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  tiempo_key INT NOT NULL,
  ocupacion_key INT NOT NULL,
  geografia_key INT NOT NULL,
  fuente_key INT NOT NULL,
  empleo_total DECIMAL(18,2) NULL,
  empleo_pct_total DECIMAL(10,4) NULL,
  empleo_prse DECIMAL(10,4) NULL,
  salario_hora_medio DECIMAL(14,2) NULL,
  salario_hora_mediano DECIMAL(14,2) NULL,
  salario_hora_p25 DECIMAL(14,2) NULL,
  salario_hora_p75 DECIMAL(14,2) NULL,
  salario_anual_medio DECIMAL(14,2) NULL,
  salario_anual_mediano DECIMAL(14,2) NULL,
  salario_anual_p25 DECIMAL(14,2) NULL,
  salario_anual_p75 DECIMAL(14,2) NULL,
  es_estimacion_salarial TINYINT(1) NOT NULL DEFAULT 0,
  metodo_estimacion VARCHAR(180) NULL,
  UNIQUE KEY uq_fact (tiempo_key, ocupacion_key, geografia_key, fuente_key),
  FOREIGN KEY (tiempo_key) REFERENCES dim_tiempo(tiempo_key),
  FOREIGN KEY (ocupacion_key) REFERENCES dim_ocupacion(ocupacion_key),
  FOREIGN KEY (geografia_key) REFERENCES dim_geografia(geografia_key),
  FOREIGN KEY (fuente_key) REFERENCES dim_fuente(fuente_key)
);

-- ---------------------------------------------------------------------
-- Hecho Stack Overflow: un registro por encuestado y edicion
-- No se mezcla con el empleo formal del BLS.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_so_respuesta (
  respuesta_key BIGINT AUTO_INCREMENT PRIMARY KEY,
  tiempo_key INT NOT NULL,
  rol_so_key SMALLINT NOT NULL,
  educacion_key TINYINT NOT NULL,
  experiencia_key TINYINT NOT NULL,
  industria_key SMALLINT NOT NULL,
  geografia_key INT NOT NULL,
  fuente_key INT NOT NULL,
  lenguaje_key SMALLINT NULL,
  base_datos_key SMALLINT NULL,
  plataforma_key SMALLINT NULL,
  id_respuesta VARCHAR(80) NOT NULL,
  anios_experiencia DECIMAL(5,2) NULL,
  anios_programando DECIMAL(5,2) NULL,
  origen_experiencia VARCHAR(30) NULL,
  salario_usd_anual DECIMAL(14,2) NULL,
  salario_usd_anual_limpio DECIMAL(14,2) NULL,
  salario_es_outlier TINYINT(1) NOT NULL DEFAULT 0,
  moneda_original VARCHAR(50) NULL,
  modalidad_trabajo VARCHAR(30) NULL,
  tamano_empresa VARCHAR(50) NULL,
  rol_ic_pm VARCHAR(30) NULL,
  tipo_empleo VARCHAR(40) NULL,
  es_empleado TINYINT(1) NOT NULL DEFAULT 0,
  es_desempleado_buscando TINYINT(1) NOT NULL DEFAULT 0,
  es_empleado_tiempo_completo TINYINT(1) NOT NULL DEFAULT 0,
  es_desarrollador_profesional TINYINT(1) NOT NULL DEFAULT 0,
  usa_ia TINYINT(1) NULL,
  frecuencia_ia VARCHAR(30) NULL,
  sentimiento_ia VARCHAR(30) NULL,
  percibe_amenaza_ia VARCHAR(30) NULL,
  grupo_edad VARCHAR(30) NULL,
  UNIQUE KEY uq_so_respuesta (tiempo_key, fuente_key, id_respuesta),
  KEY idx_so_tiempo_rol (tiempo_key, rol_so_key),
  KEY idx_so_geografia (geografia_key),
  KEY idx_so_industria (industria_key),
  FOREIGN KEY (tiempo_key) REFERENCES dim_tiempo(tiempo_key),
  FOREIGN KEY (rol_so_key) REFERENCES dim_rol_so(rol_so_key),
  FOREIGN KEY (educacion_key) REFERENCES dim_educacion(educacion_key),
  FOREIGN KEY (experiencia_key) REFERENCES dim_experiencia(experiencia_key),
  FOREIGN KEY (industria_key) REFERENCES dim_industria(industria_key),
  FOREIGN KEY (geografia_key) REFERENCES dim_geografia(geografia_key),
  FOREIGN KEY (fuente_key) REFERENCES dim_fuente(fuente_key),
  FOREIGN KEY (lenguaje_key) REFERENCES dim_tecnologia(tecnologia_key),
  FOREIGN KEY (base_datos_key) REFERENCES dim_tecnologia(tecnologia_key),
  FOREIGN KEY (plataforma_key) REFERENCES dim_tecnologia(tecnologia_key)
);

-- ---------------------------------------------------------------------
-- Vistas de analisis
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_evolucion_empleo_it AS
SELECT t.anio,
       t.fase_mercado,
       t.hito_macro,
       o.codigo_ocupacion,
       o.nombre_ocupacion,
       o.grupo_ocupacional,
       o.grupo_soc_major,
       o.version_soc,
       o.es_ocupacion_it,
       ia.nivel_exposicion,
       ia.nivel_orden,
       ia.relacion_ia,
       o.puntaje_exposicion_ia,
       f.empleo_total,
       f.empleo_pct_total,
       f.empleo_prse,
       f.salario_hora_medio,
       f.salario_hora_mediano,
       f.salario_hora_p25,
       f.salario_hora_p75,
       f.salario_anual_medio,
       f.salario_anual_mediano,
       f.salario_anual_p25,
       f.salario_anual_p75,
       f.es_estimacion_salarial,
       f.metodo_estimacion,
       g.pais,
       g.region,
       g.estado,
       fu.nombre_fuente,
       fu.archivo
FROM fact_empleo_salarial f
JOIN dim_tiempo t ON t.tiempo_key = f.tiempo_key
JOIN dim_ocupacion o ON o.ocupacion_key = f.ocupacion_key
JOIN dim_clasificacion_ia ia ON ia.clasificacion_ia_key = o.clasificacion_ia_key
JOIN dim_geografia g ON g.geografia_key = f.geografia_key
JOIN dim_fuente fu ON fu.fuente_key = f.fuente_key;

CREATE OR REPLACE VIEW vw_so_respuestas AS
SELECT t.anio,
       t.fase_mercado,
       r.nombre_rol,
       e.nombre_especialidad,
       e.area_conocimiento,
       r.es_rol_tecnico,
       r.es_gestion,
       ed.nivel_educativo,
       ed.categoria AS categoria_educativa,
       ed.es_grado_completo,
       ed.es_posgrado,
       ex.etiqueta_rango,
       ex.nivel_seniority,
       f.anios_experiencia,
       ind.nombre_industria,
       ind.macro_sector,
       g.pais,
       g.region,
       tl.nombre_tecnologia AS lenguaje_principal,
       td.nombre_tecnologia AS base_datos_principal,
       tp.nombre_tecnologia AS plataforma_principal,
       f.salario_usd_anual,
       f.salario_usd_anual_limpio,
       f.salario_es_outlier,
       f.modalidad_trabajo,
       f.tamano_empresa,
       f.rol_ic_pm,
       f.tipo_empleo,
       f.es_empleado,
       f.es_desempleado_buscando,
       f.es_empleado_tiempo_completo,
       f.es_desarrollador_profesional,
       f.usa_ia,
       f.frecuencia_ia,
       f.sentimiento_ia,
       f.percibe_amenaza_ia,
       f.grupo_edad,
       fu.nombre_fuente,
       fu.archivo
FROM fact_so_respuesta f
JOIN dim_tiempo t ON t.tiempo_key = f.tiempo_key
JOIN dim_rol_so r ON r.rol_so_key = f.rol_so_key
JOIN dim_especialidad e ON e.especialidad_key = r.especialidad_key
JOIN dim_educacion ed ON ed.educacion_key = f.educacion_key
JOIN dim_experiencia ex ON ex.experiencia_key = f.experiencia_key
JOIN dim_industria ind ON ind.industria_key = f.industria_key
JOIN dim_geografia g ON g.geografia_key = f.geografia_key
LEFT JOIN dim_tecnologia tl ON tl.tecnologia_key = f.lenguaje_key
LEFT JOIN dim_tecnologia td ON td.tecnologia_key = f.base_datos_key
LEFT JOIN dim_tecnologia tp ON tp.tecnologia_key = f.plataforma_key
JOIN dim_fuente fu ON fu.fuente_key = f.fuente_key;

CREATE OR REPLACE VIEW vw_so_cobertura_anual AS
SELECT t.anio,
       COUNT(*) AS encuestados,
       SUM(f.es_empleado_tiempo_completo) AS empleados_tiempo_completo,
       SUM(f.salario_usd_anual_limpio IS NOT NULL) AS encuestados_con_salario_valido,
       SUM(f.salario_es_outlier) AS salarios_outlier,
       ROUND(AVG(f.usa_ia) * 100, 1) AS pct_usa_ia,
       ROUND(AVG(f.sentimiento_ia = 'Muy favorable') * 100, 1) AS pct_ia_muy_favorable,
       ROUND(AVG(f.percibe_amenaza_ia = 'Sí') * 100, 1) AS pct_percibe_amenaza
FROM fact_so_respuesta f
JOIN dim_tiempo t ON t.tiempo_key = f.tiempo_key
GROUP BY t.anio;

CREATE OR REPLACE VIEW vw_so_mediana_rol_anio AS
WITH base AS (
  SELECT t.anio,
         r.nombre_rol,
         e.nombre_especialidad,
         f.salario_usd_anual_limpio AS salario,
         ROW_NUMBER() OVER (PARTITION BY t.anio, r.rol_so_key ORDER BY f.salario_usd_anual_limpio) AS rn,
         COUNT(*) OVER (PARTITION BY t.anio, r.rol_so_key) AS n
  FROM fact_so_respuesta f
  JOIN dim_tiempo t ON t.tiempo_key = f.tiempo_key
  JOIN dim_rol_so r ON r.rol_so_key = f.rol_so_key
  JOIN dim_especialidad e ON e.especialidad_key = r.especialidad_key
  WHERE f.salario_usd_anual_limpio IS NOT NULL
    AND f.es_empleado_tiempo_completo = 1
)
SELECT anio,
       nombre_rol,
       nombre_especialidad,
       COUNT(*) AS encuestados_con_salario,
       ROUND(AVG(salario), 2) AS salario_medio_usd,
       ROUND(AVG(CASE WHEN rn IN (FLOOR((n + 1) / 2), CEIL((n + 1) / 2)) THEN salario END), 2) AS salario_mediano_usd,
       ROUND(AVG(CASE WHEN rn IN (FLOOR((n + 1) * 0.25), CEIL((n + 1) * 0.25)) THEN salario END), 2) AS salario_p25_usd,
       ROUND(AVG(CASE WHEN rn IN (FLOOR((n + 1) * 0.75), CEIL((n + 1) * 0.75)) THEN salario END), 2) AS salario_p75_usd
FROM base
GROUP BY anio, nombre_rol, nombre_especialidad;
