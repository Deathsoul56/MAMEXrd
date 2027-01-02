# Changelog

## v0.4 (2026-12-31)

- Búsqueda avanzada: filtros por campo (`year:1990-1995`, `mfr:capcom`, `region:usa`, `status:working`, `clone:no`, `verified:bad`, `played:yes`...), frases entre comillas y negación con `-`. Con doble clic en la barra de búsqueda se despliega la lista de filtros; la sintaxis también sale en el tooltip y en Help > Keyboard Shortcuts & Search Syntax (F1).
- Estadísticas de uso: columnas **Last Played** y **Play Time** (ocultas por defecto) y carpetas Recently Played (las 20 últimas) y Never Played.
- Verificación fina de ROMs con `mame -verifyroms`, con atajo propio, F6 (cancelable pulsando F6 de nuevo): la columna **Verified** muestra Good / Best available / Bad y hay carpetas por resultado.
- Vista de cuadrícula con las capturas de pantalla (View > Grid View, Ctrl+G) y opción para ocultar clones (Ctrl+H); ambas se recuerdan entre sesiones.
- Atajos documentados: Ctrl+F (buscar), Ctrl+H, Ctrl+G, Ctrl+1/Ctrl+2, Ctrl+Q, F1, F5, F6.
- Registro de actividad en `logs/mamexrd.log` (rotativo) y diálogo de error con acceso al log en caso de fallo inesperado.
- El escaneo de ROMs informa de errores (carpeta `roms/` ausente, fallos de base de datos) en lugar de mostrar "0 ROMs" en silencio y revierte la transacción.
- Los combos de configuración del core ya no son editables (solo valores válidos).
- Al cambiar de categoría con texto en la barra de búsqueda, el filtro se mantiene aplicado.
- Suite de pruebas automatizadas en `tests/` y workflow de GitHub Actions que las ejecuta; el release publica las notas desde este archivo.
- Los juegos sin fabricante se muestran como "Unknown".
- **F5 escanea y F6 verifica.** F5 solo revisa `roms/` (instantáneo) y F6 lanza `mame -verifyroms` en segundo plano, solo sobre los juegos que pueden existir (los que tienen archivo propio y los clones cuyo padre está presente): unos 20 s para una colección de cientos de juegos, frente a los 3,5 minutos de verificar todo el catálogo. F6 de nuevo cancela una verificación en curso (se conservan los resultados parciales). Un fallo de la verificación se avisa en la barra de estado, sin diálogo. La barra de herramientas tiene los botones SCAN ROMS y VERIFY ROMS.
- Clones que MAME ejecuta con el zip de su padre (sin zip propio): ya no aparecen como "No". Tras la verificación (F6), los que MAME da por Good o Best available se muestran en verde, no entran en *Available Arcades* y tienen su propia carpeta, **Available Arcades (With Clones)**, justo debajo; tampoco cuentan como *Unavailable*. El escaneo solo ve archivos y no adivina: decide MAME. Nuevo filtro `playable:yes|no`; `available:` sigue significando "archivo propio".
- Corrección: la ruta de `mame.exe` elegida en el primer arranque ya no se pierde al guardar otras preferencias (la configuración se escribe clave a clave sin pisar lo guardado por otra parte de la app).
- Corrección: el contador de partidas solo sube cuando MAME arrancó de verdad, y no se puede lanzar un segundo juego mientras MAME sigue abierto.
- Corrección: tras escanear las ROMs, la vista de cuadrícula vuelve a buscar las capturas que faltaban.
- "Settings for <rom>" ya no congela la ventana hasta 10 s: la resolución de la pantalla se consulta en segundo plano.
- Limpieza: eliminado código sin uso (panel de medios antiguo, analizador de `-listxml` sustituido por el importador, scripts de desarrollo, traducciones no usadas) y las entradas del menú contextual que no hacían nada (Clean Up, Audit, Memcard). Se quita la dependencia Pillow; las herramientas de desarrollo pasan a `requirements-dev.txt` y CI ejecuta pyflakes.
- Rendimiento con catálogos de 43.000 juegos: la ventana aparece en ~0,4 s y el catálogo se carga en segundo plano ("Loading games..."); marcar/desmarcar un favorito pasa de ~2,3 s a ~30 ms (ya no recarga todo); el árbol de la tabla, las regiones por título y la caché de iconos (ahora acotada) dejan de hacer búsquedas lineales.
- Mantenimiento interno: las categorías del Folder List (nombres, filtros y etiquetas) viven en un solo módulo (`core/library.py`) en vez de repetirse entre el árbol y la ventana; las tres cachés de imágenes comparten una misma implementación LRU (`utils/lru_cache.py`); el flujo de escaneo/verificación/importación sale de `main_window.py` a `ui/library_actions.py`. Sin cambios de comportamiento.
- La columna **ROM** vuelve a ser solo Yes/No (disponible o no, incluidos los clones que usan el zip del padre) y el resultado de MAME pasa a una columna propia, **Verified** (Good / Best available / Bad, vacía si no se ha verificado), ordenable y con color. Quien ya tenía una disposición de columnas guardada la conserva: la nueva columna se inserta sin mover anchos ni columnas ocultas.
- Corregido: tras añadir una ROM, el primer F5 la dejaba en gris (el icono se cacheaba con los datos viejos mientras la carga asíncrona seguía en curso) y hacía falta pulsarlo otra vez. Ahora los iconos y miniaturas se descartan cuando llega el catálogo recargado.

