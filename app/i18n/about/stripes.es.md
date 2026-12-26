Las franjas climáticas, también llamadas franjas del calentamiento, muestran cómo ha cambiado el clima de una estación. Cada franja es un año: para la temperatura, azul para un año más fresco que la referencia y roja para uno más cálido; para la precipitación, marrón para un año más seco y verde azulado para uno más húmedo. La herramienta las dibuja para la temperatura o para la precipitación de los años de una estación del Servicio Meteorológico Alemán (DWD), y en todo el mundo para las estaciones de GHCN daily de NOAA, cuyos años construye a partir de los valores diarios según las reglas de la OMM.

Los colores siguen el método de Ed Hawkins: la media de 1971 a 2000 es el centro de la escala, que abarca 2,6 desviaciones típicas (calculadas de 1901 a 2000) hacia cada lado en 16 colores. Se calculan a partir de todo el registro de la estación, así que un año conserva su color sea cual sea el conjunto de años que se muestre. Además de las franjas, la página dibuja barras y una tabla de cada año con su valor, su anomalía y su clase.

## Ejemplo

El registro de Hohenpeißenberg (estación DWD 02290) se remonta a 1781: [sus franjas desde 1781](/stripes?station=02290&start_year=1781) llegan hasta el último año completo.

## Preguntas

### ¿Por qué un año está en blanco?

Un año sin valor se deja en blanco. Para una estación de GHCN daily un mes cuenta con como máximo 10 días faltantes, un año necesita los 12 meses, y un año que no cumple las reglas es un hueco.

### ¿Qué temperatura usan las franjas de GHCN daily?

La temperatura de un día es el punto medio entre su máximo y su mínimo, no una media de 24 horas, y se usa para cada día del registro: para las anomalías importa más un método constante que la exactitud de cada día, porque un sesgo constante se anula frente a la referencia propia de la estación, mientras que un cambio de método se vería como un salto falso. Solo una estación sin ningún día con ambos valores usa la media diaria (TAVG).

### ¿Puedo mostrar las franjas de una estación en un README o en una página web?

Sí, como imagen: `/stripes.svg?station=02290`. Consulta [Incrustación](/docs/web-app/embedding#climate-stripes-as-an-image). En la página, «Copiar la dirección de la imagen», en el menú «Descargar la imagen» bajo las franjas, copia la dirección de la imagen.

### ¿Cómo se eligen los colores?

La media de 1971–2000 es el centro de la escala, que abarca ±2,6 desviaciones típicas (calculadas a partir de 1901–2000) en 16 colores, uno por cada 0,325 desviaciones típicas (método de Ed Hawkins). Si una estación tiene muy pocos años en uno de esos periodos, su media o su dispersión se toma, en cambio, de toda su serie, como dice la línea bajo el gráfico. Los colores se calculan con toda la serie de la estación, no con los años mostrados, así que un año conserva su color sean cuales sean los años que se muestran. En la tabla, la clase nombra en cinco grupos los 16 colores de la escala, uno por cada 0,325 desviaciones típicas, de mucho más fresco a mucho más cálido (en la precipitación, de mucho más seco a mucho más húmedo). La anomalía es la distancia a la media, en la unidad del valor.

### ¿Qué muestran las barras y la tabla?

Las barras dibujan los mismos años como barras: la altura de cada una es la diferencia del año respecto a la media del periodo de referencia, con el color de su franja. Barras con escala añade un eje para esa diferencia, en la unidad de los valores, y un eje de años. Tabla enumera cada año con su valor, anomalía y clase, y se puede guardar como archivo CSV.
