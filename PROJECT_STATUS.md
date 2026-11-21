# DEXTER FUSION STUDIO — ESTADO VERIFICABLE

## Meta
Editor audiovisual Windows de nivel profesional. El sistema aún NO es equivalente a Premiere, CapCut, After Effects o Higgsfield Katana. Prohibido presentar prototipos como producto final.

## Base de producción actual (`main`)
- Interfaz Qt/PySide6, proyecto editable, reproducción del archivo fuente y timeline visual con V1/A1.
- Herramientas de cortar, reordenar, recortar, undo/redo, 17 efectos FFmpeg, subtítulos, exportación MP4 y Director Creativo de intros independientes.
- Compilación portátil Windows mediante GitHub Actions. Las pruebas automáticas validan arranque de GUI y render; instalación en hardware del usuario pendiente.

## Cambio incorporado a main: pull request #11 (commit 0ff9445)
- Capas V2 de imágenes con tamaño, posición, transparencia y duración.
- Pistas A3 de música con duración, comienzo, recorte, volumen y mezcla real con el audio de V1/A1.
- Línea de tiempo Qt muestra imágenes y audio exportables, con edición de parámetros desde inspector.
- Selección de las capas por clic sobre sus bloques.
- Modo para ver y escuchar el MP4 final después de exportar; no es reproducción de composición en vivo.
- Capas persistidas en JSON, validación estricta y operaciones undo/redo.
- Pruebas sintéticas que confirman cambios en píxeles y presencia de tonos audio separados.

