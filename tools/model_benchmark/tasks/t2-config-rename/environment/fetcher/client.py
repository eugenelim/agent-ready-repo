
"""A tiny client that only records its settings."""


class Client:
    def __init__(self, config):
        self.timeout = config["timeout"]
        self.base_url = config.get("base_url", "http://localhost")
