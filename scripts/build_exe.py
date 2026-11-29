"""Empaqueta Imaginteca en un ejecutable con PyInstaller.

Uso:
    python scripts\\build_exe.py              # carpeta dist/Imaginteca/ (onedir)
    python scripts\\build_exe.py --onefile    # un único archivo
    python scripts\\build_exe.py --consola    # conserva la ventana de consola
    python scripts\\build_exe.py --probar     # además ejecuta --selftest del resultado

IMPORTANTE (PyInstaller NO compila cruzado):
    - el .exe se genera en Windows,
    - el binario/.app de macOS se genera en macOS,
    - el binario de Linux se genera en Linux.
Para los tres de una vez usa el workflow de GitHub Actions incluido
(.github/workflows/build.yml), que compila en los tres sistemas.

Requisitos en la máquina que compila:
    pip install PySide6 httpx Pillow curl_cffi pyinstaller
    (o:  python scripts\\setup_vendor.py vendor  &&  python scripts\\setup_vendor.py vendor --ai)
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor"
NOMBRE = "Imaginteca"

# Permite usar el PyInstaller instalado en ./vendor (sin instalación global)
if VENDOR.is_dir() and str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

# La versión y el aviso de copyright se leen de app/config.py (una sola fuente)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    from app import config as config_app
except Exception:  # noqa: BLE001
    config_app = None

# Módulos de Qt que la app no usa (slim del paquete)
EXCLUIR = [
    # QtWebEngine SÍ se incluye: lo usa la ventana que abre el navegador incrustado para
    # que la persona resuelva a mano la comprobación de sitios como ATF Booru. Con él van
    # sus DEPENDENCIAS: QtWebChannel, QtWebSockets y QtQuick/QtQml. Sin ellas la ventana
    # falla al importar («could not import module 'PySide6.QtWebChannel'»).
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQuick3D", "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtDesigner", "PySide6.QtHelp",
    "PySide6.QtUiTools", "PySide6.QtTest", "PySide6.QtSql", "PySide6.QtBluetooth",
    "PySide6.QtNfc", "PySide6.QtPositioning", "PySide6.QtSensors", "PySide6.QtSerialPort",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "tkinter", "matplotlib", "numpy", "pandas", "scipy", "IPython", "pytest",
]

PLANTILLA_CONFIG = '''# PLANTILLA-VACIA: este archivo solo es un ejemplo, sin claves.
# Escribe aquí tus credenciales, o ejecuta ejecutar.bat (copia las tuyas).
"""Ajustes y credenciales locales de Imaginteca.

Este archivo vive JUNTO AL EJECUTABLE (o en ~/.imaginteca/config_local.py).
Cualquier constante en MAYÚSCULAS sobreescribe app/config.py.

Ejemplos:
    RULE34_API_KEY = "..."
    RULE34_USER_ID = "..."
    DANBOORU_API_KEY = "..."
    DANBOORU_LOGIN = "..."
    DEVIANTART_CLIENT_ID = "..."
    DEVIANTART_CLIENT_SECRET = "..."
    PINTEREST_ACCESS_TOKEN = "..."
    INKBUNNY_USERNAME = "..."
    INKBUNNY_PASSWORD = "..."
    FEDIVERSE_INSTANCIAS = ["pain.moe", "misskey.io"]
    # Proxy local de tu VPN, si tu red bloquea CDNs por IP/país:
    # PROXY_URL = "socks5://127.0.0.1:1080"
    # Token opcional por instancia (para las que exigen sesión, como pain.moe):
    # FEDIVERSE_TOKENS = {"pain.moe": "TU_TOKEN"}
    CF_CLEARANCE = "..."
    CF_USER_AGENT = "..."
    X_BEARER_TOKEN = "..."
    PIXIV_REFRESH_TOKEN = "..."
    WEBP_QUALITY_DEFAULT = 92
    ALLOW_ADULT_RATINGS = ["general", "sensitive", "questionable", "explicit"]
