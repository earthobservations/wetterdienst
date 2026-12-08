El Explorador encuentra estaciones meteorológicas en un mapa y lee sus observaciones, sin escribir código. Elige un proveedor y una red, luego una resolución, un conjunto de datos y parámetros, y después selecciona estaciones en el mapa. Un visor de datos muestra el resultado como tabla y como gráfico y lo descarga como CSV, JSON o GeoJSON. Debajo, los detalles de los valores dan el recuento, el mínimo, el máximo, la media y la suma de cada parámetro para cada estación que elegiste.

Tiene tres modos. **Estación** lee las mediciones de las estaciones que seleccionas. **Interpolación** estima los valores de un punto a partir de las estaciones que lo rodean. **Resumen** toma, en cada marca de tiempo, la estación más cercana que tiene un valor.

## Ejemplo

Zinnwald-Georgenfeld (estación 05779) midió la lluvia de la inundación de agosto de 2002. [Abre su precipitación diaria del 11 al 13 de agosto de 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67,9 mm, 312,0 mm y 26,3 mm.

## Preguntas

### ¿Cuál es la diferencia entre Interpolación y Resumen?

Interpolación estima los valores de un punto a partir de las estaciones que lo rodean. Resumen toma la estación más cercana que tiene un valor en cada marca de tiempo. Cada uno da una serie para el punto, no una para cada estación. Consulta [Interpolación y Resumen](/docs/usage/interpolation).

### ¿Hay un límite a lo que puedo leer?

El Explorador está sujeto a los límites de la REST API: una respuesta tiene como máximo 500.000 filas por defecto, y una descarga CSV transmite hasta 10.000.000. Cuando una selección es mayor, el Explorador empieza por la ventana más reciente que cabe y lo dice; las fechas que escribes se conservan. Consulta [Selecciones grandes](/docs/web-app/explorer#large-selections).

### ¿Convierte unidades?

Sigue las unidades que defines en los [Ajustes](/docs/web-app/search-and-settings#settings-and-units).

### ¿Hay consejos para usarlo?

Cambia entre modos y selecciona estaciones en el mapa o introduce una ubicación manual para la interpolación/el resumen. Indica un rango de fechas cuando sea necesario (interpolación, resumen o datos de alta resolución). Las resoluciones de alta frecuencia (1/5/10 minutos) producen muchos valores: limita el rango de fechas para mantener consultas razonables. Si planeas exportar, previsualiza el tamaño del resultado en el visor de datos y reduce las estaciones/parámetros o el rango si es necesario. Usa los ajustes para controlar la conversión de unidades, la forma del resultado (largo/ancho) y las opciones de interpolación/resumen. Tanto la interpolación como el resumen respetan la distancia de las estaciones cercanas y las distancias por parámetro: ajústalas en Ajustes avanzados para obtener mejores estimaciones. Para ejemplos detallados y sus equivalentes en la API, consulta la documentación o la página de la API REST.
