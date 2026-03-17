"""Script executor - runs whitelisted local scripts."""

import asyncio
import logging
import os

logger = logging.getLogger(__name__)


class ScriptExecutor:
    """Executes whitelisted local scripts securely."""

    def __init__(self, config: dict):
        self.scripts_dir = os.path.abspath(config["scripts"]["directory"])
        self.allowed_scripts = set(config["scripts"]["allowed"])

    async def execute(self, script_name: str) -> str:
        """Run a whitelisted script and return its output."""
        if script_name not in self.allowed_scripts:
            logger.warning("Blocked execution of non-whitelisted script: %s", script_name)
            return f"Script '{script_name}' is not allowed."

        script_path = os.path.join(self.scripts_dir, script_name)

        if not os.path.isfile(script_path):
            logger.error("Script not found: %s", script_path)
            return f"Script '{script_name}' not found."

        # Verify the resolved path is within the scripts directory
        real_path = os.path.realpath(script_path)
        if not real_path.startswith(os.path.realpath(self.scripts_dir)):
            logger.error("Path traversal blocked: %s", script_path)
            return "Script path is invalid."

        logger.info("Executing script: %s", script_path)
        try:
            proc = await asyncio.create_subprocess_exec(
                "/bin/bash", real_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.scripts_dir,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
            output = stdout.decode().strip()
            if proc.returncode != 0:
                err = stderr.decode().strip()
                logger.error("Script error (rc=%d): %s", proc.returncode, err)
                return f"Script failed: {err}" if err else "Script failed."
            logger.info("Script output: %s", output[:200])
            return output if output else "Script executed successfully."
        except asyncio.TimeoutError:
            logger.error("Script timed out: %s", script_name)
            return "Script timed out."
        except Exception as e:
            logger.error("Script execution error: %s", e)
            return f"Script error: {e}"
