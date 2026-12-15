"""Application entrypoint compatible with ``python app.py`` and Gunicorn."""

from __future__ import annotations

from dotenv import load_dotenv

from ra6m5_ai_server import ServerConfig, create_app

load_dotenv()
_config = ServerConfig.from_env()
app = create_app(config=_config, start_bridges=True)

if __name__ == "__main__":
    app.run(host=_config.host, port=_config.port)
