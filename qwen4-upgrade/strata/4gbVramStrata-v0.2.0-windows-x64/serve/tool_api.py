"""HTTP API for access modes and the local tool hub."""
from __future__ import annotations

import json

from serve import local_tools

hub = local_tools.LocalToolHub()


def handle_get(handler):
    path = handler.path.split("?")[0].rstrip("/")
    if path == "/api/access":
        handler._json(200, hub.access.snapshot())
        return True
    if path == "/api/tools":
        handler._json(200, {"tools": hub.template_tools(), "subagents": hub.subagent_list(),
                            "web_tools": {"available": False, "provider": "not configured",
                                          "tools": ["web_search", "web_fetch"]}})
        return True
    return False


def handle_post(handler):
    path = handler.path.split("?")[0].rstrip("/")
    if path not in ("/api/access/mode", "/api/access/approve", "/api/access/deny", "/api/tools/call"):
        return False
    if not handler._own_page("local PC access settings and tools can be used"):
        return True
    try:
        body = json.loads(handler._body() or b"{}")
        if path.endswith("/mode"):
            handler._json(200, {"mode": hub.access.set_mode(body.get("mode"))})
        elif path.endswith("/deny"):
            handler._json(200, hub.access.deny(body.get("id") or body.get("action_id")))
        elif path.endswith("/approve"):
            handler._json(200, hub.access.approve(body.get("id") or body.get("action_id"), hub._execute))
        else:
            name = body.get("name") or body.get("tool")
            arguments = body.get("arguments") or body.get("args") or {}
            handler._json(200, hub.call(name, arguments))
    except (ValueError, TypeError) as error:
        handler._json(400, {"error": {"message": str(error)}})
    return True