## v0.3 (2026-12-26)

- Rendimiento: búsqueda y selección con debounce, iconos y medios cargados en segundo plano con caché acotada, índice de `history.dat`/`mameinfo.dat` persistido en SQLite e importación en streaming de `-listxml`.
- El catálogo se reimporta solo cuando cambia el ejecutable de MAME (huella del core).
- Favoritos portables: sincronización con `folders/Favorites.ini`, diálogo de conflictos (combinar / usar Favorites.ini / mantener la lista de MAMEXrd / decidir después), copias de seguridad y recuperación ante archivos inválidos.
- Nueva columna **Region** (con regiones múltiples), carpeta de Regiones en el Folder List y navegación con las flechas del teclado.
- Columnas redimensionables con anchuras persistentes, alineación coherente y guías punteadas sutiles.
- Los juegos padre desplegados/contraídos se recuerdan entre sesiones.
- F5 (Audit) muestra una animación de progreso y ignora pulsaciones repetidas mientras escanea.
- Sistema de temas (Options > Theme) y tema oscuro unificado entre Windows 10 y 11.
- El filtro Year lista todos los años del catálogo (antes solo mostraba los 30 más recientes).
- Botón circular "X" en la barra de búsqueda para borrar el texto.
- Clic derecho en el encabezado para mostrar/ocultar columnas (excepto Description); se recuerdan entre sesiones.
- Todos los textos de la interfaz y los mensajes de error en inglés.
- Ejecutable único `MAMEXrd.exe` (Nuitka `--onefile`), sin DLLs sueltas.
- El título de la ventana muestra la versión de MAMEXrd y la de MAME detectada; la versión sale de un único archivo (`utils/version.py`) y `scripts/bump_version.py` + `package_release.py --build` automatizan el release.

## v0.2 (2026-09-26)

- Detección automática de `mame.exe` mejorada, con opción de reconfigurar la ruta manualmente.
- Limpieza automática de entradas obsoletas en la base de datos al re-escanear (juegos/carpetas que ya no reporta el core de MAME).
- Lanzar el juego seleccionado con Enter desde la tabla.
- Buscar al presionar Enter en la barra de búsqueda.
- El panel Title/Media recuerda la última pestaña activa entre sesiones.

## v0.1 (2026-08-31)

Primer release de MAMEXrd.

- Tabla de juegos virtualizada con caché local en SQLite (`mame_cache.db`).
- Árbol de carpetas/categorías (favoritos, fabricante, año, estado del driver).
- Panel de medios con vista previa de Snapshot, Title, Marquee, Flyer, Cabinet, Control Panel y PCB.
- Configuración global de MAME (`mame.ini`, `ui.ini`, `plugin.ini`) desde una interfaz con pestañas.
- Configuración por juego con overrides individuales en `ini/<rom>.ini`.
- Escaneo de ROMs en segundo plano sin bloquear la interfaz.
- Diálogo de primer arranque para localizar `mame.exe` cuando no se detecta automáticamente.
- Diálogo "Acerca de" e interfaz completamente en inglés.
- Icono de la aplicación embebido en el ejecutable, independiente de archivos externos.
