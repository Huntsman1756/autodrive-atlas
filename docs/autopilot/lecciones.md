# Lecciones de este repo

- 2027-01-01 (#39): Toda consulta SQL sobre la tabla records debe filtrar por kind usando la constante REPORT_KIND de app/storage.py, que debe ser la única definición compartida (no redefinirla en otros módulos).
- 2027-01-01 (#48): Al escribir fixtures o tests que simulen datos estructurados (TopoJSON, SQL, CSV), copia los nombres de campos y columnas de la fuente real del repo, no los inventes.
- 2027-01-01 (#50): En vistas agregadas por país (sello de verificación, semáforo), calcula siempre por jurisdicción con el mismo mapeo de alias del catálogo y muestra un estado neutro o «sin dato» cuando el país no tiene entradas, nunca fechas ni conclusiones prestadas de otros países.
- 2027-01-01 (#69): En tests con constantes de configuración (listas de navegadores, proyectos, etc.), haz que generen o recorran los casos reales para que la comprobación pueda fallar; evita tests que comparen una constante consigo misma.
- 2027-01-02 (#98): Al extraer CSS de app/web.py a estilo.css, no debilites el test que vigila el contenido: recorta estilos y aserciones juntos, restaurando en el CSS todo bloque accesibilidad/UX (prefers-contrast, view-transition, colores semánticos) que el test exigía
