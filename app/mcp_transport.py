
from contextlib import asynccontextmanager

from fastapi import FastAPI

from starlette.responses import JSONResponse

from app.mcp_server import (
    create_registered_mcp_server
)

from app.order_tracking import (
    order_simulator_lifespan
)


# ==========================================
# COMBINED APPLICATION LIFESPAN
# ==========================================


@asynccontextmanager
async def twiggy_application_lifespan(
    app: FastAPI
):

    mcp_server = create_registered_mcp_server()

    mcp_http_app = (
        mcp_server.streamable_http_app()
    )

    async with order_simulator_lifespan(app):

        async with mcp_server.session_manager.run():

            app.state.mcp_http_app = mcp_http_app

            try:

                yield

            finally:

                del app.state.mcp_http_app


# ==========================================
# MCP HTTP TRANSPORT
# ==========================================


class MCPTransport:

    async def __call__(
        self,
        scope,
        receive,
        send
    ):

        path = scope.get("path", "")

        if path not in (
            "/mcp",
            "/mcp/",
            "/.well-known/oauth-protected-resource/mcp",
            "/.well-known/oauth-protected-resource"
        ):

            response = JSONResponse(
                status_code=404,
                content={
                    "detail": "Not Found"
                }
            )

            await response(
                scope,
                receive,
                send
            )

            return

        parent_app = scope["app"]

        mcp_http_app = getattr(
            parent_app.state,
            "mcp_http_app",
            None
        )

        if mcp_http_app is None:

            response = JSONResponse(
                status_code=503,
                content={
                    "detail": (
                        "MCP service temporarily unavailable."
                    )
                },
                headers={
                    "Cache-Control": "no-store",
                    "Retry-After": "1"
                }
            )

            await response(
                scope,
                receive,
                send
            )

            return

        async def send_secure_response(message):

            if message["type"] == "http.response.start":

                headers = [
                    (name, value)
                    for name, value in message.get(
                        "headers", []
                    )
                    if name.lower() != b"cache-control"
                ]

                headers.append(
                    (
                        b"cache-control",
                        b"no-store"
                    )
                )

                message = {
                    **message,
                    "headers": headers
                }

            await send(message)

        await mcp_http_app(
            scope,
            receive,
            send_secure_response
        )
