Las franjas climáticas, también llamadas franjas del calentamiento, muestran cómo ha cambiado el clima de una estación. Cada franja es un año: para la temperatura, azul para un año más fresco que la referencia y roja para uno más cálido; para la precipitación, marrón para un año más seco y verde azulado para uno más húmedo. La herramienta las dibuja para la temperatura o para la precipitación de los años de una estación del Servicio Meteorológico Alemán (DWD), y en todo el mundo para las estaciones de GHCN daily de NOAA, cuyos años construye a partir de los valores diarios según las reglas de la OMM.

Los colores siguen el método de Ed Hawkins: la media de 1971 a 2000 es el centro de la escala, que abarca 2,6 desviaciones típicas (calculadas de 1901 a 2000) hacia cada lado en 16 colores. Se calculan a partir de todo el registro de la estación, así que un año conserva su color sea cual sea el conjunto de años que se muestre. Además de las franjas, la página dibuja barras y una tabla de cada año con su valor, su anomalía y su clase.

## Ejemplo

El registro de Hohenpeißenberg (estación DWD 02290) se remonta a 1781: [sus franjas desde 1781](/stripes?station=02290&start_year=1781) llegan hasta el último año completo.

## Preguntas

### ¿Por qué un año está en blanco?

Un año sin valor se deja en blanco. Para una estación de GHCN daily un mes cuenta con como máximo 10 días faltantes, un año necesita los 12 meses, y un año que no cumple las reglas es un hueco.

### ¿Qué temperatura usan las franjas de GHCN daily?

El punto medio entre el máximo y el mínimo de cada día, para cada día del registro, de modo que las anomalías no cambien con el método. Una estación sin ningún día que tenga ambos valores usa la media diaria (TAVG).

### ¿Puedo mostrar las franjas de una estación en un README o en una página web?

Sí, como imagen: `/stripes.svg?station=02290`. Consulta [Incrustación](/docs/web-app/embedding#climate-stripes-as-an-image).
