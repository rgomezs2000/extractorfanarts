"""Aplica el proxy del usuario (PROXY_URL) a Qt: red del autocompletado y visor de verificación.

Qt usa dos motores distintos:

  · `QNetworkAccessManager` (autocompletado de tags) → `QNetworkProxy` de la aplicación.
  · `QtWebEngine` (ventana de verificación manual) → **no** lee `QNetworkProxy`; usa la
    variable `QTWEBENGINE_CHROMIUM_FLAGS` con `--proxy-server`, y hay que fijarla **antes**
    de crear la `QApplication`.

Este módulo centraliza esa preparación para no repetirla. Si no hay `PROXY_URL`, no hace nada.
"""
from __future__ import annotations

import logging
import os
from urllib.parse import unquote, urlparse

logger = logging.getLogger("imaginteca")


def _partes(url: str) -> tuple[str, str, int, str, str]:
    """Traduce la URL del proxy a (esquema Qt, host, puerto, usuario, contraseña)."""
    datos = urlparse(url)
    esquema = (datos.scheme or "http").lower()
    puerto = datos.port or (1080 if esquema.startswith("socks") else 8080)
    return esquema, datos.hostname or "127.0.0.1", puerto, unquote(datos.username or ""), \
        unquote(datos.password or "")


def preparar_entorno(url: str | None = None) -> bool:
    """Fija `QTWEBENGINE_CHROMIUM_FLAGS` para que el visor de verificación use el proxy.

    Debe llamarse ANTES de crear `QApplication`. Devuelve True si se configuró algo.
    """
    from app import config

    proxy = (url if url is not None else getattr(config, "PROXY_URL", "") or "").strip()
    if not proxy:
        return False
    bandera = f" --proxy-server={proxy}"
    actual = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "--proxy-server=" in actual:
        return False
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (actual + bandera).strip()
    logger.info("verificación (QtWebEngine): proxy %s", proxy)
    return True


def aplicar_en_qt(url: str | None = None) -> bool:
    """Aplica el proxy a la red de Qt (`QNetworkAccessManager`). Tras crear `QApplication`."""
    from app import config

    proxy = (url if url is not None else getattr(config, "PROXY_URL", "") or "").strip()
    if not proxy:
        return False
    try:
        from PySide6.QtNetwork import QNetworkProxy

        esquema, host, puerto, usuario, clave = _partes(proxy)
        tipo = QNetworkProxy.Socks5Proxy if esquema.startswith("socks") else QNetworkProxy.HttpProxy
        configurado = QNetworkProxy(tipo, host, puerto)
        if usuario:
            configurado.setUser(usuario)
            configurado.setPassword(clave)
        QNetworkProxy.setApplicationProxy(configurado)
        logger.info("red de Qt: proxy %s %s:%s", "SOCKS5" if tipo == QNetworkProxy.Socks5Proxy
                    else "HTTP", host, puerto)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("no se pudo aplicar el proxy en Qt: %s", exc)
        return False
