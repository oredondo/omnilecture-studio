---
name: organizar-apuntes-eir
description: >-
  Organiza, fusiona y maqueta apuntes EIR (archivos _apuntes_EIR.md, dictados _dictado.md,
  PDFs de clase y presentaciones) en un único documento Markdown consolidado compatible con
  Obsidian y el compilador PDF: encabezados limpios, tablas Markdown nativas, listas verticales,
  callouts de Obsidian, notas de discrepancia e imágenes integradas.
  Activar cuando el usuario pida organizar apuntes, fusionar documentos/dictados, pasar contenido
  a formato tabla, integrar PDFs o imágenes en apuntes EIR, o rehacer secciones.
---

# Organización y Consolidación de Apuntes EIR

Esta skill define el estándar de estructura, maquetación visual en **Markdown nativo (Obsidian + PDF)** y fusión sin duplicados para los documentos de estudio EIR del proyecto.

## 1. Reglas de Seguridad y Archivo Único

1. **No modificar fuentes originales:** Nunca editar los archivos fuente en `apuntes/`, `_dictado.md` ni `regenerados/`. Trabajar sobre el documento consolidado de destino (o en borrador `scratch/` y copiar al destino si está fuera del workspace).
2. **Un único documento consolidado:** Si existen copias antiguas o duplicadas del documento principal en la carpeta destino, comprobar con `diff` que todo su contenido esté en el principal y eliminar el duplicado obsoleto para evitar confusiones.
3. **Cero duplicación:** Antes de añadir contenido nuevo (de un dictado, apunte regenerado o PDF), revisar la sección correspondiente del documento principal e incorporar solo los datos nuevos o de mayor precisión en el apartado/tabla adecuada.
4. **Respeto a los datos y notas de discrepancia:** Si un dictado, OCR o apunte contiene una posible errata o contradicción respecto a guías oficiales o al resto del tema, conservar el dato original y añadir una nota breve entre paréntesis en cursiva, p. ej. `*(nota: ...)*` (salvo que el usuario pida explícitamente eliminar notas correctoras).

## 2. Estructura Markdown Nativa (Sin Tablas HTML)

Para garantizar fluidez total en **Obsidian** (*Live Preview* y *Reading View*) y una maquetación óptima en el **compilador PDF** ([html_generator.py](pipeline/pdf_compiler/html_generator.py)):

- **PROHIBIDO usar tablas HTML (`<table>...</table>`), intratablas anidadas dentro de celdas Markdown o estilos inline (`<div style="...">`, `style="..."`).**
- **Sin intratablas (evitar scroll horizontal):** Nunca anidar `<table>...</table>` dentro de una celda de tabla Markdown porque provoca scroll horizontal en Obsidian. Extraer cualquier subtabla a un subapartado (`###` / `####`) con tabla Markdown nativa o resumirla en viñetas dentro de la celda.
- **Secciones y subapartados:** Estructurar cada tema con `## N. Título de Sección` y `### N.M. Subapartado` (o `####` si se precisa un tercer nivel).
- **Tablas Markdown estándar (GFM):** Usar `| Columna 1 | Columna 2 |` con alineación `| :--- | :--- |` siempre que haya comparativas, clasificaciones, franjas de edad, escalas, fármacos, patologías o criterios diagnósticos.
  - Las tablas compactas de 2 columnas fluyen dentro de las columnas del PDF.
  - Las tablas de 3 o más columnas se expanden automáticamente a ancho completo en el PDF.
  - Si una celda necesita múltiples puntos breves dentro de una tabla Markdown, usar `;` o `<br>` con moderación (evitar párrafos extensos dentro de celdas).

## 3. Formato Visual de Listas y Callouts

Evitar párrafos densos con enumeraciones separadas por comas. Usar siempre listas verticales Markdown y Callouts de Obsidian:

- **Nivel 1:** `- **Concepto clave:** explicación concisa.`
- **Nivel 2:** `  - **Subpunto:** detalle.`
- **Nivel 3:** `    - Matiz o ejemplo.`
- Destacar palabras clave en **negrita** (`**...**`), trampas o preguntas repetidas con `★★` / `★`, y reglas mnemotécnicas en cursiva (`*Mnemotecnia: ...*`).
- **Callouts estilo Obsidian** (el compilador PDF los transforma en tarjetas visuales):
  - `> [!IMPORTANT]` para conceptos clave EIR (`★★`), criterios diagnósticos críticos o reglas de oro.
  - `> [!WARNING]` o `> [!CAUTION]` para contraindicaciones y errores frecuentes.
  - `> [!TIP]` para mnemotecnias y trucos de examen.
  - `> [!NOTE]` para aclaraciones fisiopatológicas o notas de discrepancia extensas.

## 4. Integración de Imágenes y Compatibilidad PDF

1. **Ubicación:** Guardar las imágenes en una subcarpeta relativa `imagenes/` junto al `.md` consolidado e insertarlas con sintaxis Markdown:
   ```markdown
   ![Descripción de la imagen](imagenes/figXX_nombre.png)
   ```
2. **Ahorro de espacio vertical:** Cuando varias imágenes pertenezcan al mismo bloque, colocarlas lado a lado en una tabla Markdown sin encabezados visibles o de 1 fila:
   ```markdown
   | Imagen 1 | Imagen 2 |
   | :---: | :---: |
   | ![Desc 1](imagenes/fig1.png) | ![Desc 2](imagenes/fig2.png) |
   ```
3. **Compilación a PDF:** El compilador del proyecto ([compiler.py](pipeline/pdf_compiler/compiler.py) y [html_generator.py](pipeline/pdf_compiler/html_generator.py)) resuelve automáticamente las rutas relativas `imagenes/...` a URIs `file:///` y guarda el PDF en la misma carpeta que el `.md`.

## 5. Flujo de Trabajo al Integrar Nuevo Material

1. **Identificar fuente y destino:** Leer el nuevo archivo (`_dictado.md`, `_apuntes_EIR.md` o PDF) y localizar las secciones afectadas en el documento principal.
2. **Planificar inserción sin duplicar:** Mapear cada dato nuevo a su sección, subapartado o tabla Markdown correspondiente.
3. **Editar de forma incremental:** Aplicar ediciones precisas con `edit_file` respetando la jerarquía de encabezados, viñetas, callouts y tablas Markdown.
4. **Verificar integridad antes de responder:**
   - Comprobar que **no** se han introducido etiquetas `<table>` ni `<div>`:
     ```bash
     grep -c "<table" "<archivo.md>"
     ```
   - Comprobar que todas las imágenes `imagenes/` existen en la carpeta correspondiente.
   - Confirmar que no quedan archivos `.md` duplicados ni notas omitidas.
