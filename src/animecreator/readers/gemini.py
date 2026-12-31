"""Google Gemini on its free plan. Google may use what is sent there to improve its products."""
from animecreator.errors import AppError
from animecreator.readers import base


class Gemini(base.Hosted):
    name, key_name = "gemini", "GEMINI_API_KEY"

    def check_price(self) -> None:
        """Google gives no prices by API, so only the models named in config/readers.toml are used."""
        if self.model not in self.settings["free_models"]:
            raise AppError("blocked_price", f"{self.model} is not in the list of models with a free plan.",
                           "Check https://ai.google.dev/gemini-api/docs/pricing and add it to free_models in config/readers.toml.")

    def request(self, instructions, content, pictures, schema):
        parts = [{"text": content}, *({"inlineData": {"mimeType": "image/jpeg", "data": data}} for data in pictures)]
        body = {"systemInstruction": {"parts": [{"text": f"{instructions}\n\nSchema: {schema.model_json_schema()}"}]},
                "contents": [{"role": "user", "parts": parts}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
        return f"{self.settings['url']}/models/{self.model}:generateContent", {"X-Goog-Api-Key": self.key()}, body

    def answer(self, reply):
        return "".join(part.get("text", "") for part in reply["candidates"][0]["content"]["parts"])
