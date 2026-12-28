import base64
import io
import json
import os
import re
from pathlib import Path
from typing import Any
import json_repair
from openai import OpenAI
from PIL import Image
from tenacity import retry, stop_after_attempt, wait_exponential
from src.core.config import PROJECT_ROOT

class DualBrainRouter:
    """
    Unified FreeLLMAPI Router with self-healing JSON extraction (json-repair)
    for Director planning, Vision Eye, Music Scout, and Thumbnail Critic Loop.
    """

    def __init__(self) -> None:
        self.base_url = (
            os.getenv("FREELM_BASE_URL")
            or os.getenv("FREELLM_BASE_URL")
            or "http://localhost:3001/v1"
        ).rstrip("/")
        self.api_key = (
            os.getenv("FREELM_API_KEY")
            or os.getenv("FREELLM_API_KEY")
            or "local-key"
        ).strip().strip('"').strip("'")

        self.default_model = (
            os.getenv("FREELM_DEFAULT_MODEL")
            or os.getenv("DIRECTOR_MODEL")
            or "auto"
        ).strip()
        self.vision_model = (
            os.getenv("FREELM_VISION_MODEL")
            or os.getenv("VISION_MODEL")
            or self.default_model
        ).strip()

        self.client = OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=120.0)

    @staticmethod
    def _encode_image_b64(image_path: str | Path, max_dim: int = 1024) -> str:
        with Image.open(image_path) as img:
            img = img.convert("RGB")
            img.thumbnail((max_dim, max_dim))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=85)
            return base64.b64encode(buf.getvalue()).decode("utf-8")

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        cleaned = text.strip()
        fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
        if fence:
            cleaned = fence.group(1)
        else:
            start, end = cleaned.find("{"), cleaned.rfind("}")
            if start != -1 and end != -1:
                cleaned = cleaned[start : end + 1]
        try:
            obj = json.loads(cleaned)
        except json.JSONDecodeError:
            obj = json_repair.loads(cleaned)
        if not isinstance(obj, dict):
            raise ValueError(f"Expected JSON object, got {type(obj).__name__}")
        return obj

    def ask_director(self, system_prompt: str, user_prompt: str, expect_json: bool = False) -> Any:
        from src.core.provider_gateway import call_llm_resilient
        res, _model = call_llm_resilient(
            prompt=user_prompt,
            agent_name="DualBrainRouter:Director",
            system_prompt=system_prompt,
            expect_json=expect_json,
            temperature=0.25,
            max_tokens=4096,
        )
        return res

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=5))
    def ask_vision(
        self,
        prompt: str,
        image_paths: list[str | Path],
        system_prompt: str = "You are a senior documentary film director and YouTube CTR expert.",
        expect_json: bool = True,
    ) -> Any:
        user_content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for img_path in image_paths:
            b64 = self._encode_image_b64(img_path)
            user_content.append(
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
            )

        resp = self.client.chat.completions.create(
            model=self.vision_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=0.2,
            max_tokens=2048,
        )
        content = resp.choices[0].message.content or ""
        return self._extract_json(content) if expect_json else content.strip()

# Cumulative Token Usage Instrumentation
try:
    from src.core.token_tracker import attach_router_fallback, install_token_hooks
    install_token_hooks()
    if "DualBrainRouter" in globals():
        attach_router_fallback(DualBrainRouter)
except Exception:
    pass
