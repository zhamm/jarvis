"""Conversational AI engine using llama.cpp."""

import logging
import threading
from llama_cpp import Llama

logger = logging.getLogger(__name__)


class ConversationEngine:
    """Generates responses using a local LLM via llama.cpp."""

    def __init__(self, config: dict):
        llm_cfg = config["llm"]
        self.model_path = llm_cfg["model_path"]
        self.context_size = llm_cfg["context_size"]
        self.gpu_layers = llm_cfg["gpu_layers"]
        self.threads = llm_cfg["threads"]
        self.max_tokens = llm_cfg["max_tokens"]
        self.temperature = llm_cfg["temperature"]
        self.system_prompt = llm_cfg["system_prompt"]
        self._llm = None
        self._history = []
        self._abort = threading.Event()

    def start(self):
        """Load the LLM model."""
        self._llm = Llama(
            model_path=self.model_path,
            n_ctx=self.context_size,
            n_gpu_layers=self.gpu_layers,
            n_threads=self.threads,
            verbose=False,
        )
        self._history = []
        logger.info("LLM loaded from %s (ctx=%d, gpu_layers=%d)", self.model_path, self.context_size, self.gpu_layers)

    def _build_messages(self, user_input: str) -> list[dict]:
        messages = [{"role": "system", "content": self.system_prompt}]
        messages.extend(self._history)
        messages.append({"role": "user", "content": user_input})
        return messages

    def _update_history(self, user_input: str, reply: str):
        self._history.append({"role": "user", "content": user_input})
        self._history.append({"role": "assistant", "content": reply})
        if len(self._history) > 20:
            self._history = self._history[-20:]

    def generate(self, user_input: str) -> str:
        """Generate a full response (non-streaming)."""
        if self._llm is None:
            raise RuntimeError("LLM not loaded")

        messages = self._build_messages(user_input)
        response = self._llm.create_chat_completion(
            messages=messages,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
        )

        reply = response["choices"][0]["message"]["content"].strip()
        self._update_history(user_input, reply)
        logger.info("LLM response: %s", reply[:100])
        return reply

    def generate_stream(self, user_input: str):
        """Yield sentences as they are generated. Check abort between tokens."""
        if self._llm is None:
            raise RuntimeError("LLM not loaded")

        self._abort.clear()
        messages = self._build_messages(user_input)

        stream = self._llm.create_chat_completion(
            messages=messages,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
            stream=True,
        )

        full_reply = ""
        sentence_buf = ""
        sentence_ends = {".","!","?"}

        for chunk in stream:
            if self._abort.is_set():
                logger.info("LLM generation aborted")
                break

            delta = chunk["choices"][0].get("delta", {})
            token = delta.get("content", "")
            if not token:
                continue

            full_reply += token
            sentence_buf += token

            # Yield complete sentences for TTS
            if any(sentence_buf.rstrip().endswith(c) for c in sentence_ends):
                text = sentence_buf.strip()
                if text:
                    yield text
                sentence_buf = ""

        # Yield any remaining text
        leftover = sentence_buf.strip()
        if leftover and not self._abort.is_set():
            yield leftover

        self._update_history(user_input, full_reply.strip())
        logger.info("LLM response: %s", full_reply.strip()[:100])

    def abort(self):
        """Signal the streaming generator to stop."""
        self._abort.set()

    def clear_history(self):
        """Reset conversation history."""
        self._history = []

    def stop(self):
        """Release LLM resources."""
        self._abort.set()
        self._llm = None
        self._history = []
        logger.info("LLM released")
