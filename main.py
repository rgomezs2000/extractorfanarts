"""Punto de entrada de Imaginteca (aplicación de escritorio).

Opciones de línea de comandos:

    --selftest                   comprueba el entorno y sale (genera selftest.txt)
    --seguridad                  comprueba el endurecimiento de seguridad y sale
    --version                    muestra la versión
    --dependencias               estado de Python, paquetes esenciales y motores de IA
    --comprobar-actualizacion    dice si hay versión nueva (no instala nada)
    --actualizar                 descarga, verifica e instala la versión nueva
                                 (reemplazo limpio y reinicio del programa)
"""
from __future__ import annotations

import sys
from pathlib import Path


def _preparar_rutas() -> None:
    """Permite ejecutar con las dependencias de ./vendor (dev y empaquetado)."""
    candidatos = []
    if getattr(sys, "frozen", False):  # ejecutable PyInstaller
        candidatos.append(Path(sys.executable).resolve().parent / "vendor")
        interior = getattr(sys, "_MEIPASS", None)
        if interior:
            candidatos.append(Path(interior) / "vendor")
    candidatos.append(Path(__file__).resolve().parent / "vendor")
    for ruta in candidatos:
        if ruta.is_dir() and str(ruta) not in sys.path:
            sys.path.insert(0, str(ruta))


_preparar_rutas()

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config  # noqa: E402
from app.consola import asegurar_consola, consola_propia, pausa_final  # noqa: E402
from app.controllers.main_controller import MainController  # noqa: E402
from app.icono import aplicar_icono, configurar_app_user_model_id  # noqa: E402
from app.logging_setup import setup_logging  # noqa: E402
from app.views.main_window import MainWindow  # noqa: E402


