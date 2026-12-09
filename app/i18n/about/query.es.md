La página Consulta ejecuta SQL sobre los datos de todos los proveedores, en tu navegador, con DuckDB. Escribe un `SELECT` sobre tablas llamadas `wetterdienst`, luego el proveedor, la red y la tabla: `wetterdienst.dwd.observation.stations` son las estaciones de una red, y `wetterdienst.dwd.observation.daily.climate_summary` es un conjunto de datos con una columna por cada parámetro. Añade `.long` para una fila por cada valor, con sus indicadores de calidad. Las horas están en UTC.

La página lee en la consulta qué estaciones, parámetros y fechas nombra, pide al servidor exactamente eso con las mismas peticiones que hace el Explorador, y ejecuta el resto (uniones, agrupaciones, cálculos) en el navegador. El resultado es una tabla, un gráfico o las estadísticas de sus columnas, y se descarga como CSV.

## Ejemplo

La temperatura media de cada año de 1995 a 2024 en Hamburg-Fuhlsbüttel y Potsdam (el primero de los ejemplos de la página, que puedes [abrir en la página](/query)):

```sql
SELECT year(w.timestamp) AS year, s.name,
       round(avg(w.temperature_air_mean_2m), 2) AS mean_temp
FROM wetterdienst.dwd.observation.daily.climate_summary w
JOIN wetterdienst.dwd.observation.stations s USING (station_id)
WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam')
  AND w.timestamp BETWEEN '1995-01-01' AND '2024-12-31'
GROUP BY ALL
ORDER BY year, s.name
```

## Preguntas

### ¿Por qué se rechaza mi consulta?

Una consulta tiene que decir qué estaciones quiere, por su identificador, su nombre, su región o un rectángulo de posiciones, y, para las observaciones, una ventana de tiempo. Nunca se le pide todo al servidor, y nada se corta en silencio.

### ¿Mi SQL se envía al servidor?

No. Solo se envían las peticiones del plan: qué estaciones, parámetros y fechas nombra la consulta.

### ¿Qué no puede hacer la consulta?

DuckDB no carga ninguna extensión y no lee ningún archivo ni dirección, así que no hay Parquet ni zona horaria.

### ¿Qué muestra el plan bajo el editor?

El plan bajo el editor muestra lo que se pide al servidor y lo que hace el navegador por sí solo. Solo se piden los parámetros que la consulta nombra como columnas.
