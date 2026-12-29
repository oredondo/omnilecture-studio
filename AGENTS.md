# AGENTS.md — Reglas de Formato y Maquetación de Apuntes EIR

Este repositorio contiene herramientas de transcripción, procesamiento y compilación a PDF de apuntes EIR, así como la skill [organizar-apuntes-eir](.agents/skills/organizar-apuntes-eir/SKILL.md).

## Regla Principal: Markdown Nativo Compatible con Obsidian y PDF

Al generar, consolidar o modificar archivos `.md` de apuntes EIR:

1. **PROHIBIDO usar tablas HTML (`<table>...</table>`), intratablas anidadas dentro de celdas Markdown o estilos inline (`<div style="...">`, `style="..."`).**
   - Las tablas principales, secciones y listas deben escribirse en **Markdown nativo estándar**.
   - **Sin intratablas (evitar scroll horizontal):** **Nunca anidar etiquetas `<table>...</table>` dentro de una celda de tabla Markdown**, ya que generan barras de scroll horizontal en Obsidian y rompen la lectura fluida. Si una celda requiere una subtabla o clasificación interna, **extraerla a un subapartado (`###` / `####`) con una tabla Markdown nativa** o **convertirla en viñetas concisas** dentro de la celda.

2. **Usar siempre Markdown nativo estándar:**
   - **Secciones y subapartados:** `## N. Título` y `### N.M. Subapartado` (en lugar de filas de tabla HTML envolviendo toda la sección).
   - **Tablas comparativas y clasificaciones:** Tablas Markdown estándar (`| Columna 1 | Columna 2 |`) con separador `| :--- | :--- |`. Cuando una tabla supere 3–4 columnas o tenga mucho texto, dividirla en subapartados `###` / `####` + tablas compactas o listas (nunca en intratablas HTML).
   - **Listas verticales:** Usar viñetas Markdown (`- **Concepto clave:** explicación.`) con sangría de 2 espacios (`  - **Subpunto:** detalle.`) en lugar de `<br>` y `&nbsp;`.
   - **Callouts estilo Obsidian:** Usar `> [!IMPORTANT]`, `> [!WARNING]`, `> [!NOTE]`, `> [!TIP]` y `> [!CAUTION]` para trampas EIR (`★★`), mnemotecnias, contraindicaciones y notas clínicas destacadas. `html_generator.py` los convierte automáticamente en tarjetas estilizadas en el PDF.
   - **Imágenes:** Usar sintaxis Markdown `![Descripción](imagenes/archivo.png)` (o tabla Markdown de 1 fila si van lado a lado) dentro de la carpeta relativa `imagenes/`.

3. **Integridad de fuentes y cero duplicación:**
   - Nunca modificar los archivos fuente originales (`_dictado.md`, `_apuntes_EIR.md`, `regenerados/`). Trabajar siempre sobre el documento consolidado de la asignatura.
   - Fusionar sin duplicar información y conservar posibles erratas o discrepancias entre fuentes mediante nota breve en cursiva `*(nota: ...)*`.

## Control de Versiones (Commits)

- **Hacer commits al realizar cambios:** Cada vez que se completen cambios en el código, prompts, skills o configuración del repositorio, crear un commit descriptivo tras verificar los tests afectados.
- **Revisión obligatoria de credenciales:** Antes de hacer `git add` / `git commit`, comprobar con `git status` y `git diff` que **no se incluye `pipeline_config.py`**, archivos `.env`, ni ninguna clave API, token o contraseña (`sk-...`, `API_KEY`, etc.).