def selftest() -> int:
    """Comprueba que el empaquetado tiene todo lo necesario (sin abrir la ventana).

    Guarda el informe en `selftest.txt` junto al ejecutable (útil con --windowed,
    donde no hay consola) y también lo imprime si hay consola.
    """
    asegurar_consola()          # en el .exe, abre la consola para poder leer el informe
    logger = setup_logging()
    lineas: list[str] = []

    def decir(texto: str = "") -> None:
        lineas.append(texto)
        try:
            print(texto)
        except Exception:  # noqa: BLE001
            pass

    # Windows: identificador propio (barra de tareas con NUESTRO icono)
    from app.icono import configurar_app_user_model_id
    decir(f"AppUserModelID: {'aplicado' if configurar_app_user_model_id() else 'no aplica'}")
    decir(f"{config.APP_NAME} {config.APP_VERSION}")
    decir(f"  python      : {sys.version.split()[0]}")
    decir(f"  congelado   : {bool(getattr(sys, 'frozen', False))}")
    decir(f"  log         : {config.LOG_DIR}")
    decir(f"  carpeta base: {config.DEFAULT_OUTPUT_DIR}")
    try:
        from app.icono import ruta_icono
        ruta = ruta_icono()
        decir(f"  icono       : {ruta if ruta else 'no encontrado (assets/icon.ico)'}")
    except Exception as exc:  # noqa: BLE001
        decir(f"  icono       : FALLO ({exc})")

    problemas = 0
    try:
        import PySide6  # noqa: F401
        from PySide6 import QtCore
        decir(f"  PySide6     : OK (Qt {QtCore.qVersion()})")
    except Exception as exc:  # noqa: BLE001
        decir(f"  PySide6     : FALLO ({exc})")
        problemas += 1
    for nombre in ("httpx", "PIL", "certifi"):
        try:
            __import__(nombre)
            decir(f"  {nombre:11} : OK")
        except Exception as exc:  # noqa: BLE001
            decir(f"  {nombre:11} : FALLO ({exc})")
            problemas += 1
    try:
        import curl_cffi  # noqa: F401
        decir("  curl_cffi   : OK (transporte con huella de navegador)")
    except Exception as exc:  # noqa: BLE001
        decir(f"  curl_cffi   : no disponible ({exc}) — opcional: Cloudflare")

    # Navegador incrustado: lo usa la ventana que resuelve a mano la comprobación de los
    # sitios (ATF Booru, Cloudflare…). Se comprueba aquí porque, si falta algún módulo en
    # la compilación, el fallo aparecería justo al abrir esa ventana.
    try:
        from PySide6 import QtWebChannel, QtWebEngineCore, QtWebEngineWidgets  # noqa: F401
        decir("  navegador   : OK (QtWebEngine y QtWebChannel)")
    except Exception as exc:  # noqa: BLE001
        decir(f"  navegador   : FALLO ({exc})")
        decir("                la ventana de comprobación no podrá abrirse")
        problemas += 1

    try:
        from app.services.adapters import BOORU_ADAPTERS, SOCIAL_ADAPTERS, WIKI_ADAPTERS
        decir(f"  adaptadores : {len(BOORU_ADAPTERS)} boorus, "
             f"{len(SOCIAL_ADAPTERS)} redes, {len(WIKI_ADAPTERS)} wikis")
    except Exception as exc:  # noqa: BLE001
        decir(f"  adaptadores : FALLO ({exc})")
        problemas += 1

    try:
        from app.services import enhance
        exe_ia = enhance._find_ai_exe()
        decir(f"  motor IA    : {'sí (' + exe_ia.name + ')' if exe_ia else 'no (se usará Lanczos)'}")
    except Exception as exc:  # noqa: BLE001
        decir(f"  motor IA    : FALLO ({exc})")
        problemas += 1

    try:
        config.DEFAULT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        prueba = config.DEFAULT_OUTPUT_DIR / ".escritura_ok"
        prueba.write_text("ok", encoding="utf-8")
        prueba.unlink()
        decir("  escritura   : OK en la carpeta de salida")
    except Exception as exc:  # noqa: BLE001
        try:
            import tempfile as _tempfile
            with _tempfile.TemporaryDirectory() as temporal:
                (Path(temporal) / "prueba.txt").write_text("ok", encoding="utf-8")
            decir(f"  escritura   : aviso — la carpeta de salida no es escribible ({exc}); "
                  "el sistema de archivos sí lo permite")
        except Exception:  # noqa: BLE001
            decir(f"  escritura   : FALLO ({exc})")
            problemas += 1

    try:
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        aplicacion = QApplication.instance() or QApplication([])
        controlador = MainController()
        ventana = MainWindow(controlador)
        ventana.ajustar_a_pantalla()
        controlador.shutdown()
        del aplicacion
        decir("  interfaz    : OK (ventana construida en segundo plano)")
        decir(f"  controles   : {ventana.btn_buscar.text()} | "
              f"{ventana.btn_descargar.text()} | {ventana.btn_limpiar.text()} | "
              f"{ventana.chk_limite.text()}")
        pantalla = ventana.screen() or aplicacion.primaryScreen()
        if pantalla is not None:
            util = pantalla.availableGeometry()
            decir(f"  ventana     : {ventana.width()}x{ventana.height()} "
                  f"(pantalla útil {util.width()}x{util.height()})")
            cabe = (ventana.width() <= util.width()
                    and ventana.height() <= util.height())
            decir(f"  cabe en la pantalla: {'sí' if cabe else 'NO'}")
    except Exception as exc:  # noqa: BLE001
        decir(f"  interfaz    : FALLO ({exc})")
        problemas += 1

    # Reglas de ampliación vigentes: así se comprueba de un vistazo que el ejecutable
    # lleva la lógica buena (se decide por el ANCHO y se aplica a los dos lados).
    try:
        from app.services import enhance

        muestras = [(228, 8, 1824), (120, 16, 1920), (520, 4, 2080),
                    (600, 3, 1800), (800, 2, 1600)]
        decir("")
        decir("  ampliación  : factor por ANCHO · hasta 599 px se sube para llegar a 1600 px")
        for ancho, esperado, resultado in muestras:
            real = enhance.factor_for(ancho)
            marca = "OK" if real == esperado else f"¡{real}x!"
            decir(f"     {ancho:>4} px -> {real}x (hasta {ancho * real} px) {marca}")
        decir(f"     tope de 8K : {getattr(config, 'MAX_OUTPUT_SIDE', 7680)} px")
        from app.services import enhance as _enhance
        _gpus = _enhance.gpus_detectadas()
        decir(f"     modelo IA  : {getattr(config, 'AI_MODEL', '?')} (anime 6B)")
        decir(f"     GPU        : {', '.join(_gpus) if _gpus else '(no detectada)'}")
    except Exception as exc:  # noqa: BLE001
        decir(f"  ampliación  : FALLO ({exc})")
        problemas += 1

    decir("")
    decir(f"RESULTADO: {'OK' if problemas == 0 else str(problemas) + ' problema(s)'}")
    logger.info("selftest: %d problema(s)", problemas)

    # Informe a archivo (imprescindible en compilaciones sin consola)
    texto = "\n".join(lineas) + "\n"
    destinos = []
    if getattr(sys, "frozen", False):
        destinos.append(Path(sys.executable).resolve().parent / "selftest.txt")
    else:
        destinos.append(Path(__file__).resolve().parent / "selftest.txt")
    import tempfile as _tempfile2
    destinos.append(Path(_tempfile2.gettempdir()) / "Imaginteca-selftest.txt")
    for destino in destinos:
        try:
            destino.write_text(texto, encoding="utf-8")
            break
        except OSError:
            continue

    pausa_final("Pulse Intro para cerrar…")   # que dé tiempo a leerlo en la consola
    return 0 if problemas == 0 else 1


