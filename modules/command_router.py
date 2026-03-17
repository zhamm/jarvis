"""Command router - parses LLM output and dispatches to appropriate handler."""

import logging
import re

logger = logging.getLogger(__name__)

# Patterns to detect actionable commands in user speech or LLM output
COMMAND_PATTERNS = {
    "iot": [
        re.compile(r"\b(turn\s+(?:on|off))\s+(?:the\s+)?(.+)", re.IGNORECASE),
        re.compile(r"\b(switch)\s+(?:the\s+)?(.+?)\s+(on|off)", re.IGNORECASE),
        re.compile(r"\b(toggle)\s+(?:the\s+)?(.+)", re.IGNORECASE),
    ],
    "script": [
        re.compile(r"\b(show|open|display)\s+(?:the\s+)?(.+?)\s*(camera|stream)", re.IGNORECASE),
        re.compile(r"\b(run|execute)\s+(?:the\s+)?(.+?)\s*(?:script)?$", re.IGNORECASE),
        re.compile(r"\b(system\s+status|check\s+system)", re.IGNORECASE),
    ],
    "database": [
        re.compile(r"\b(weather)\s+(?:at|in|for)\s+(?:the\s+)?(.+)", re.IGNORECASE),
        re.compile(r"\b(query|lookup|search|find)\s+(.+)", re.IGNORECASE),
    ],
}


class CommandRouter:
    """Routes user commands to the appropriate handler module."""

    def __init__(self, script_executor, database_query, iot_controller):
        self.script_executor = script_executor
        self.database_query = database_query
        self.iot_controller = iot_controller

    def route(self, user_text: str) -> dict | None:
        """
        Parse the user text for actionable commands.
        Returns a dict with 'type' and 'params' if a command is found, else None.
        """
        # Check IoT commands
        for pattern in COMMAND_PATTERNS["iot"]:
            match = pattern.search(user_text)
            if match:
                return self._handle_iot(match, user_text)

        # Check script commands
        for pattern in COMMAND_PATTERNS["script"]:
            match = pattern.search(user_text)
            if match:
                return self._handle_script(match, user_text)

        # Check database commands
        for pattern in COMMAND_PATTERNS["database"]:
            match = pattern.search(user_text)
            if match:
                return self._handle_database(match, user_text)

        # No actionable command found - let LLM handle conversationally
        return None

    def _handle_iot(self, match, user_text: str) -> dict:
        """Extract IoT command details."""
        action = match.group(1).lower()
        device_raw = match.group(2).strip().lower()
        # Normalize device name: "dock lights" -> "dock_lights"
        device = device_raw.replace(" ", "_")

        state = "on" if "on" in action else "off"
        if "toggle" in action:
            state = "toggle"

        logger.info("IoT command: device=%s, state=%s", device, state)
        return {"type": "iot", "device": device, "state": state}

    def _handle_script(self, match, user_text: str) -> dict:
        """Extract script command details."""
        groups = match.groups()
        action = groups[0].lower()

        if "camera" in user_text.lower() or "stream" in user_text.lower():
            script_name = "show_camera.sh"
        elif "status" in user_text.lower() or "system" in user_text.lower():
            script_name = "system_status.sh"
        else:
            script_name = groups[1].strip() if len(groups) > 1 else ""

        logger.info("Script command: %s", script_name)
        return {"type": "script", "script": script_name}

    def _handle_database(self, match, user_text: str) -> dict:
        """Extract database query details."""
        groups = match.groups()
        query_type = groups[0].lower()
        query_target = groups[1].strip() if len(groups) > 1 else ""

        logger.info("Database command: type=%s, target=%s", query_type, query_target)
        return {"type": "database", "query_type": query_type, "target": query_target}

    async def execute(self, command: dict) -> str:
        """Execute a routed command and return a response string."""
        cmd_type = command["type"]

        if cmd_type == "iot":
            return await self.iot_controller.execute(command["device"], command["state"])
        elif cmd_type == "script":
            return await self.script_executor.execute(command["script"])
        elif cmd_type == "database":
            return await self.database_query.execute(command["query_type"], command["target"])
        else:
            return "Unknown command type."
