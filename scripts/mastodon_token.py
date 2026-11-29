"""Guarda y comprueba el token de una instancia del fediverso (Mastodon).

Para qué sirve
--------------
Imaginteca **no** usa el flujo de redirección OAuth: no abre el navegador ni recibe
códigos. Solo necesita un **token de acceso de lectura** de tu cuenta en la instancia,
que se envía como `Authorization: Bearer …`. Con él funcionan en esa instancia:

  · `/api/v1/timelines/tag/<etiqueta>`   (hashtags)
  · `/api/v2/search?q=…&type=statuses`   (búsqueda por texto)
  · `/api/v1/accounts/lookup`            (usuario)

Cómo obtenerlo (pain.moe y cualquier Mastodon)
----------------------------------------------
1. Instancia → *Preferencias* → *Desarrollo* → **Nueva aplicación**.
2. Nombre: `Imaginteca`. En **URI para redirección** puedes poner `https://localhost/imaginteca`
   (no se usa para nada: este programa no realiza la redirección) o dejar el `urn:` sugerido.
3. Ámbitos: marca **read** (con `read:search` y `read:statuses` es suficiente).
4. Guarda y abre la aplicación creada: abajo del todo está **«Tu token de acceso»**.

Uso
---
    python scripts\\mastodon_token.py --instancia pain.moe
    python scripts\\mastodon_token.py --instancia pain.moe --token TU_TOKEN

Sin `--token` lo pide por consola. Valida el token contra la instancia, comprueba que puede
leer hashtags y búsqueda, y lo escribe en `FEDIVERSE_TOKENS` del `config_local.py` que lee la
aplicación (sin tocar otros tokens que ya tengas).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _config_local(explicito: str | None = None) -> Path:
    """El `config_local.py` que lee la aplicación (o el indicado para pruebas)."""
    if explicito:
        return Path(explicito).expanduser().resolve()
    try:
        sys.path.insert(0, str(ROOT / "vendor"))
        from app import config

        usado = str(getattr(config, "CONFIG_LOCAL_USADO", "") or "")
        if usado:
            return Path(usado)
    except Exception:  # noqa: BLE001
        pass
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "config_local.py"
    return ROOT / "app" / "config_local.py"


def _cabeceras(token: str) -> dict:
    from app import config

    cabeceras = {"User-Agent": config.USER_AGENT, "Accept": "application/json"}
    if token:
        cabeceras["Authorization"] = f"Bearer {token}"
    return cabeceras


def _json(url: str, token: str) -> tuple[int, object | None, str]:
    """GET que devuelve (estado, datos, mensaje de error)."""
    try:
        peticion = urllib.request.Request(url, headers=_cabeceras(token))
        with urllib.request.urlopen(peticion, timeout=25) as respuesta:
            texto = respuesta.read().decode("utf-8", "replace")
            try:
                return respuesta.status, json.loads(texto), ""
            except ValueError:
                return respuesta.status, None, "la respuesta no es JSON"
    except urllib.error.HTTPError as exc:
        detalle = " ".join(exc.read(200).decode("utf-8", "replace").split())
        return exc.code, None, detalle or f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return 0, None, f"{type(exc).__name__}: {exc}"


def comprobar(instancia: str, token: str) -> bool:
    """Valida el token y que la instancia permita leer contenido con él."""
    base = instancia if "://" in instancia else f"https://{instancia}"
    base = base.rstrip("/")
    print(f"[1/3] cuenta: {base}/api/v1/accounts/verify_credentials")
    estado, datos, error = _json(f"{base}/api/v1/accounts/verify_credentials", token)
    if estado != 200 or not isinstance(datos, dict):
        print(f"      ✗ token rechazado (HTTP {estado}) {error}")
        return False
    print(f"      ✓ sesión como @{datos.get('acct') or datos.get('username')}"
          f" · {datos.get('statuses_count', '?')} publicaciones")

    print("[2/3] hashtags: /api/v1/timelines/tag/art")
    estado, datos, error = _json(
        f"{base}/api/v1/timelines/tag/art?limit=3&only_media=true", token)
    if estado == 200 and isinstance(datos, list):
        print(f"      ✓ {len(datos)} publicaciones con medios")
    else:
        print(f"      ✗ HTTP {estado} {error}")

    print("[3/3] búsqueda: /api/v2/search?type=statuses")
    consulta = urllib.parse.urlencode({"q": "art", "type": "statuses", "limit": "3"})
    estado, datos, error = _json(f"{base}/api/v2/search?{consulta}", token)
    if estado == 200 and isinstance(datos, dict):
        print(f"      ✓ {len(datos.get('statuses') or [])} resultados de texto")
    else:
        print(f"      ✗ HTTP {estado} {error}")
    return True


def guardar(instancia: str, token: str, destino: Path) -> bool:
    """Escribe/actualiza FEDIVERSE_TOKENS en el config_local, conservando el resto."""
    host = instancia.replace("https://", "").replace("http://", "").rstrip("/").lower()
    try:
        if destino.is_file():
            contenido = destino.read_text(encoding="utf-8")
        else:
            destino.parent.mkdir(parents=True, exist_ok=True)
            contenido = ('"""Ajustes y credenciales locales de Imaginteca.\n\n'
                         "Cualquier constante en MAYUSCULAS de aqui sobreescribe app/config.py.\n"
                         '"""\n')
        tokens: dict[str, str] = {}
        patron = re.search(r"^\s*FEDIVERSE_TOKENS\s*=\s*(\{.*?\})\s*$", contenido,
                           flags=re.MULTILINE | re.DOTALL)
        if patron:
            try:
                tokens = dict(eval(patron.group(1), {"__builtins__": {}}))  # noqa: S307
            except Exception:  # noqa: BLE001
                tokens = {}
        tokens[host] = token
        cuerpo = "FEDIVERSE_TOKENS = {" + ", ".join(
            f'"{clave}": "{valor}"' for clave, valor in sorted(tokens.items())) + "}"
        if patron:
            contenido = contenido[:patron.start()] + cuerpo + contenido[patron.end():]
        else:
            contenido = (contenido.rstrip()
                         + "\n\n# ------------------------------------------- Fediverso (tokens)\n"
                         + cuerpo + "\n")
        destino.write_text(contenido, encoding="utf-8")
        try:
            from app.seguridad import proteger_archivo

            proteger_archivo(destino)
        except Exception:  # noqa: BLE001
            pass
        print(f"      ✓ guardado en {destino}")
        return True
    except OSError as exc:
        print(f"      ✗ no se pudo escribir en {destino}: {exc}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Guarda el token de una instancia del fediverso (Mastodon) para Imaginteca")
    parser.add_argument("--instancia", default="pain.moe",
                        help="dominio de la instancia (por defecto pain.moe)")
    parser.add_argument("--token", default="", help="token de acceso (si no, se pide)")
    parser.add_argument("--config", default="", help="ruta de config_local.py (pruebas)")
    parser.add_argument("--solo-probar", action="store_true",
                        help="comprueba el token pero no escribe nada")
    args = parser.parse_args()

    token = (args.token or "").strip()
    if not token:
        try:
            token = input("Pega el token de acceso de la instancia: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n[aviso] sin token: no se guardó nada")
            return 1
    if not token:
        print("[aviso] el token está vacío")
        return 1

    print(f"Instancia: {args.instancia}")
    valido = comprobar(args.instancia, token)
    if not valido:
        print("\nNo se guardó nada: el token no es válido o la instancia no responde.")
        return 1
    if args.solo_probar:
        print("\n[ok] token válido (no se escribió nada por --solo-probar)")
        return 0
    destino = _config_local(args.config or None)
    print(f"Guardando en: {destino}")
    if not guardar(args.instancia, token, destino):
        return 1
    print("\nListo: la aplicación lo usará en esa instancia la próxima vez que la abras.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