def dependencias_por_consola() -> int:
    """`--dependencias`: muestra el estado de las dependencias esenciales.

    Sirve en los dos canales (desarrollo y producción) y en los tres sistemas: dice
    **qué versión está en uso** de cada paquete, **de dónde sale** (paquete, vendor o
    entorno) y cuál es la última publicada. Escribe además `dependencias.txt` junto al
    programa (como `--selftest` hace con `selftest.txt`), para poder leerlo o
    compartirlo. Si la consola la abre el propio programa, espera antes de cerrarla.
    """
    from app import dependencias

    creada = asegurar_consola(f"{config.APP_NAME} — dependencias")
    setup_logging()
    datos = dependencias.estado(comprobar_red=True)
    lineas = dependencias.resumen(datos)
    for linea in lineas:
        print(linea)

    texto = "\n".join(lineas) + "\n"
    destinos = []
    if getattr(sys, "frozen", False):
        destinos.append(Path(sys.executable).resolve().parent / "dependencias.txt")
    else:
        destinos.append(Path(__file__).resolve().parent / "dependencias.txt")
    import tempfile as _tempfile
    destinos.append(Path(_tempfile.gettempdir()) / "Imaginteca-dependencias.txt")
    for destino in destinos:
        try:
            destino.write_text(texto, encoding="utf-8")
            print(f"\ninforme guardado en: {destino}")
            break
        except OSError:
            continue

    if creada and consola_propia():
        pausa_final("Pulse Intro para cerrar…")
    return 0


def mantenimiento_por_consola(solo_comprobar: bool) -> int:
    """`--comprobar-actualizacion` y `--actualizar`: mantenimiento desde la consola.

    Abre (si hace falta) una consola propia para ver el proceso, informa paso a paso
    y, al instalar, lanza el reemplazo limpio que reinicia el programa.
    """
    asegurar_consola(f"{config.APP_NAME} — actualización")
    setup_logging()
    from app import updater

    codigo = updater.actualizar_desde_consola(solo_comprobar=solo_comprobar)
    pausa_final("Pulse Intro para cerrar…")
    return codigo


