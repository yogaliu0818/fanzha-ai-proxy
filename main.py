import uvicorn

from app.config import Settings
from app.routes import create_app

app = create_app()

if __name__ == "__main__":
    config = Settings.load()
    uvicorn.run(create_app(config), host=config.host, port=config.port, access_log=False)
