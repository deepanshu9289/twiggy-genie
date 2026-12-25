
import asyncio
import sys

from app.ai_config import (
    AIConfigurationError
)

from app.mcp_server import mcp

from app.agent_mcp_client import (
    MCPToolDefinition
)

from app.gemini_provider import (
    GeminiProvider,
    GeminiProviderError,
    make_user_content
)


async def verify_tool_calling():

    provider = GeminiProvider()

    registered_tools = await mcp.list_tools()

    definitions = [

        MCPToolDefinition(

            name=tool.name,

            description=(
                tool.description or ""
            ),

            input_schema=tool.inputSchema,

            output_schema=tool.outputSchema
        )

        for tool in registered_tools

        if tool.name == "search_restaurants"
    ]

    if len(definitions) != 1:

        raise RuntimeError(
            "Restaurant search tool not registered."
        )

    response = await provider.generate(

        contents=[
            make_user_content(
                "Find vegetarian food in Delhi "
                "under Rs. 300."
            )
        ],

        system_instruction=(
            "You are Twiggy Genie, a food discovery "
            "assistant. Use the available restaurant "
            "search tool to satisfy the customer's "
            "food request."
        ),

        tool_definitions=definitions,

        force_tool_name="search_restaurants"
    )

    if not response.function_calls:

        raise RuntimeError(
            "Gemini did not propose a tool call."
        )

    if any(

        call.name != "search_restaurants"

        for call in response.function_calls
    ):

        raise RuntimeError(
            "Unexpected tool proposed."
        )

    print("=" * 60)

    print("TWIGGY GENIE AI TOOL CALLING VERIFIED")

    print("=" * 60)

    for call in response.function_calls:

        print(
            "Tool:",
            call.name
        )

        print(
            "Arguments:",
            call.arguments
        )

    print(
        "Input tokens:",
        response.usage.input_tokens
    )

    print(
        "Output tokens:",
        response.usage.output_tokens
    )

    print(
        "PASS: Real LLM tool call proposal"
    )

    print(
        "No commerce operation was executed."
    )


if __name__ == "__main__":

    try:

        asyncio.run(
            verify_tool_calling()
        )

    except (
        AIConfigurationError,
        GeminiProviderError,
        RuntimeError
    ) as error:

        print("FAILED:", str(error))

        sys.exit(1)
