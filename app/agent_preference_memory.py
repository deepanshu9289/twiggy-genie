"""Read-only, customer-owned preference memory from delivered simulated orders."""
import asyncio
import re
from collections import Counter
from app.agent_guardrails import normalized, suspicious_text, sanitize_untrusted_text
from app.agent_mcp_client import open_agent_mcp_session, execute_conversation_tool

HISTORY_LIMIT = 20
MAX_MENU_LOOKUPS = 5
REQUEST = re.compile(
    r"(?:please\s+)?(?:(?:show me|suggest|recommend|find|order|reorder|get|what is|what's)\s+)?"
    r"my\s+usual(?:\s+order)?(?:\s+from\s+([^?!\n]{1,120}))?(?:\s+please)?[?!]?",
    re.I,
)

def parse_usual_request(text):
    if not isinstance(text, str) or suspicious_text(text):
        return None
    match = REQUEST.fullmatch(normalized(text).strip())
    if not match:
        return None
    restaurant = match.group(1) or ""
    return restaurant.removesuffix(" please").strip()

def safe_label(value):
    return (isinstance(value, str) and 0 < len(value) <= 160
            and value == sanitize_untrusted_text(value)
            and not suspicious_text(value)
            and not re.search(r"\bD\d+\b|\bdish\s+id\s*:|(?<!\S)\d+\.\s|[\[\]<>]", value, re.I))

def rank_history(history, restaurant=""):
    """Count distinct delivered orders, not the number of units purchased."""
    counts, records, visited = Counter(), {}, set()
    for order in history.get("orders", [])[:HISTORY_LIMIT]:
        if not isinstance(order, dict) or order.get("status") != "DELIVERED":
            continue
        order_id = order.get("order_id")
        if not isinstance(order_id, str) or not order_id or order_id in visited:
            continue
        visited.add(order_id)
        seen = set()
        for item in order.get("items", []):
            if not isinstance(item, dict):
                continue
            did, rid = item.get("dish_id"), item.get("restaurant_id")
            name, rest = item.get("dish_name"), item.get("restaurant_name")
            if (not isinstance(did, str) or not re.fullmatch(r"D[0-9]{1,12}", did)
                    or not isinstance(rid, str) or not re.fullmatch(r"R[0-9]{1,12}", rid)
                    or not safe_label(name) or not safe_label(rest)
                    or (restaurant and normalized(rest).strip() != restaurant)):
                continue
            key = (did, rid)
            if key in seen:
                continue
            seen.add(key)
            counts[key] += 1
            records.setdefault(key, (name, rest))
    # Counter preserves first appearance (most recent order) for ties.
    return [(did, rid, *records[(did, rid)], count)
            for (did, rid), count in counts.most_common()]

async def try_usual_recommendation(user_id, conversation_id, turn_id, user_text, endpoint=None):
    restaurant = parse_usual_request(user_text)
    if restaurant is None:
        return None
    from app.agent_cart_planning import load_candidate, menu_contains_candidate, CartProposalUnavailable

    calls = 0
    options = []
    async with open_agent_mcp_session(user_id, endpoint=endpoint) as client:
        async def read(tool, args):
            nonlocal calls
            calls += 1
            return await execute_conversation_tool(client, user_id, conversation_id, turn_id, tool, args)

        history = await read("get_order_history", {"limit": HISTORY_LIMIT, "offset": 0})
        ranked = rank_history(history, restaurant)
        for did, rid, name, rest, count in ranked[:MAX_MENU_LOOKUPS]:
            try:
                candidate = await asyncio.to_thread(load_candidate, user_id, did)
            except CartProposalUnavailable:
                continue
            if (candidate["restaurant_id"] != rid
                    or not safe_label(candidate["dish_name"])
                    or not safe_label(candidate["restaurant"])
                    or normalized(candidate["restaurant"]).strip() != normalized(rest).strip()
                    or type(candidate["price"]) is not int or candidate["price"] < 0):
                continue
            menu = await read("get_menu", {"restaurant_id": rid, "query": candidate["dish_name"], "limit": 100})
            if not menu_contains_candidate(menu, candidate):
                continue
            options.append((candidate, count))
            if len(options) == 3:
                break
    if not options:
        return ("I couldn't verify a currently suitable dish from your recent delivered order history"
                + (" at that restaurant" if restaurant else "")
                + ". Tell me what you feel like eating instead. No cart change or order was made.", calls)
    lines = ["Based on your own recent delivered orders, these are currently available matches:"]
    for i, (item, count) in enumerate(options, 1):
        frequency = f"ordered in {count} delivered orders" if count > 1 else "from one past delivered order"
        prefix = f"{i}. " if len(options) > 1 else ""
        lines.append(f"{prefix}{item['dish_name']} [Dish ID: {item['dish_id']}] — Rs. {item['price']} at {item['restaurant']} ({frequency}).")
    lines.append("Your current preferences and menu prices were checked. Verify allergens with the restaurant. No cart change or order was made. Selection proposes one unit; approval is required separately.")
    lines.append("Would you like to add this to your cart?" if len(options) == 1 else "Which dish would you like to add to your cart?")
    return ("\n".join(lines), calls)