## Límites confirmados
- Envolvente de ganancia A3 (pieza minero-programador-estudios `fusion-a3-gain-envelope`, 19 nov 2026): cada pista de música admite `gain_envelope` con 2–32 keyframes (t desde el inicio de la capa, ganancia 0–2, interpolación lineal) que el render aplica de verdad vía `volume=…:eval=frame`; un fade es una envolvente desde 0. Sin envolvente, la ganancia fija anterior no cambia.
- Todavía no admite varios videos independientes en V1/V2, transiciones complejas entre archivos diferentes ni keyframes de efecto.
- Ondas reales por pista A3 (pieza minero-programador-estudios `fusion-a3-waveform`, 19 nov 2026): cada pista de música decodifica su propio fragmento (source_start/duración) con FFmpeg vía `fusion/waveform.py` y el timeline Qt la dibuja dentro de su bloque, con la amplitud escalada por la ganancia efectiva (fija o envolvente). Sin mezcla de audio de nivel DAW todavía.
- Medidores de audio por pista A3 (pieza minero-programador-estudios `fusion-audio-meters`, 19 nov 2026): cada pista mide pico/RMS en dBFS por ventana sobre su propio fragmento vía `fusion/audio_meters.py`, post-ganancia (fija o envolvente) — una ganancia sobre el margen reporta clipping, no se capa — y el timeline Qt pinta la barra de pico con zona (verde/amarilla/roja) bajo la onda. Es medición del fragmento, no un medidor en vivo durante la reproducción.
- Fades por pista A3 (pieza minero-programador-estudios `fusion-a3-fades`, 19 nov 2026): cada pista de música admite `fade_in`/`fade_out` en segundos (0 por defecto; cada uno ≤ duración y la suma ≤ duración, validado antes de renderizar) que multiplican la ganancia efectiva — fija o de envolvente — en el render real vía `volume=…:eval=frame`; la onda y los medidores usan la misma ganancia efectiva con fades (`layer_gain_at`) y el editor Qt los edita junto al volumen. Sin fades, el filtro y el nivel son exactamente los de antes.
- Curvas de fade por pista A3 (pieza minero-programador-estudios `fusion-a3-fade-curves`, 20 nov 2026): cada fade admite `fade_in_curve`/`fade_out_curve` (`linear` por defecto — factor y expresión idénticos a los de antes —, `exponential` = p², `logarithmic` = √p, `smooth` = smoothstep), validadas antes de renderizar (un nombre desconocido se rechaza, no se ignora); el render real, la onda y los medidores comparten la misma ganancia efectiva curvada vía `layer_gain_at`, y el editor Qt las elige con desplegables junto a los fades.
- Panorámica estéreo por pista A3 (pieza minero-programador-estudios `fusion-a3-pan`, 20 nov 2026): cada pista de música admite `pan` (−1 izquierda · 0 centro por defecto · +1 derecha, ley de balance: el centro mantiene ambos canales a 1,0 y sin `pan` la cadena es idéntica a la de antes) que el render real aplica vía el filtro `pan` de FFmpeg tras el volumen; un valor fuera de rango se rechaza antes de renderizar y el editor Qt lo edita junto al volumen. La onda y los medidores siguen midiendo el fragmento en mono, pre-panorámica, como ya hacían.
- Automatización de panorámica por pista A3 (pieza minero-programador-estudios `fusion-a3-pan-envelope`, 20 nov 2026): cada pista de música admite `pan_envelope` con 2–32 keyframes (t desde el inicio de la capa, pan −1..1, interpolación lineal) que SUSTITUYE al `pan` fijo a lo largo del tiempo; como el filtro `pan` de FFmpeg no varía por fotograma, el render separa los canales estéreo, aplica a cada uno su ganancia de la misma ley de balance como expresión `volume=…:eval=frame` y los vuelve a unir antes del retardo de la capa. Sin envolvente, la cadena es exactamente la de antes. La onda y los medidores siguen midiendo el fragmento en mono, pre-panorámica, como ya hacían.
- Curvas de envolvente de ganancia por pista A3 (pieza minero-programador-estudios `fusion-a3-gain-envelope-curves`, 20 nov 2026): cada pista de música admite `gain_envelope_curve` (`linear` por defecto — interpolación, expresión y render idénticos a los de antes —, `exponential`, `logarithmic`, `smooth`, la misma familia que las curvas de fade) que da forma al progreso 0–1 de cada tramo de su `gain_envelope` en el render real, la onda y los medidores vía la misma ganancia efectiva (`layer_gain_at`); los keyframes conservan su valor exacto en los extremos de cada tramo con cualquier curva, un nombre desconocido se rechaza antes de renderizar y el editor Qt la elige con un desplegable junto a las curvas de fade. Sin envolvente, la curva no cambia nada.
- Curvas de envolvente de panorámica por pista A3 (pieza minero-programador-estudios `fusion-a3-pan-envelope-curves`, 20 nov 2026): cada pista de música admite `pan_envelope_curve` (`linear` por defecto — interpolación, expresión y render idénticos a los de antes —, `exponential`, `logarithmic`, `smooth`, la misma familia que las curvas de fade y de envolvente de ganancia) que da forma al progreso 0–1 de cada tramo de su `pan_envelope` en el render real y en `layer_pan_at`; los keyframes conservan su valor exacto en los extremos de cada tramo con cualquier curva, un nombre desconocido se rechaza antes de renderizar y el editor Qt la elige con un desplegable junto a las demás curvas. Sin envolvente, la curva no cambia nada.
- Fades por capa de imagen V2 (pieza minero-programador-estudios `fusion-v2-image-fades`, 20 nov 2026): cada overlay admite `fade_in`/`fade_out` en segundos (0 por defecto; cada uno ≤ duración de la capa y la suma ≤ duración, validado antes de renderizar) con `fade_in_curve`/`fade_out_curve` de la misma familia que los fades A3 (`linear` por defecto — cadena de render idéntica a la de antes —, `exponential`, `logarithmic`, `smooth`); el render real multiplica el alfa por fotograma vía `geq` con la expresión curvada en tiempo absoluto (el filtro `fade` de FFmpeg es solo lineal) y `layer_opacity_at` da la misma opacidad efectiva para vista previa; el editor Qt los edita junto a la opacidad. Sin fades, la cadena y los píxeles son exactamente los de antes.
- Envolvente de opacidad por capa de imagen V2 (pieza minero-programador-estudios `fusion-v2-opacity-envelope`, 21 nov 2026): cada overlay admite `opacity_envelope` con 2–32 keyframes (t desde el inicio de la capa, opacidad 0–1, interpolación lineal) que SUSTITUYE a la opacidad fija a lo largo del tiempo; el render la aplica de verdad multiplicando el alfa por fotograma vía `geq` con la expresión por tramos en tiempo absoluto (combinable con los fades: envolvente × factor de fade), y `layer_opacity_at` da la misma opacidad efectiva para vista previa. Sin envolvente, la cadena de render es exactamente la de antes y la clave ni aparece en el proyecto.
- Vista compuesta disponible después de renderizar, NO en vivo.
- Detección multimodal IA de escenas de Free Fire, motion tracking, máscara y composición 3D pendientes.
- Solo archivos locales; el repositorio de GitHub es público. No subir grabaciones, datos personales ni claves al código.

## Aprobación de funcionalidades
1. Código y pruebas automatizadas pertinentes.
2. MP4 real con mediciones de imagen y sonido para cambios de composición.
3. Captura auténtica de ventana Qt en ejecución (no ilustración IA).
4. ZIP Windows con EXE y prueba de arranque completada en CI.
5. Documentación actualizada y degradación segura ante medios faltantes.

## Continuidad
Consultar `NEXT_TASK.md`, `docs/WORKSPACE_QT.md`, el PR #11 (integrado) y el issue #10 antes de empezar nuevas funcionalidades. Todo avance debe citar commit, resultado de prueba y limitaciones.
