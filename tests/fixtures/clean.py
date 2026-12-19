from abc import ABC, abstractmethod
import os

class Runner(ABC):
    @abstractmethod
    def launch(self):  # antislop: ignore -- abstract implementation hook
        pass

api_token = os.environ["API_TOKEN"]
secret_count = 4
print("A # in a string is not a comment")
try:
    launch()
except RuntimeError as exc:
    raise RuntimeError("Unable to launch configured service") from exc