"""
'''


def _pyinstaller_disponible() -> bool:
    try:
        import PyInstaller  # noqa: F401
        return True
    except ImportError:
        return False


def _rutas_datos_ia() -> list[tuple[Path, str]]:
    """(origen, destino dentro del paquete) para los motores IA y sus modelos."""
    entradas: list[tuple[Path, str]] = []
    if not VENDOR.is_dir():
        return entradas
    nombres = ("realesrgan-ncnn-vulkan", "waifu2x-ncnn-vulkan")
    for elemento in sorted(VENDOR.iterdir()):
        if elemento.name == "models" and elemento.is_dir():
            entradas.append((elemento, "vendor/models"))
            continue
        if not elemento.name.startswith(nombres):
            continue
        if elemento.is_file() and elemento.suffix.lower() == ".exe":
            entradas.append((elemento, "vendor"))
        elif elemento.is_dir():
            entradas.append((elemento, f"vendor/{elemento.name}"))
    return entradas


def _icono_para_empaquetar() -> Path | None:
    """Icono del ejecutable: .ico en Windows, .png en macOS/Linux."""
    preferidos = (("icon.ico", "icon.png") if sys.platform.startswith("win")
                  else ("icon.png", "icon.ico"))
    for nombre in preferidos:
        ruta = ROOT / "assets" / nombre
        if ruta.is_file():
            return ruta
    return None


def _literal_version(texto: str) -> str:
    """Texto listo para el archivo de versión: ASCII puro, con escapes de Python.

    PyInstaller evalúa ese archivo como código, así que los acentos y el símbolo
    «©» van escapados (`\\u00a9`): el recurso queda correcto y el archivo que se
    escribe es ASCII, sin depender de la codificación de la consola.
    """
    return texto.encode("unicode_escape").decode("ascii").replace("'", "\\'")


def _partes_version() -> tuple[int, int, int, int]:
    """(mayor, menor, parche, 0) a partir de la versión del proyecto."""
    texto = getattr(config_app, "APP_VERSION", "0.0.0") if config_app else "0.0.0"
    numeros = [int(n) for n in re.findall(r"\d+", texto)][:3]
    while len(numeros) < 3:
        numeros.append(0)
    return (numeros[0], numeros[1], numeros[2], 0)


def _archivo_version(nombre: str = NOMBRE,
                     descripcion: str | None = None) -> Path | None:
    """Recurso de versión de Windows: lo que sale en «Propiedades → Detalles».

    Lleva el **aviso de copyright con el año en curso**, así que un ejecutable
    compilado en 2027 dirá «© 2026-2027 InfoArte» sin tocar nada.
    """
    if not sys.platform.startswith("win") or config_app is None:
        return None
    mayor, menor, parche, _ = _partes_version()
    version = f"{mayor}.{menor}.{parche}"
    completa = str(getattr(config_app, "APP_VERSION", version))
    autor = _literal_version(str(getattr(config_app, "AUTOR", "InfoArte")))
    aviso = _literal_version(
        f"{getattr(config_app, 'AUTOR_COPYRIGHT', '')} · Todos los derechos reservados.")
    texto_descripcion = descripcion or (
        f"{NOMBRE} — tu colección de imágenes y datasets para IA")
    descripcion_final = _literal_version(texto_descripcion)
    contenido = f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({mayor}, {menor}, {parche}, 0),
    prodvers=({mayor}, {menor}, {parche}, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [StringStruct('CompanyName', '{autor}'),
         StringStruct('FileDescription', '{descripcion_final}'),
         StringStruct('FileVersion', '{_literal_version(completa)}'),
         StringStruct('InternalName', '{nombre}'),
         StringStruct('LegalCopyright', '{aviso}'),
         StringStruct('OriginalFilename', '{nombre}.exe'),
         StringStruct('ProductName', '{NOMBRE}'),
         StringStruct('ProductVersion', '{_literal_version(completa)}')])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    seguro = "".join(c if c.isalnum() else "_" for c in nombre)
    destino = ROOT / "build" / f"version_info_{seguro}.txt"
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(contenido, encoding="ascii")
    except OSError as exc:
        print(f"[aviso] no se pudo crear el recurso de versión: {exc}")
        return None
    return destino


def _argumentos(onefile: bool, consola: bool, limpiar: bool) -> list[str]:
    separador = ";" if sys.platform.startswith("win") else ":"
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--name", NOMBRE,
        "--onefile" if onefile else "--onedir",
        "--paths", str(ROOT),
    ]
    if limpiar:
        args.append("--clean")

    if VENDOR.is_dir():
        args += ["--paths", str(VENDOR)]
    # El transporte con huella de navegador trae su propia DLL/libcurl
    args += ["--collect-all", "curl_cffi"]
    args += ["--collect-all", "certifi"]
    # SOCKS5 con httpx (PROXY_URL = "socks5://…"): httpx lo importa en tiempo de ejecución,
    # así que PyInstaller no lo detecta solo.
    args += ["--collect-all", "socksio"]
    for modulo in EXCLUIR:
        args += ["--exclude-module", modulo]
    for origen, destino in _rutas_datos_ia():
        args += ["--add-data", f"{origen}{separador}{destino}"]
    # Icono del ejecutable (y de la barra de tareas/ventana en tiempo de ejecución)
    icono = _icono_para_empaquetar()
    if icono is not None:
        args += ["--icon", str(icono)]
    # Propiedades del ejecutable: producto, versión y copyright (solo Windows)
    archivo_version = _archivo_version()
    if archivo_version is not None:
        args += ["--version-file", str(archivo_version)]
        print(f"[ok] recurso de versión: {archivo_version} "
              f"(versión {getattr(config_app, 'APP_VERSION', '?')} · "
              f"{getattr(config_app, 'AUTOR_COPYRIGHT', '')})")
    assets = ROOT / "assets"
    if assets.is_dir():
        args += ["--add-data", f"{assets}{separador}assets"]
    # El archivo de credenciales del usuario NO se empaqueta (se lee de fuera)
    args += ["--exclude-module", "app.config_local"]

    # Marca de producción: si la escribió el flujo de publicación, viaja DENTRO del
    # ejecutable. Así el paquete se reconoce como «producción» y activa las
    # actualizaciones, mientras que una compilación propia queda como «desarrollo».
    marca = ROOT / "build" / "release.json"
    if marca.is_file():
        args += ["--add-data", f"{marca}{separador}."]
        print(f"[ok] marca de producción incluida en el ejecutable: {marca}")

    if sys.platform.startswith("win") and not consola:
        args.append("--windowed")
    elif sys.platform == "darwin" and not consola:
        args.append("--windowed")
    args.append(str(ROOT / "main.py"))
    return args


def _arreglar_etiqueta_integridad(carpeta: Path) -> None:
    """Devuelve la etiqueta de integridad del paquete a «Media» (Windows).

    Si la compilación se hace desde una consola restringida (sandbox de un agente/IDE),
    los archivos generados heredan la etiqueta **baja** de integridad y Windows lanza
    el .exe en modo restringido: la app arranca, pero **no puede escribir** en Imágenes,
    Descargas ni en `~` (da «Permiso denegado» aunque los permisos de las carpetas sean
    correctos, y el Explorador no lo arregla, porque la etiqueta viaja con el archivo).
    Este paso lo evita: es rápido, idempotente y no necesita permisos de administrador.
    """
    if not sys.platform.startswith("win"):
        return
    if not carpeta.is_dir():
        return
    icacls = shutil.which("icacls")
    if not icacls:
        print("[aviso] no se encontró icacls: revisa la etiqueta de integridad del paquete")
        return
    print("[info] revisando la etiqueta de integridad del paquete (para que no se abra "
          "en modo restringido)…")
    try:
        resultado = subprocess.run(
            [icacls, str(carpeta), "/setintegritylevel", "Medium", "/T"],
            capture_output=True, text=True, cwd=str(ROOT),
        )
    except OSError as exc:
        print(f"[aviso] no se pudo revisar la etiqueta de integridad: {exc}")
        return
    if resultado.returncode == 0:
        print("[ok] etiqueta de integridad del paquete: Media (se abre con permisos normales)")
    else:
        detalle = (resultado.stderr or resultado.stdout or "").strip().splitlines()
        print(f"[aviso] no se pudo ajustar la etiqueta de integridad "
              f"({detalle[-1] if detalle else resultado.returncode}): si la app no puede "
              "guardar en tus carpetas, ejecuta:\n"
              f"        icacls \"{carpeta}\" /setintegritylevel Medium /T")


def _crear_plantilla(destino: Path) -> None:
    try:
        destino.mkdir(parents=True, exist_ok=True)
        archivo = destino / "config_local.py"
        if not archivo.exists():
            archivo.write_text(PLANTILLA_CONFIG, encoding="utf-8")
            print(f"[ok] plantilla de configuración: {archivo}")
    except OSError as exc:
        print(f"[aviso] no se pudo crear la plantilla: {exc}")


def _copiar_documentos(destino: Path) -> None:
    """Copia los documentos que van junto al ejecutable.

    La ayuda DENTRO del programa (F1) lee el manual que está al lado del
    ejecutable: el manual de usuario viaja como `README.md`. El flujo de release
    hacía esta copia, pero una compilación local no, así que la ayuda mostraba el
    texto mínimo. Ahora una compilación local queda igual de completa.
    """
    documentos = (
        ("README-USUARIO.md", "README.md"),
        ("LICENSE", "LICENSE"),
        ("LEEME-PRIMERO.txt", "LEEME-PRIMERO.txt"),
        ("THIRD-PARTY-NOTICES.txt", "THIRD-PARTY-NOTICES.txt"),
    )
    copiados = []
    for nombre_origen, nombre_destino in documentos:
        origen = ROOT / nombre_origen
        if not origen.is_file():
            continue
        try:
            destino.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origen, destino / nombre_destino)
            copiados.append(nombre_destino)
        except OSError as exc:
            print(f"[aviso] no se pudo copiar {nombre_origen}: {exc}")
    if copiados:
        print(f"[ok] documentos junto al ejecutable: {', '.join(copiados)}")


def _copiar_config_usuario(destino: Path) -> None:
    """Copia TUS claves (app/config_local.py) junto al ejecutable para poder probarlo.

    ⚠️ Ese archivo NO debe viajar en el .zip del release: `scripts/release.py` lo
    sustituye por la plantilla limpia antes de comprimir (y lo restaura después).
    """
    origen = ROOT / "app" / "config_local.py"
    if not origen.is_file():
        return
    try:
        destino.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origen, destino / "config_local.py")
        print("[ok] tus claves copiadas junto al ejecutable (dist\\...\\config_local.py)")
        print("     ⚠️  no compartas ese archivo: el release usa la plantilla vacía")
    except OSError as exc:
        print(f"[aviso] no se pudo copiar tu config_local.py: {exc}")


def _signtool() -> Path | None:
    """Localiza signtool.exe (viene con el Windows SDK)."""
    encontrado = shutil.which("signtool")
    if encontrado:
        return Path(encontrado)
    for base in (Path(r"C:\Program Files (x86)\Windows Kits\10\bin"),
                 Path(r"C:\Program Files\Windows Kits\10\bin")):
        if base.is_dir():
            candidatos = sorted(base.glob("*/x64/signtool.exe"))
            if candidatos:
                return candidatos[-1]
    return None


def _firmar(ejecutable: Path) -> int:
    """Firma el .exe para que Windows deje de mostrar SmartScreen.

    Necesita un certificado de firma de código (se compra a una CA; los
    autofirmados NO quitan SmartScreen). Configúralo con variables de entorno:
        EF_CERT_PFX          ruta al archivo .pfx
        EF_CERT_PASSWORD     contraseña del .pfx
      o bien
        EF_CERT_THUMBPRINT   huella SHA-1 de un certificado instalado en Windows
    """
    if not sys.platform.startswith("win"):
        print("[aviso] la firma solo aplica en Windows")
        return 1
    herramienta = _signtool()
    if herramienta is None:
        print("[error] no se encontró signtool.exe (instala el Windows SDK)")
        return 1

    base = [str(herramienta), "sign", "/fd", "sha256", "/td", "sha256",
            "/tr", "http://timestamp.digicert.com"]
    pfx = os.environ.get("EF_CERT_PFX", "").strip()
    clave = os.environ.get("EF_CERT_PASSWORD", "")
    huella = os.environ.get("EF_CERT_THUMBPRINT", "").strip()
    if pfx:
        extra = ["/f", pfx] + (["/p", clave] if clave else [])
    elif huella:
        extra = ["/sha1", huella]
    else:
        print("[error] define EF_CERT_PFX (+ EF_CERT_PASSWORD) o EF_CERT_THUMBPRINT")
        print("        (un certificado autofirmado NO elimina el aviso de SmartScreen)")
        return 1

    print(f"[info] firmando {ejecutable.name} …")
    return subprocess.call(base + extra + [str(ejecutable)], cwd=str(ROOT))


def _ruta_ejecutable(destino: Path) -> Path:
    """Ruta del ejecutable dentro de una carpeta dist (o del .app en macOS)."""
    if sys.platform.startswith("win"):
        return destino / f"{NOMBRE}.exe"
    if sys.platform == "darwin":
        app = destino / f"{NOMBRE}.app" / "Contents" / "MacOS" / NOMBRE
        return app if app.exists() else destino / NOMBRE
    return destino / NOMBRE


def _anotar_dependencias(carpeta: Path) -> None:
    """Escribe `dependencies.json` con las versiones que van dentro de la compilación.

    Sirve para que el informe de dependencias pueda decir la versión real de cada
    paquete incluso dentro del ejecutable (donde no hay `.dist-info`). No confundir
    con la marca de la release (`release.json`): esto es solo informativo y lo lleva
    cualquier compilación, también las de desarrollo.
    """
    try:
        import json

        from app import dependencias

        datos = {"compilado": _ahora(), "sistema": sys.platform, "dependencias": {}}
        for nombre, importable, _pypi in dependencias.ESENCIALES:
            version, _origen, presente = dependencias.version_en_uso(nombre, importable)
            if presente and version:
                datos["dependencias"][nombre] = str(version)
        destino = carpeta / "dependencies.json"
        destino.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
        print(f"[ok] dependencias anotadas: {destino} "
              f"({len(datos['dependencias'])} paquetes)")
    except Exception as exc:  # noqa: BLE001
        print(f"[aviso] no se pudieron anotar las dependencias: {exc}")


def _ahora() -> str:
    import datetime

    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _probar(destino: Path) -> int:
    ejecutable = _ruta_ejecutable(destino)
    if not ejecutable.exists():
        print(f"[aviso] no se encontró el ejecutable para probar en {destino}")
        return 1
    print(f"\n[prueba] {ejecutable} --selftest")
    try:
        return subprocess.call([str(ejecutable), "--selftest"], cwd=str(destino))
    except OSError as exc:
        print(f"[aviso] no se pudo ejecutar: {exc}")
        return 1


def _aligerar_qtwebengine(carpeta_dist: Path) -> None:
    """Quita de la compilación los recursos de DevTools del navegador incrustado.

    QtWebEngine trae los recursos del inspector («DevTools») y ocupan unos 85 MB que esta
    aplicación no usa nunca: el navegador incrustado solo sirve para que la persona
    resuelva la comprobación de un sitio. Quitarlos no afecta a nada más.
    """
    patrones = (
        "qtwebengine_devtools_resources.debug.pak",
        "qtwebengine_devtools_resources.pak",
        "qtwebengine_resources.debug.pak",
    )
    quitados = 0
    for patron in patrones:
        for ruta in carpeta_dist.rglob(patron):
            try:
                ruta.unlink()
                quitados += 1
            except OSError:
                continue
    if quitados:
        print(f"[ok] recursos de DevTools del navegador eliminados ({quitados} archivos)")


def main() -> int:
    onefile = "--onefile" in sys.argv
    consola = "--consola" in sys.argv
    probar = "--probar" in sys.argv
    firmar = "--firmar" in sys.argv

    if not _pyinstaller_disponible():
        print("[error] falta PyInstaller. Instálalo con:")
        print("        python -m pip install pyinstaller   (o)   "
              "python scripts\\setup_vendor.py vendor --only=pyinstaller,...")
        return 1

    print(f"[info] compilando para {sys.platform} / {os.environ.get('PROCESSOR_ARCHITECTURE', '')}")
    print(f"[info] modo: {'onefile' if onefile else 'onedir'} · "
          f"consola: {'sí' if consola else 'no'}")

    # Visibilidad: sin esto, un paquete sin motores IA parecía correcto hasta que el
    # usuario marcaba "Modo IA" y la app caía a Lanczos sin explicación.
    datos_ia = _rutas_datos_ia()
    if datos_ia:
        print("[info] motores IA incluidos: "
              + ", ".join(str(origen.name) for origen, _ in datos_ia))
    else:
        print("[aviso] NO se incluyen motores IA (el modo IA usará Lanczos + afilado). "
              "Para tenerlos:  python scripts\\setup_vendor.py vendor --solo-ia")

    entorno = dict(os.environ)
    if VENDOR.is_dir():
        previo = entorno.get("PYTHONPATH", "")
        entorno["PYTHONPATH"] = str(VENDOR) + (os.pathsep + previo if previo else "")

    codigo = subprocess.call(_argumentos(onefile, consola, limpiar=True),
                             cwd=str(ROOT), env=entorno)
    if codigo != 0:
        print(f"[error] PyInstaller terminó con código {codigo}")
        return codigo

    destino = ROOT / "dist" / (NOMBRE if not onefile else "")
    carpeta_dist = ROOT / "dist" / NOMBRE if not onefile else ROOT / "dist"
    _crear_plantilla(carpeta_dist)
    # Cada compilación borra dist\: se vuelven a copiar tus claves para poder probar
    _copiar_config_usuario(carpeta_dist)
    # El manual, la licencia y los avisos: los necesita la ayuda (F1) del programa
    _copiar_documentos(carpeta_dist)
    # Que el paquete NO quede con etiqueta de integridad baja (app en modo restringido)
    _arreglar_etiqueta_integridad(carpeta_dist)
    # Anota qué versiones de las dependencias esenciales van DENTRO de esta compilación
    # (dentro del ejecutable no quedan los .dist-info y sin esta nota el informe de
    # dependencias no podría decir la versión real de paquetes como anyio).
    _anotar_dependencias(carpeta_dist)

    # La carpeta build/ contiene un ejecutable INTERMEDIO e incompleto: si alguien
    # lo ejecuta por error falla con "Failed to load Python DLL ... _internal\python312.dll".
    # Se elimina para que nadie pueda confundirse (y para no ocupar espacio).
    intermedio = ROOT / "build"
    if intermedio.is_dir():
        shutil.rmtree(intermedio, ignore_errors=True)
        print("[ok] carpeta intermedia build/ eliminada")

    ejecutable = _ruta_ejecutable(carpeta_dist)
    print()
    print("=" * 74)
    print(f"  LISTO -> {ejecutable}")
    print()
    print("  Ejecuta SIEMPRE ese archivo (el de dist\\).")
    print("  NUNCA ejecutes build\\Imaginteca\\Imaginteca.exe:")
    print("  es un paso intermedio incompleto y da error de 'Python DLL'.")
    print("=" * 74)

    if probar:
        return _probar(carpeta_dist)
    # Firma: automática cuando hay certificado configurado (así **cada compilación sale
    # firmada**), o a petición con --firmar. Sin certificado no se firma nada: el aviso
    # azul de SmartScreen solo lo quita un certificado de una autoridad.
    hay_certificado = any(os.environ.get(v) for v in (
        "EF_CERT_PFX", "EF_CERT_THUMBPRINT", "WINDOWS_CERT_PFX_BASE64",
        "WINDOWS_CERT_THUMBPRINT", "TRUSTED_SIGNING_DLIB"))
    if sys.platform.startswith("win"):
        if hay_certificado:
            print(f"[ok] firma: hay certificado configurado -> se firma {ejecutable.name}")
        else:
            print("[info] firma: SIN CERTIFICADO -> el ejecutable sale sin firmar "
                  "(SmartScreen seguirá avisando)")
            print("       para firmar: EF_CERT_PFX (+ EF_CERT_PASSWORD) o "
                  "EF_CERT_THUMBPRINT; o --firmar con un certificado")
    if firmar or (hay_certificado and "--sin-firmar" not in sys.argv):
        if sys.platform.startswith("win") and not hay_certificado:
            print("[aviso] se pidió --firmar pero no hay certificado configurado")
            return 0
        return _firmar(ejecutable)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
