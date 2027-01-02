# Diseño de AutoDrive Atlas

Decidido el 02/01/2027. La referencia es `docs/maqueta/portada.html`: ábrela en el navegador y
copia su CSS. No inventes otro estilo ni otros colores. Los textos y cifras de la maqueta son de
ejemplo: en la web salen siempre del catálogo y de la base de datos.

## Idea

Quien llega pregunta una cosa: «¿puede un coche conducir solo en mi país?». La **carretera** lo
responde de un vistazo: una banda de asfalto con la línea amarilla y los países repartidos en tres
tramos (solo pruebas, hay norma pero aún no, legal con condiciones). Es la pieza propia de la web y
solo sale en la portada. En las demás páginas la cabecera de asfalto basta para reconocerla.

## Reglas

1. **Colores:** solo los tokens de `:root` de la maqueta. El amarillo (`--pintura`) es para la línea
   de la carretera, el botón principal y los niveles 3 a 5. Nunca para texto sobre fondo claro.
2. **Letra:** Barlow para leer (17 px) y Barlow Condensed para títulos, fechas y cifras. Se sirven
   desde `app/static/fonts` (licencia OFL). Ningún texto por debajo de 15 px.
3. **Sin cajas:** ni tarjetas, ni marcos, ni fondos de color para separar. Separan el espacio y una
   línea fina. Solo llevan borde los campos y los botones.
4. **Estado de un país:** una marca y su texto, una sola vez. Nunca un punto de un color y una
   etiqueta de otro, ni un estado que se entienda solo por el color.
5. **Ancho:** `.ancho` en todas las páginas. Nada se queda en media pantalla en el ordenador.
6. **Tablas:** solo para comparar de verdad. En el móvil cada fila es un bloque con el país como
   título y dos o tres datos; nunca una lista de «etiqueta, valor» de siete líneas.
7. **Fuentes:** un enlace de texto al final de la frase, con el nombre del documento. Sin botones
   «Fuente verificada» repetidos.
8. **Idiomas:** en la página inglesa no queda ni una palabra en español, y al revés. El nombre de
   una ley puede ir en su idioma, con una frase que la explique.
9. **Claro y oscuro** según el aparato, con `light-dark()`.
10. **Sin JavaScript** todo se lee y se navega. Los menús son `<details>`.

## Menú

Países · Niveles · Accidentes · Quién responde · Calendario · Más (Coche, robotaxi o bus; Preguntas
frecuentes; Glosario) · English. Estado de las fuentes, descargas, lectura fácil y aviso legal van
en el pie. Las direcciones de las páginas no cambian.

## Página a página

| Página | Lo primero que se ve | Después |
|---|---|---|
| Portada | Pregunta, buscador y carretera | Niveles, lo próximo que cambia, accidentes del mes |
| País | La respuesta en una frase: «En España, no: solo en pruebas» | Qué puedes hacer hoy, quién responde, fechas, documentos oficiales |
| Países (mapa) | El mapa a todo el ancho con los tres tramos de la carretera como leyenda | La lista de países por tramo, con enlace a la comparativa |
| Comparativa | La tabla a todo el ancho, con la primera columna fija | Filtros en una línea encima |
| Niveles | Los seis niveles como en la portada, con más detalle | Ejemplo y qué pide la ley en cada uno |
| Accidentes | La cifra del último mes completo, grande | Gráfico por mes, tabla y descarga. Una línea: no dice quién tuvo la culpa |
| Quién responde | Según el nivel: quién responde, en tres frases | Cada país, agrupados los que tienen la misma regla |
| Calendario | Una línea de tiempo con «hoy» marcado, como «Lo próximo que cambia» | Lo que ya pasó, debajo |
| Coche, robotaxi o bus | Tres columnas a todo el ancho | En el móvil, una detrás de otra |
| Preguntas y glosario | Las preguntas como titulares | Un índice por letra solo en el glosario |
| Estado | Una frase: «Las 16 fuentes se han comprobado» | La tabla, con el mismo diseño que el resto |

## Cómo se comprueba una página

- Captura a 390, 768 y 1440 px, en claro y en oscuro, en español y en inglés. Sin desplazamiento lateral.
- A 390 px la respuesta se ve sin bajar: antes de 600 px de alto.
- Contraste AA y todo lo que se pulsa mide 44 px o más.
