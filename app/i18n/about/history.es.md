El Historial muestra lo que le ha pasado a una estación meteorológica a lo largo de su vida: puede haber cambiado de nombre, de operador, haberse trasladado, haber sustituido sus instrumentos o haber pasado por periodos con datos faltantes. Cada cambio es un registro con marca de tiempo.

El historial solo está disponible para la red de observación del DWD, el Servicio Meteorológico Alemán. Elige una resolución y un conjunto de datos para filtrar las estaciones y luego selecciona una o varias estaciones. Hay cinco secciones: nombre (nombres de la estación y del operador), parámetro (qué se midió, a lo largo del tiempo), dispositivo (instrumentos y métodos), geografía (ubicación y altitud) y datos faltantes (huecos en el registro).

## Ejemplo

Hamburg-Fuhlsbüttel es la estación DWD 01975: [abre su historial](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) para el resumen climático diario y lee sus secciones una por una.

## Preguntas

### ¿Por qué una estación tiene historial?

Una estación cambia a lo largo de su vida, y el historial es lo que el proveedor publica de eso. Es el lugar donde mirar cuando una serie tiene un salto que el tiempo no explica.

### ¿Qué estaciones lo tienen?

Hoy solo la red de observación del DWD publica uno. A una petición para otra red se responde que no está implementado.

### ¿Puedo leer los mismos datos desde código?

Sí. La página se los pide a la REST API, como `GET /api/history`; consulta [Historial de una estación](/docs/usage/station_history).
