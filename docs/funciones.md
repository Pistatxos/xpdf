# Funciones y atajos

[← Volver al README](../README.md)

## Editar texto existente

Elige **Editar texto** (menú *Edición* o tecla `E`), haz clic en un párrafo y
escribe. xpdf detecta párrafos, alineación (izquierda, centro, derecha,
justificado), sangría e interlineado, y vuelve a componer el texto en el mismo
ancho.

- Negrita, cursiva, tamaño y color por tramos (barra de formato).
- Arrastra los **tiradores azules** de los lados para ensanchar o estrechar la
  caja. Una línea suelta crece sola en horizontal hasta el margen.
- Arrastra el **asa ✥** de la esquina superior izquierda para **mover** el
  texto a otro sitio de la página (también al añadir texto nuevo).
- `Esc` cancela; `Ctrl+Intro` o un clic fuera confirma.

### La misma letra que el original

xpdf escribe con *el propio objeto de fuente del PDF* y con sus métricas exactas
(anchos, espaciado y kerning medidos en el documento): las palabras que no
cambias quedan donde estaban y el archivo no crece.

Los PDFs solo guardan las letras que usan. Si escribes una que el documento no
contenía (por ejemplo una «ñ»), solo esa letra sale de otra fuente parecida
(la misma instalada en el sistema, o Liberation, incluida con xpdf), y la barra
de estado te dice cuáles.

## Añadir texto

Elige **Añadir texto** (`T`), haz clic en la página y escribe. En la barra de
formato eliges tipo de letra (sans, serif, mono), tamaño, color, negrita y
cursiva. Los tiradores fijan un ancho a partir del cual el texto pasa de línea.

## Imágenes

- **Seleccionar** (`V`): clic en una imagen para seleccionarla.
  - Arrastra para **moverla**; desde una esquina, **cambia el tamaño**
    (mantiene la proporción; con `Mayús`, libre).
  - `Supr` la **borra**; clic derecho → **Reemplazar imagen…** o **Borrar**.
  - Con una imagen seleccionada aparece la barra **Imagen**: **opacidad** (del
    10 al 100 %), **Traer al frente** y **Detrás del texto** (queda detrás del
    texto pero delante de los fondos de la página).
  - Solo cambia esa imagen: si el mismo logo aparece en otras páginas o
    posiciones, esas no se tocan. Un fondo sigue quedando detrás del texto.
- **Añadir imagen** (`I`): clic en la página, elige un PNG o JPG, colócala con
  el ratón y confirma con `Intro` (o un clic fuera). `Esc` cancela.
- Las fotos muy grandes se reducen a lo necesario para su tamaño en la página
  (300 ppp), para que el PDF no engorde.

## Firmar

- **Con certificado digital** (`.pfx` o `.p12`): botón **Firmar** → elige el
  certificado → dibuja el recuadro → contraseña. Se guarda una copia
  «(firmado)»; el original no se toca. Puedes añadir tu rúbrica al sello.
- **Firma dibujada:** dibújala o importa una foto en *Firma → Gestionar firmas*
  y colócala como una imagen.
- Varios certificados y rúbricas por ordenador; la contraseña se pide siempre
  y nunca se guarda.
- Los PDF ya firmados se pueden volver a firmar sin invalidar las firmas
  anteriores. Modificarlos sí las invalida: xpdf avisa antes.

Paso a paso: [docs/firma.md](firma.md).

## Páginas

- Selecciona una o varias miniaturas (`Ctrl/⌘` o `Mayús` + clic).
- **Reordenar:** arrastra las miniaturas; una línea indica dónde caerán.
- **Girar** y **borrar:** iconos de la barra, menú *Páginas* o clic derecho.
- Se conservan formularios, marcadores y enlaces internos.

## Combinar PDF

**Archivo → Combinar PDF…** (también en la barra y en la pantalla inicial), o
arrastra varios PDF a la ventana.

- Elige varios a la vez: se ponen uno detrás de otro, por orden de nombre. Para
  juntar archivos de carpetas distintas, repite **Combinar PDF…**: se añaden al final.
- Si ya tienes un documento abierto y eliges varios, puedes añadirlos a él o crear
  un PDF nuevo. Uno solo se añade directamente.
- Cada archivo tiene **su color** en las miniaturas. Al pasar el ratón se ve su
  nombre, su carpeta y la página original.
- Reordena arrastrando. Clic derecho → **Seleccionar todo «archivo»** para mover
  o borrar un archivo entero.
- Los originales no se tocan: al guardar, xpdf propone un archivo «(combinado)».
  Los colores y nombres no se guardan en el PDF.

## Abrir, guardar y reducir tamaño

- Arrastra un PDF a la ventana para abrirlo (varios, para combinarlos).
- **Guardar** nunca sobrescribe el original sin preguntar la primera vez, y no
  engorda el archivo.
- **Archivo → Reducir tamaño…** guarda una copia más ligera: sin pérdida,
  equilibrado (imágenes a 150 ppp) o máxima reducción (96 ppp).
- **Archivo → Convertir a Markdown…** crea un `.md` junto a cada PDF. Puedes
  elegir **varios a la vez** y no hace falta tener ninguno abierto. Conserva
  títulos, listas y tablas (con o sin bordes, también si siguen en la página
  siguiente); no incluye las imágenes. Usa la versión guardada en
  disco y nunca sobrescribe un `.md` que ya exista.
- **Deshacer y rehacer** funcionan con todo, incluso después de guardar.

## Atajos

| Acción | Atajo |
|---|---|
| Abrir · Guardar · Guardar como | Ctrl/⌘ + O · S · Mayús+S |
| Deshacer · Rehacer | Ctrl/⌘ + Z · Mayús+Z |
| Seleccionar · Editar texto · Añadir texto · Imagen | V · E · T · I |
| Borrar imagen seleccionada | Supr |
| Negrita · Cursiva (editando) | Ctrl/⌘ + B · I |
| Confirmar · Cancelar edición | Ctrl+Intro (o clic fuera) · Esc |
| Girar página izquierda · derecha | Ctrl/⌘ + L · R |
| Borrar páginas | Supr (en las miniaturas) |
| Zoom · Ajustar al ancho · Tamaño real | Ctrl/⌘ + / − · Ctrl/⌘ + 0 · Ctrl/⌘ + 1 |
