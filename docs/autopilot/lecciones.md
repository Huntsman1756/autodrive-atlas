# Lecciones de este repo

- 2027-01-01 (#39): Toda consulta SQL sobre la tabla records debe filtrar por kind usando la constante REPORT_KIND de app/storage.py, que debe ser la única definición compartida (no redefinirla en otros módulos).
- 2027-01-01 (#48): Al escribir fixtures o tests que simulen datos estructurados (TopoJSON, SQL, CSV), copia los nombres de campos y columnas de la fuente real del repo, no los inventes.
