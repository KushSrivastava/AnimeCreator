"""A model that runs on this laptop through Ollama. Nothing is sent anywhere and nothing costs money."""
from animecreator.readers import base


class Ollama(base.Hosted):
    name, pages_at_once = "ollama", 1

    def check_price(self) -> None:
        pass

    def request(self, instructions, content, pictures, schema):
        body = {"model": self.model, "stream": False, "format": schema.model_json_schema(), "options": {"temperature": 0.2},
                "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": content, "images": pictures}]}
        return f"{self.settings['url']}/api/chat", {}, body

    def answer(self, reply):
        return reply["message"]["content"]
