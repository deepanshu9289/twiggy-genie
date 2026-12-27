"""Serve the original Twiggy Genie frontend without intercepting API/MCP paths."""
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
frontend_router = APIRouter(prefix="/ui", include_in_schema=False)
HEADERS = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; img-src 'self' data:; font-src 'self'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
}


def frontend_file(name, media_type):
    # Paths are fixed at route registration, never accepted from the client.
    return FileResponse(FRONTEND_DIR / name, media_type=media_type, headers=HEADERS)


@frontend_router.get("")
@frontend_router.get("/")
def frontend_index():
    return frontend_file("index.html", "text/html")


@frontend_router.get("/styles.css")
def frontend_styles():
    return frontend_file("styles.css", "text/css")


@frontend_router.get("/app.js")
def frontend_script():
    return frontend_file("app.js", "application/javascript")


@frontend_router.get("/stream.js")
def frontend_stream_script():
    return frontend_file("stream.js", "application/javascript")


@frontend_router.get("/food-catalog.webp")
def frontend_food_catalog():
    return frontend_file("food-catalog.webp", "image/webp")


@frontend_router.get("/food-catalog-1.png")
def frontend_food_catalog_1():
    return frontend_file("food-catalog-1.png", "image/png")


@frontend_router.get("/food-catalog-2.png")
def frontend_food_catalog_2():
    return frontend_file("food-catalog-2.png", "image/png")


@frontend_router.get("/food-catalog-3.png")
def frontend_food_catalog_3():
    return frontend_file("food-catalog-3.png", "image/png")


@frontend_router.get("/food-catalog-4.png")
def frontend_food_catalog_4():
    return frontend_file("food-catalog-4.png", "image/png")

from app.browser_session_api import browser_session_router

frontend_router.include_router(browser_session_router)
