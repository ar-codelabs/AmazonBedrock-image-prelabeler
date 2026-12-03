"""Local application entry point. Use the OS trust store without disabling TLS verification."""
import truststore
truststore.inject_into_ssl()

import os
from pathlib import Path
from dotenv import dotenv_values
import uvicorn

if __name__ == '__main__':
    config = dict(os.environ)
    config.update({key: value for key, value in dotenv_values(Path(__file__).parent / '.env').items() if value is not None})
    uvicorn.run('app.main:create_app', factory=True, host='127.0.0.1', port=int(config.get('APP_PORT', '8000')))
