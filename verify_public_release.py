"""Opt-in public HTTPS smoke test. Creates one synthetic evaluation user; no orders or AI calls."""
import argparse
import asyncio
from urllib.parse import urlsplit

REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}

async def verify(origin):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from jsonschema import Draft202012Validator
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, read=60), follow_redirects=False, trust_env=False) as http:
        response = await http.get(origin + "/health")
        response.raise_for_status()
        health = response.json()
        assert health.get("status") == "healthy" and health.get("restaurants") == 120 and health.get("dishes") == 3000, "unexpected health/catalogue"
        print("PASS: public HTTPS health and catalogue counts")
        for path in ("/ui", "/ui/app.js", "/ui/styles.css"):
            response = await http.get(origin + path)
            response.raise_for_status()
            assert response.content, "empty frontend response"
        print("PASS: public frontend and assets")
        response = await http.post(origin + "/api/eval/token", json={"diet":"veg","allergens":["peanut"],"city":"Delhi","budget":500})
        response.raise_for_status()
        token = response.json().get("token")
        assert isinstance(token,str) and token, "missing evaluation token"
        print("PASS: synthetic evaluation token")
        unauth = await http.post(origin + "/mcp", json={"jsonrpc":"2.0","id":1,"method":"tools/list"}, headers={"Accept":"application/json, text/event-stream"})
        assert unauth.status_code in (401,403), "MCP did not reject anonymous request"
        print("PASS: anonymous MCP access rejected")
    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token}, timeout=httpx.Timeout(30, read=60), follow_redirects=False, trust_env=False) as http:
        async with streamable_http_client(url=origin+"/mcp", http_client=http) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                tools=(await session.list_tools()).tools
                definitions={tool.name:tool for tool in tools}
                assert REQUIRED <= definitions.keys(), "missing mandatory MCP tool"
                for name in REQUIRED:
                    tool=definitions[name]
                    assert isinstance(tool.inputSchema,dict) and isinstance(tool.outputSchema,dict), "untyped MCP schema"
                    Draft202012Validator.check_schema(tool.inputSchema)
                    Draft202012Validator.check_schema(tool.outputSchema)
                result=await session.call_tool("view_cart", arguments={})
                assert not result.isError and isinstance(result.structuredContent,dict), "failed view_cart"
                Draft202012Validator(definitions["view_cart"].outputSchema).validate(result.structuredContent)
                assert result.structuredContent.get("total_quantity")==0, "synthetic cart not empty"
                print("PASS: real MCP initialization, eight required typed tools and empty isolated cart")
    print("PUBLIC HTTPS/MCP SMOKE PASSED — browser login, live AI and lifecycle walkthrough still required.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url",required=True)
    args=parser.parse_args()
    url=urlsplit(args.base_url)
    if url.scheme!="https" or not url.hostname or url.hostname in {"localhost","127.0.0.1","::1"} or url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
        parser.error("Use the actual public HTTPS origin, without /ui or /mcp.")
    try:
        asyncio.run(asyncio.wait_for(verify(args.base_url.rstrip("/")),timeout=180))
    except Exception as exc:
        # Do not print request headers, token or provider diagnostics that may contain secrets.
        print("PUBLIC SMOKE FAILED:",type(exc).__name__)
        raise SystemExit(1)

if __name__=="__main__": main()
