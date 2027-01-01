# Guía para Agentes AI: MAMEXrd (MAMEP S E X Edition)

Bienvenido a **MAMEXrd**. Este proyecto es un *frontend* moderno, nativo, ligero y altamente portable para MAME, desarrollado en Python 3 con PyQt6 y SQLite.

## 1. Principios Sagrados del Proyecto

1. **Portabilidad Relativa Estricta:**
   - MAMEXrd se ejecuta en la raíz de MAME (`mame.exe`).
   - NUNCA codificar rutas absolutas (como `C:\MAME\` o `E:\asdf\`).
   - Usar SIEMPRE `utils/path_helper.py` o `pathlib.Path.cwd()` para la localización de archivos y carpetas (`roms/`, `snap/`, `titles/`, `ini/`, etc.).

2. **REGLA DE ORO DE PRODUCCIÓN (READ-ONLY EN ENTORNO EXTERNO):**
   - El directorio `E:\asdf\MAME 0.27\` es el entorno de **producción del usuario**.
   - **SOLO LECTURA:** Ningún agente ni proceso automático puede crear, modificar ni borrar nada en esa ruta.
   - Cualquier archivo generado (caché, logs, BD) debe crearse exclusivamente en el directorio de trabajo local de MAMEXrd.

3. **Fluidez de UI No Bloqueante (60 FPS):**
   - NUNCA realizar operaciones de I/O pesadas (escaneo de ROMs, parseo de XML/DATs grandes, lecturas intensivas de disco) en el hilo principal de la interfaz (`GUI Thread`).
   - Usar siempre `QThread`, `QThreadPool` o `QProcess` para mantener la interfaz 100% responsiva.
   - Usar `QAbstractTableModel` y `QTableView` para renderizado virtualizado de la lista de juegos.

4. **Robustez e Integridad del Stack:**
   - GUI: **PyQt6** (Evitar tecnologías web/Electron).
   - DB: **SQLite3** (`mame_cache.db`).
   - Invocación Backend: **`QProcess`**.

---

## 2. Estructura de Directorios del Código Fuente

```text
MAMEXrd/
├── main.py                    # Punto de entrada (tema, logging, diálogo de fallos)
├── requirements.txt           # Dependencias de ejecución (PyQt6)
├── requirements-dev.txt       # Herramientas de desarrollo: Nuitka y pyflakes
├── AGENTS.md                  # Reglas e instrucciones para Agentes AI
├── README.md / CHANGES.md     # Documentación de usuario (inglés) y registro de cambios (español)
├── core/                      # Lógica de negocio y backend, sin widgets
│   ├── mame_runner.py         # QProcess de mame.exe (una sola instancia a la vez)
│   ├── rom_scanner.py         # Escaneo de roms/ en segundo plano
│   ├── rom_verifier.py        # mame -verifyroms por lotes sobre los juegos candidatos (lo lanza F6), cancelable
│   ├── romset_importer.py     # Importación del catálogo (-listxml) a SQLite
│   ├── search_query.py        # Parser de búsqueda avanzada (campo:valor) y sugerencias
│   ├── screen_info.py         # Resolución de pantalla de una ROM, en segundo plano
│   ├── game_loader.py         # Carga del catálogo completo en segundo plano (QRunnable)
│   ├── library.py             # Categorías del Folder List: definición única y filtrado (sin Qt)
│   ├── dat_parser.py          # history.dat / mameinfo.dat
│   ├── image_loader.py        # Carga y escalado de imágenes fuera del hilo gráfico
│   ├── favorites_file.py      # Lectura/escritura de folders/Favorites.ini
│   ├── favorites_sync.py      # Sincronización BD <-> Favorites.ini
│   └── ini_base.py, mame_ini_manager.py, game_ini_manager.py  # mame.ini e ini/<rom>.ini
├── database/
│   └── db_manager.py          # mame_cache.db (SQLite)
├── ui/                        # Componentes PyQt6
│   ├── main_window.py         # Ventana principal y coordinación
│   ├── library_actions.py     # Mixin de MainWindow: escaneo (F5), verificación (F6) e importación del catálogo
│   ├── game_table.py          # Tabla virtualizada (modelo + vista)
│   ├── game_grid.py           # Vista de cuadrícula con miniaturas
│   ├── folder_dock.py         # Árbol de carpetas/categorías
│   ├── media_dock.py          # Snap, Title, Marquee, History
│   ├── search_bar.py          # Barra de búsqueda con menú de filtros
│   ├── settings_dialog.py, game_settings_dialog.py  # Opciones de MAME y por juego
│   ├── shortcuts_dialog.py, about_dialog.py, crash_dialog.py, ...  # Diálogos
│   └── styles.py              # Temas
├── utils/                     # path_helper, config_manager, logger, version, game_regions, game_state, lru_cache, i18n
├── scripts/                   # bump_version.py y package_release.py
├── tests/                     # Suite unittest (Qt offscreen)
└── .github/workflows/         # tests.yml (pyflakes + tests) y release.yml
```

---

## 3. Normas de Estilo y Código

* **Python 3.10+**: Usar `type hints` explícitos en funciones y métodos.
* **Separación de Capas**: La interfaz de usuario (`ui/`) no debe ejecutar consultas SQL directas ni invocar subprocessos; debe comunicarse a través del controlador/gestor (`core/` y `database/`).
* **Manejo de Excepciones**: Capturar errores con try-except explícitos y loguear mensajes comprensibles sin crash de la app.
* **Pruebas**: viven en `tests/` (`unittest`, Qt en modo `offscreen`). Ejecutarlas antes de cada commit con `python -m unittest discover -s tests` y `python -m pyflakes core ui utils database main.py scripts tests` (CI hace ambas). Toda función nueva debe añadir su prueba.

## 4. Control de Versiones (Git)

* **Prohibido por defecto:** Ningún agente puede ejecutar `git commit`, `git push` ni `git merge` (ni operaciones equivalentes como `git rebase` sobre ramas compartidas) por iniciativa propia.
* **Solo bajo petición explícita:** Estas acciones únicamente se ejecutan cuando el usuario lo pide claramente en el mensaje actual (ej. "haz commit", "sube los cambios", "mergea dev a main").
* Cambios locales (editar archivos, `git add`, crear ramas nuevas sin publicarlas) sí están permitidos como parte normal del trabajo, pero commit/push/merge siempre requieren instrucción explícita del usuario.

## 5. Releases

* Los releases (zips distribuibles) se generan con `scripts/package_release.py`, que empaqueta el `.exe` autocontenido compilado con Nuitka `--onefile` (`build/MAMEXrd.exe`) junto a `LICENSE` en `MAMEXrd-v{version}-win64.zip`. El ejecutable incluye Python, Qt y sus DLLs, por lo que puede colocarse junto a `mame.exe` sin archivos de runtime adicionales.
* La versión se lee automáticamente de `MAMEXRD_VERSION` en `utils/version.py` (fuente única: título de la ventana, About, nombre del zip y metadatos del `.exe`). Para subirla usar `python scripts/bump_version.py X.Y`, completar la sección nueva de `CHANGES.md` y ejecutar `python scripts/package_release.py --build` (compila y empaqueta; se niega a continuar si falta la sección en `CHANGES.md`).
* Antes de empaquetar hay que compilar el `.exe` con el comando de Nuitka (ver `BUILD_CMD` dentro del propio script).

