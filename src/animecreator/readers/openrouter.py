"""Free models on OpenRouter. The price list is asked first, and every price in it must be zero."""
from animecreator.errors import AppError
from animecreator.readers import base


class OpenRouter(base.Hosted):
    name, key_name = "openrouter", "OPENROUTER_API_KEY"

    def check_price(self) -> None:
        listed = self._send(f"{self.settings['url']}/models", {}, None).get("data", [])
        pricing = next((m.get("pricing") or {} for m in listed if m.get("id") == self.model), {})

        def zero(price) -> bool:
            try:
                return float(price) == 0
            except (TypeError, ValueError):
                return False
        if not {"prompt", "completion"} <= pricing.keys() or not all(zero(price) for price in pricing.values()):
            raise AppError("blocked_price", f"{self.model} is not known to be free: {pricing or 'no price is given'}.", "Choose a model whose prices are all 0 in config/readers.toml.")

    def request(self, instructions, content, pictures, schema):
        parts = [{"type": "text", "text": content}, *({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}} for data in pictures)]
        body = {"model": self.model, "temperature": 0.2, "messages": [{"role": "system", "content": f"{instructions}\n\nSchema: {schema.model_json_schema()}"},
                                                                     {"role": "user", "content": parts}]}
        return f"{self.settings['url']}/chat/completions", {"Authorization": f"Bearer {self.key()}"}, body

    def answer(self, reply):
        return reply["choices"][0]["message"]["content"]