def main() -> int:
    # Endurecimiento de seguridad del proceso (topes de descompresión de imágenes y ZIP).
    try:
        from app.seguridad import endurecer_entorno

        endurecer_entorno()
    except Exception:  # noqa: BLE001
        pass

    if "--version" in sys.argv:
        print(f"{config.APP_NAME} {config.APP_VERSION}")
        return 0
    if "--seguridad" in sys.argv:
        from app import seguridad

        seguridad.endurecer_entorno()
        fallos = seguridad.imagenes_sanas()
        print("=")
        print("COMPROBACIÓN DE SEGURIDAD — Imaginteca")
        print("=")
        for linea in (
            f"  tope de imagen   : {seguridad.MAX_PIXELES_IMAGEN // 1_000_000} MP",
            f"  ZIP entradas     : {seguridad.MAX_ZIP_ENTRADAS}",
            f"  ZIP por entrada  : {seguridad.MAX_ZIP_MIEMBRO_MB} MB",
            f"  ZIP total        : {seguridad.MAX_ZIP_TOTAL_MB} MB",
            "  rutas            : sin «..» ni absolutas en ZIP, nombres saneados",
            "  procesos         : sin shell=True, con timeouts",
            f"  sistema          : {seguridad.sistema()}",
            "  permisos         : archivos con claves a 0600 y ~/.imaginteca a 0700 en "
            "macOS/Linux; en Windows, ACL del perfil del usuario",
        ):
            print(linea)
        print("  fallos           : " + ("ninguno" if not fallos else "; ".join(fallos)))
        print(f"RESULTADO: {'OK' if not fallos else str(len(fallos)) + ' problema(s)'}")
        return 0 if not fallos else 1

    if "--selftest" in sys.argv:
        return selftest()
    if "--comprobar-actualizacion" in sys.argv or "--check-update" in sys.argv:
        return mantenimiento_por_consola(solo_comprobar=True)
    if "--dependencias" in sys.argv or "--deps" in sys.argv:
        return dependencias_por_consola()
    if "--actualizar" in sys.argv or "--update" in sys.argv:
        return mantenimiento_por_consola(solo_comprobar=False)

    # Consola de registros: en el .exe de Windows se abre una ventana con los mismos
    # mensajes que van al .log del día (en desarrollo se usa tu terminal).
    asegurar_consola()
    setup_logging()  # registros: consola + archivo del día (.log)

    try:
        # Windows: identificador propio ANTES de crear la app, para que la barra de
        # tareas muestre NUESTRO icono (si no, muestra el de python.exe).
        configurar_app_user_model_id()

        # Proxy/VPN del usuario (PROXY_URL): el visor de verificación de QtWebEngine solo
        # lee la variable de entorno y hay que fijarla ANTES de crear la aplicación.
        try:
            from app import proxy as _proxy

            _proxy.preparar_entorno()
        except Exception:  # noqa: BLE001
            pass

        app = QApplication(sys.argv)
        app.setApplicationName(config.APP_NAME)
        app.setStyle("Fusion")
        aplicar_icono(app)  # 🎨 icono de la app (ventana, barra de tareas y .exe)
        try:
            from app import proxy as _proxy

            _proxy.aplicar_en_qt()
        except Exception:  # noqa: BLE001
            pass

        controller = MainController()
        window = MainWindow(controller)
        window.ajustar_a_pantalla()   # no salirse de la barra de tareas
        window.show()

        # Cualquier salida (Alt+F4, la X, la barra de tareas, Ctrl+Q, cerrar la consola)
        # pasa por el cierre ordenado: cancela lo pendiente, espera a las tareas de
        # fondo y cierra el almacén. shutdown() es idempotente.
        app.aboutToQuit.connect(controller.shutdown)

        return app.exec()
    except Exception:
        import logging
        import traceback

        logging.getLogger("imaginteca").exception("error fatal al iniciar la aplicación")
        if consola_propia():
            # La consola es nuestra: se deja abierta para poder leer el error
            traceback.print_exc()
            pausa_final("Ocurrió un error. Pulse Intro para cerrar…")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
