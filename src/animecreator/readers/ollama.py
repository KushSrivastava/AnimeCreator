"""A model that runs on this laptop through Ollama. Nothing is sent anywhere and nothing costs money."""
import urllib.parse

from animecreator.errors import AppError
from animecreator.readers import base


class Ollama(base.Hosted):
    name, pages_at_once = "ollama", 1

    def check_price(self) -> None:
        """It costs nothing, but only on this laptop do the pages stay private."""
        if urllib.parse.urlsplit(self.settings["url"]).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise AppError("not_this_laptop", f"The Ollama address {self.settings['url']} is another computer, and it would get your pages.", "Use http://127.0.0.1:11434 in config/readers.toml.")

    def request(self, instructions, content, pictures, schema):
        body = {"model": self.model, "stream": False, "format": schema.model_json_schema(), "options": {"temperature": 0.2},
                "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": content, "images": pictures}]}
        return f"{self.settings['url']}/api/chat", {}, body

    def answer(self, reply):
        return reply["message"]["content"]
