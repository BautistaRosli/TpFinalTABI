CREATE DATABASE IF NOT EXISTS tp_final_tabi CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE tp_final_tabi;

CREATE TABLE IF NOT EXISTS dim_tiempo (
  tiempo_key INT PRIMARY KEY,
  anio SMALLINT NOT NULL UNIQUE,
  decada SMALLINT NOT NULL,
  periodo_tipo ENUM('Historico','Proyectado') NOT NULL DEFAULT 'Historico'
);

CREATE TABLE IF NOT EXISTS dim_clasificacion_ia (
  clasificacion_ia_key SMALLINT AUTO_INCREMENT PRIMARY KEY,
  nivel_exposicion VARCHAR(20) NOT NULL UNIQUE,
  relacion_ia VARCHAR(80) NOT NULL,
  descripcion VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_ocupacion (
  ocupacion_key INT AUTO_INCREMENT PRIMARY KEY,
  codigo_ocupacion VARCHAR(20) NOT NULL UNIQUE,
  nombre_ocupacion VARCHAR(255) NOT NULL,
  grupo_ocupacional VARCHAR(80) NOT NULL,
  clasificacion_ia_key SMALLINT NOT NULL,
  puntaje_exposicion_ia DECIMAL(6,4) NULL,
  fuente_clasificacion_ia VARCHAR(255) NULL,
  CONSTRAINT fk_ocupacion_ia FOREIGN KEY (clasificacion_ia_key) REFERENCES dim_clasificacion_ia(clasificacion_ia_key)
);

CREATE TABLE IF NOT EXISTS dim_geografia (
  geografia_key INT AUTO_INCREMENT PRIMARY KEY,
  pais VARCHAR(80) NOT NULL,
  estado VARCHAR(120) NOT NULL,
  nivel_geografico VARCHAR(30) NOT NULL,
  UNIQUE KEY uq_geo (pais, estado, nivel_geografico)
);

CREATE TABLE IF NOT EXISTS dim_fuente (
  fuente_key INT AUTO_INCREMENT PRIMARY KEY,
  nombre_fuente VARCHAR(120) NOT NULL,
  organismo VARCHAR(120) NOT NULL,
  archivo VARCHAR(255) NOT NULL,
  fecha_carga DATETIME NOT NULL,
  UNIQUE KEY uq_fuente (nombre_fuente, archivo)
);

CREATE TABLE IF NOT EXISTS fact_empleo_salarial (
  empleo_id BIGINT AUTO_INCREMENT PRIMARY KEY,
  tiempo_key INT NOT NULL,
  ocupacion_key INT NOT NULL,
  geografia_key INT NOT NULL,
  fuente_key INT NOT NULL,
  empleo_total DECIMAL(18,2) NULL,
  salario_hora_medio DECIMAL(14,2) NULL,
  salario_hora_mediano DECIMAL(14,2) NULL,
  salario_anual_medio DECIMAL(14,2) NULL,
  salario_anual_mediano DECIMAL(14,2) NULL,
  UNIQUE KEY uq_fact (tiempo_key, ocupacion_key, geografia_key, fuente_key),
  FOREIGN KEY (tiempo_key) REFERENCES dim_tiempo(tiempo_key),
  FOREIGN KEY (ocupacion_key) REFERENCES dim_ocupacion(ocupacion_key),
  FOREIGN KEY (geografia_key) REFERENCES dim_geografia(geografia_key),
  FOREIGN KEY (fuente_key) REFERENCES dim_fuente(fuente_key)
);

CREATE OR REPLACE VIEW vw_evolucion_empleo_it AS
SELECT t.anio, o.codigo_ocupacion, o.nombre_ocupacion, o.grupo_ocupacional,
       ia.nivel_exposicion, ia.relacion_ia, o.puntaje_exposicion_ia,
       f.empleo_total, f.salario_anual_medio, f.salario_anual_mediano,
       g.pais, g.estado
FROM fact_empleo_salarial f
JOIN dim_tiempo t ON t.tiempo_key = f.tiempo_key
JOIN dim_ocupacion o ON o.ocupacion_key = f.ocupacion_key
JOIN dim_clasificacion_ia ia ON ia.clasificacion_ia_key = o.clasificacion_ia_key
JOIN dim_geografia g ON g.geografia_key = f.geografia_key;
